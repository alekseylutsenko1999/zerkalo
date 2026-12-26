# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import re

# code sent to Google Translate; native label; Russian name; Whisper language code
_RAW = [
    ('en', 'English', 'Английский', 'en'),
    ('de', 'Deutsch', 'Немецкий', 'de'),
    ('fr', 'Français', 'Французский', 'fr'),
    ('es', 'Español', 'Испанский', 'es'),
    ('it', 'Italiano', 'Итальянский', 'it'),
    ('pt', 'Português', 'Португальский', 'pt'),
    ('pl', 'Polski', 'Польский', 'pl'),
    ('nl', 'Nederlands', 'Нидерландский', 'nl'),
    ('cs', 'Čeština', 'Чешский', 'cs'),
    ('sk', 'Slovenčina', 'Словацкий', 'sk'),
    ('sv', 'Svenska', 'Шведский', 'sv'),
    ('no', 'Norsk', 'Норвежский', 'no'),
    ('da', 'Dansk', 'Датский', 'da'),
    ('fi', 'Suomi', 'Финский', 'fi'),
    ('tr', 'Türkçe', 'Турецкий', 'tr'),
    ('uk', 'Українська', 'Украинский', 'uk'),
    ('ro', 'Română', 'Румынский', 'ro'),
    ('hu', 'Magyar', 'Венгерский', 'hu'),
    ('bg', 'Български', 'Болгарский', 'bg'),
    ('el', 'Ελληνικά', 'Греческий', 'el'),
    ('he', 'עברית', 'Иврит', 'he'),
    ('ar', 'العربية', 'Арабский', 'ar'),
    ('fa', 'فارسی', 'Персидский', 'fa'),
    ('hi', 'हिन्दी', 'Хинди', 'hi'),
    ('zh-CN', '简体中文', 'Китайский (упр.)', 'zh'),
    ('zh-TW', '繁體中文', 'Китайский (трад.)', 'zh'),
    ('ja', '日本語', 'Японский', 'ja'),
    ('ko', '한국어', 'Корейский', 'ko'),
    ('vi', 'Tiếng Việt', 'Вьетнамский', 'vi'),
    ('id', 'Bahasa Indonesia', 'Индонезийский', 'id'),
    ('th', 'ไทย', 'Тайский', 'th'),
]


class Language:
    __slots__ = ('code', 'native', 'name_ru', 'whisper')

    def __init__(self, code: str, native: str, name_ru: str, whisper: str):
        self.code = code
        self.native = native
        self.name_ru = name_ru
        self.whisper = whisper

    @property
    def label(self) -> str:
        if self.native.lower() == self.name_ru.lower():
            return self.name_ru
        return f'{self.native} · {self.name_ru}'

    def __repr__(self) -> str:
        return f'Language({self.code!r})'


LANGUAGES = [Language(*row) for row in _RAW]
BY_CODE = {lang.code: lang for lang in LANGUAGES}

_ALIASES = {
    'iw': 'he', 'in': 'id', 'nb': 'no', 'nn': 'no', 'zh': 'zh-CN', 'zh-cn': 'zh-CN',
    'zh-tw': 'zh-TW', 'zh-hant': 'zh-TW', 'zh-hans': 'zh-CN', 'en-us': 'en', 'en-gb': 'en',
}

RUSSIAN = Language('ru', 'Русский', 'Русский', 'ru')


def normalize_code(code: str | None) -> str:
    if not code:
        return ''
    c = code.strip()
    return _ALIASES.get(c, _ALIASES.get(c.lower(), c))


def get_language(code: str | None) -> Language | None:
    c = normalize_code(code)
    if not c:
        return None
    if c == 'ru':
        return RUSSIAN
    return BY_CODE.get(c) or BY_CODE.get(c.split('-')[0])


def name_ru(code: str | None) -> str:
    lang = get_language(code)
    if lang:
        return lang.name_ru
    return (code or '').upper() or 'Неизвестный язык'


def native_name(code: str | None) -> str:
    lang = get_language(code)
    return lang.native if lang else (code or '').upper()


def whisper_code(code: str | None) -> str | None:
    if not code or code == 'auto':
        return None
    lang = get_language(code)
    return lang.whisper if lang else None


# A sensible starting set for outgoing captions.
DEFAULT_TARGET = 'en'

_EN_NAMES = {
    'ru': 'Russian', 'en': 'English', 'de': 'German', 'fr': 'French', 'es': 'Spanish',
    'it': 'Italian', 'pt': 'Portuguese', 'pl': 'Polish', 'nl': 'Dutch', 'cs': 'Czech',
    'sk': 'Slovak', 'sv': 'Swedish', 'no': 'Norwegian', 'da': 'Danish', 'fi': 'Finnish',
    'tr': 'Turkish', 'uk': 'Ukrainian', 'ro': 'Romanian', 'hu': 'Hungarian', 'bg': 'Bulgarian',
    'el': 'Greek', 'he': 'Hebrew', 'ar': 'Arabic', 'fa': 'Persian', 'hi': 'Hindi',
    'zh-CN': 'Chinese (Simplified)', 'zh-TW': 'Chinese (Traditional)', 'ja': 'Japanese',
    'ko': 'Korean', 'vi': 'Vietnamese', 'id': 'Indonesian', 'th': 'Thai',
}


def english_name(code: str | None) -> str:
    c = normalize_code(code)
    return _EN_NAMES.get(c, native_name(c) if c else '')

_RTL_CHARS = re.compile('[\u0590-\u05FF\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]')
RTL_CODES = {'he', 'ar', 'fa', 'ur'}


def is_rtl(code: str | None) -> bool:
    base = normalize_code(code).split('-')[0].lower()
    return base in RTL_CODES


def has_rtl(text: str | None) -> bool:
    return bool(_RTL_CHARS.search(text or ''))
