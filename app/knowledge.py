# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .languages import normalize_code
from .paths import ROOT

log = logging.getLogger('zerkalo.knowledge')
KNOWLEDGE_DIR = ROOT / 'data' / 'knowledge'

_WS = re.compile(r'\s+')
_CONTRACTIONS = {
    "i'm": 'i am', "i've": 'i have', "i'll": 'i will', "i'd": 'i would',
    "you're": 'you are', "you've": 'you have', "you'll": 'you will', "you'd": 'you would',
    "we're": 'we are', "we've": 'we have', "we'll": 'we will', "we'd": 'we would',
    "they're": 'they are', "they've": 'they have', "they'll": 'they will', "they'd": 'they would',
    "he's": 'he is', "she's": 'she is', "it's": 'it is', "what's": 'what is',
    "where's": 'where is', "who's": 'who is', "how's": 'how is', "there's": 'there is',
    "that's": 'that is', "let's": 'let us', "isn't": 'is not', "aren't": 'are not',
    "wasn't": 'was not', "weren't": 'were not', "don't": 'do not', "doesn't": 'does not',
    "didn't": 'did not', "haven't": 'have not', "hasn't": 'has not', "hadn't": 'had not',
    "won't": 'will not', "wouldn't": 'would not', "can't": 'cannot', "couldn't": 'could not',
    "shouldn't": 'should not', "mustn't": 'must not', "needn't": 'need not', "mightn't": 'might not',
}
_CONTRACTION_RE = re.compile(r'\b(' + '|'.join(re.escape(key) for key in _CONTRACTIONS) + r')\b')


def normalize_for_lookup(text: str) -> str:
    """Case/spacing/punctuation-insensitive lookup, with common contractions expanded."""
    value = (text or '').casefold().replace('\u2019', "'").replace('\u0451', '\u0435')
    value = value.replace('\u05f3', "'").replace('\u05f4', '"')
    value = re.sub(r'[\u0591-\u05c7]', '', value)   # Hebrew niqqud/cantillation
    value = re.sub(r"[^\w\s']", ' ', value)
    value = _WS.sub(' ', value).strip()
    return _CONTRACTION_RE.sub(lambda m: _CONTRACTIONS[m.group(1)], value)


class Phrasebook:
    """One curated local language ↔ Russian phrasebook."""

    def __init__(self, code: str, path: Path | str):
        self.code = code
        self.path = Path(path)
        self._to_ru: dict[str, str] = {}
        self._from_ru: dict[str, str] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            log.warning('knowledge.load_failed path=%s type=%s', self.path.name, type(exc).__name__)
            return
        for pair in data.get('phrases', []):
            foreign = str(pair.get(self.code, '')).strip()
            ru = str(pair.get('ru', '')).strip()
            if not foreign or not ru:
                continue
            src_key = normalize_for_lookup(foreign)
            ru_key = normalize_for_lookup(ru)
            if not src_key or not ru_key:
                continue
            self._to_ru.setdefault(src_key, ru)
            self._from_ru.setdefault(ru_key, foreign)
        log.info('knowledge.loaded path=%s code=%s phrases=%d', self.path.name, self.code, len(self._to_ru))

    @property
    def count(self) -> int:
        self._load()
        return len(self._to_ru)

    def lookup(self, text: str, target: str = 'ru', source: str = 'auto') -> tuple[str, str] | None:
        """Return (translated_text, detected_source) or None."""
        self._load()
        source = source or 'auto'
        target = normalize_code(target) or target
        src = source if source == 'auto' else normalize_code(source) or source
        key = normalize_for_lookup(text)
        if not key:
            return None
        if target == 'ru' and src in ('auto', self.code):
            value = self._to_ru.get(key)
            if value is not None:
                return value, self.code
        if src == 'ru' and target == self.code:
            value = self._from_ru.get(key)
            if value is not None:
                return value, 'ru'
        return None


class KnowledgeBase:
    """Combined local lookup: English, German and Hebrew books, before network."""

    def __init__(self, books: list[Phrasebook]):
        self._books = books

    @property
    def counts(self) -> dict[str, int]:
        return {book.code: book.count for book in self._books}

    @property
    def count(self) -> int:
        return sum(self.counts.values())

    def lookup(self, text: str, target: str = 'ru', source: str = 'auto') -> tuple[str, str] | None:
        for book in self._books:
            hit = book.lookup(text, target, source)
            if hit is not None:
                return hit
        return None


english_knowledge = Phrasebook('en', KNOWLEDGE_DIR / 'en_ru.json')
german_knowledge = Phrasebook('de', KNOWLEDGE_DIR / 'de_ru.json')
hebrew_knowledge = Phrasebook('he', KNOWLEDGE_DIR / 'he_ru.json')
knowledge_base = KnowledgeBase([english_knowledge, german_knowledge, hebrew_knowledge])