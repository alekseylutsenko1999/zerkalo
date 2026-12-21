# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import html
import logging
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

import requests

from .knowledge import knowledge_base
from .languages import normalize_code

log = logging.getLogger('zerkalo.translate')


class TranslationError(RuntimeError):
    pass


class RateLimitError(TranslationError):
    pass


@dataclass(frozen=True)
class TranslationItem:
    original: str
    translated: str
    detected: str = ''
    ok: bool = True
    error: str = ''


_WS = re.compile(r'\s+')


def _key(text: str) -> str:
    return _WS.sub(' ', text).strip()


class Translator:
    """Small, dependency-free client for Google's public web translation endpoint.

    No API key is required. The class adds caching, batching, retries and fails
    softly: one bad block never takes down a whole screen translation.
    """

    SINGLE_URL = 'https://translate.googleapis.com/translate_a/single'
    BATCH_URL = 'https://translate.googleapis.com/translate_a/t'
    MICROSOFT_URL = 'https://edge.microsoft.com/translate/translatetext'
    COOLDOWN_S = 30.0
    MAX_GOOGLE_COOLDOWN_S = 600.0

    def __init__(self, timeout: float = 18.0, retries: int = 3, cache_size: int = 1500):
        self.timeout = timeout
        self.retries = retries
        self.cache_size = cache_size
        self._cache: OrderedDict[tuple[str, str, str], TranslationItem] = OrderedDict()
        self._lock = threading.RLock()
        self._local = threading.local()
        self._google_until = 0.0
        self._google_strikes = 0

    # ------------------------------------------------------------------ HTTP
    def _session(self) -> requests.Session:
        s = getattr(self._local, 'session', None)
        if s is None:
            s = requests.Session()
            s.headers.update({
                'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                               'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'),
                'Accept': 'application/json,text/plain,*/*',
            })
            self._local.session = s
        return s

    def _request(self, method: str, url: str, **kwargs):
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self._session().request(method, url, timeout=min(self.timeout, 8.0), **kwargs)
                if resp.status_code == 429:
                    self._cool_down_google()
                    raise RateLimitError('HTTP 429')
                if resp.status_code in (500, 502, 503, 504):
                    raise TranslationError(f'HTTP {resp.status_code}')
                resp.raise_for_status()
                if self._google_strikes:
                    self._google_strikes = 0
                return resp
            except RateLimitError:
                # Do not retry 429 for every partial caption and grow a backlog.
                raise
            except (requests.RequestException, ValueError, TranslationError) as exc:
                last = exc
                if attempt + 1 < self.retries:
                    time.sleep(0.45 * (2 ** attempt))
        raise TranslationError(str(last) if last else 'network error')

    # --------------------------------------------------------------- caching
    def _cache_get(self, source: str, target: str, text: str) -> TranslationItem | None:
        with self._lock:
            item = self._cache.get((source, target, _key(text)))
            if item is not None:
                self._cache.move_to_end((source, target, _key(text)))
            return item

    def _cache_put(self, source: str, target: str, text: str, item: TranslationItem) -> None:
        if not item.ok:
            return
        with self._lock:
            k = (source, target, _key(text))
            self._cache[k] = item
            self._cache.move_to_end(k)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)

    def cached(self, source: str, target: str, text: str) -> TranslationItem | None:
        return self._cache_get(source, target, text)

    # --------------------------------------------------------------- public API
    def _google_available(self) -> bool:
        return time.monotonic() >= self._google_until

    def _cool_down_google(self) -> None:
        # A 429 from this IP often lasts for hours. Probing every 30 s wastes a
        # second per phrase and stalls live subtitles, so back off progressively.
        self._google_strikes = min(self._google_strikes + 1, 6)
        delay = min(self.COOLDOWN_S * (2 ** (self._google_strikes - 1)),
                    self.MAX_GOOGLE_COOLDOWN_S)
        self._google_until = time.monotonic() + delay
        log.warning('translate.google_rate_limited cooldown_s=%.0f strikes=%d',
                    delay, self._google_strikes)

    def _translate_microsoft(self, texts: list[str], target: str, source: str) -> list[TranslationItem] | None:
        """Second provider: Edge's no-key Microsoft translator, including auto-detect."""
        try:
            from_lang = '' if source == 'auto' else source
            resp = self._session().post(
                self.MICROSOFT_URL,
                params={'from': from_lang, 'to': target, 'isEnterpriseClient': 'false'},
                json=[html.escape(text, quote=False) for text in texts],
                timeout=min(self.timeout, 6.0),
            )
            if resp.status_code != 200:
                log.warning('translate.microsoft_status status=%s', resp.status_code)
                return None
            data = resp.json()
            if not isinstance(data, list) or len(data) != len(texts):
                return None
            out: list[TranslationItem] = []
            for text, entry in zip(texts, data, strict=True):
                translations = entry.get('translations') if isinstance(entry, dict) else None
                if not translations or not isinstance(translations, list):
                    return None
                translated = str(translations[0].get('text', '')).strip()
                if not translated:
                    return None
                detected = (entry.get('detectedLanguage') or {}).get('language', '') if isinstance(entry, dict) else ''
                out.append(TranslationItem(text, html.unescape(translated),
                                           normalize_code(detected) or detected or (source if source != 'auto' else ''),
                                           True, ''))
            return out
        except Exception as exc:
            log.warning('translate.microsoft_failed type=%s', type(exc).__name__)
            return None

    def _translate_microsoft_into(self, texts: list[str], idxs: list[int], results, target: str, source: str) -> None:
        for pos in range(0, len(idxs), 20):
            chunk = idxs[pos:pos + 20]
            items = self._translate_microsoft([texts[i] for i in chunk], target, source)
            if not items:
                continue
            for i, item in zip(chunk, items, strict=True):
                results[i] = item
                self._cache_put(source, target, texts[i], item)

    def translate(self, text: str, target: str = 'ru', source: str = 'auto') -> TranslationItem:
        original = text
        if not text or not text.strip():
            return TranslationItem(original, text, source if source != 'auto' else '', True)
        target = normalize_code(target) or target
        source = source or 'auto'
        local = knowledge_base.lookup(text, target, source)
        if local is not None:
            translated, detected = local
            return TranslationItem(original=original, translated=translated, detected=detected, ok=True)
        hit = self._cache_get(source, target, text)
        if hit is not None:
            return TranslationItem(original=original, translated=hit.translated,
                                  detected=hit.detected, ok=True, error='')
        if not self._google_available():
            alt = self._translate_microsoft([text], target, source)
            if alt is not None:
                self._cache_put(source, target, text, alt[0])
                return alt[0]
            return TranslationItem(original=original, translated='', ok=False,
                                   error='Сервис перевода временно ограничил запросы. Попробуйте через минуту.')
        form = {'client': 'gtx', 'sl': source, 'tl': target, 'dt': 't', 'q': text}
        try:
            data = self._request('POST', self.SINGLE_URL, data=form).json()
            translated = ''.join(seg[0] or '' for seg in data[0] if isinstance(seg, list) and seg)
            detected = normalize_code(data[2]) if len(data) > 2 else (source if source != 'auto' else '')
            if translated is None:
                raise ValueError('bad response shape')
            item = TranslationItem(original=original, translated=translated.strip(),
                                   detected=detected or '', ok=True)
            self._cache_put(source, target, text, item)
            return item
        except Exception as exc:  # fail softly for the interface
            alt = self._translate_microsoft([text], target, source)
            if alt is not None:
                self._cache_put(source, target, text, alt[0])
                return alt[0]
            return TranslationItem(original=original, translated='', ok=False,
                                   error=self._friendly_error(exc))

    def translate_batch(self, texts: list[str], target: str = 'ru',
                        source: str = 'auto') -> list[TranslationItem]:
        """Translate independent strings, preserving input order."""
        if not texts:
            return []
        target = normalize_code(target) or target
        source = source or 'auto'
        results: list[TranslationItem | None] = [None] * len(texts)
        todo: list[int] = []
        for i, text in enumerate(texts):
            if not text or not text.strip():
                results[i] = TranslationItem(text, text, ok=True)
                continue
            local = knowledge_base.lookup(text, target, source)
            if local is not None:
                results[i] = TranslationItem(text, local[0], local[1], True, '')
                continue
            hit = self._cache_get(source, target, text)
            if hit is not None:
                results[i] = TranslationItem(text, hit.translated, hit.detected, True, '')
            else:
                todo.append(i)
        # Google's batch endpoint is happiest with short query strings.
        chunks: list[list[int]] = []
        cur: list[int] = []
        cur_len = 0
        for i in todo:
            ln = len(texts[i]) + 8
            if cur and (len(cur) >= 30 or cur_len + ln > 1400):
                chunks.append(cur); cur = []; cur_len = 0
            cur.append(i); cur_len += ln
        if cur:
            chunks.append(cur)
        if self._google_available():
            for chunk in chunks:
                if not self._google_available():
                    break
                self._translate_chunk(texts, chunk, results, target, source)
        if not self._google_available():
            missing = [i for i in todo if results[i] is None]
            self._translate_microsoft_into(texts, missing, results, target, source)
        for i, text in enumerate(texts):
            if results[i] is None:
                results[i] = self.translate(text, target, source)
        return [r if r is not None else TranslationItem(texts[i], texts[i], ok=False, error='no result')
                for i, r in enumerate(results)]

    def _translate_chunk(self, texts, idxs: list[int], results, target: str, source: str) -> None:
        params: list[tuple[str, str]] = [('client', 'dict-chrome-ex'), ('sl', source), ('tl', target)]
        params.extend(('q', texts[i]) for i in idxs)
        try:
            data = self._request('GET', self.BATCH_URL, params=params).json()
        except Exception:
            return  # per-item fallback in translate_batch
        if not isinstance(data, list) or len(data) != len(idxs):
            return
        for i, entry in zip(idxs, data, strict=True):
            try:
                if isinstance(entry, list) and len(entry) >= 2:
                    translated = entry[0] if isinstance(entry[0], str) else None
                    detected = normalize_code(entry[1]) if isinstance(entry[1], str) else ''
                elif isinstance(entry, str):
                    translated, detected = entry, ''
                else:
                    continue
                if not isinstance(translated, str):
                    continue
                item = TranslationItem(original=texts[i], translated=translated.strip(),
                                       detected=detected, ok=True)
                results[i] = item
                self._cache_put(source, target, texts[i], item)
            except Exception:
                continue

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        msg = str(exc)
        if '429' in msg:
            return 'Сервис перевода ограничил частоту запросов. Повторите через минуту.'
        if 'timed out' in msg.lower() or 'timeout' in msg.lower():
            return 'Сервис перевода не ответил вовремя. Проверьте интернет.'
        if 'NameResolution' in msg or 'getaddrinfo' in msg or 'Connection' in msg:
            return 'Нет связи с сервисом перевода. Проверьте интернет.'
        return 'Перевод временно недоступен.'


# One shared service for all windows: cache is reused by screen and speech modes.
translator = Translator()


def looks_russian(text: str) -> bool:
    """Cheap pre-filter: mostly Cyrillic letters and no other script letters."""
    cyr = len(re.findall(r'[А-Яа-яЁё]', text))
    other = len(re.findall(r'[A-Za-z\u00C0-\u024F\u0370-\u03FF\u0590-\u06FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]', text))
    return cyr >= 2 and cyr >= other * 2