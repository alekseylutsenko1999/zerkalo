# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
"""Быстрая проверка ядра без запуска интерфейса.

Запуск из папки проекта:
    .venv/Scripts/python.exe tests/smoke_core.py
Проверяет перевод, OCR, VAD, распознавание речи Whisper и фильтр галлюцинаций.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from types import SimpleNamespace

import numpy as np
from faster_whisper.audio import decode_audio
from PIL import Image

from app.ocr import OCRBlock, ScreenOCR
from app.screen_engine import ScreenEngine
from app.speech import (
    Transcription,
    WhisperEngine,
    has_repetition_loop,
    looks_unreliable,
)
from app.translator import Translator, looks_russian
from app.vad import SpeechSegmenter

FIX = Path(__file__).resolve().parent / 'fixtures'


def check_translation() -> None:
    tr = Translator(retries=2)
    r = tr.translate('Hello! Could you tell me about your experience?', 'ru')
    assert r.ok, r.error
    low = r.translated.lower()
    assert ('привет' in low or 'здравствуйте' in low) and 'опыт' in low, r.translated
    items = tr.translate_batch(['What are your strengths?', 'Nous recherchons un développeur.'], 'ru')
    assert all(i.ok for i in items), items
    assert 'сильные' in items[0].translated.lower(), items[0].translated
    assert 'разработчик' in items[1].translated.lower(), items[1].translated
    assert looks_russian('Привет, как дела?')
    print('OK  перевод: одиночный, пакетный, определение языка')


def check_ocr() -> None:
    frame = np.array(Image.open(FIX / 'screen_test.png').convert('RGB'))
    ocr = ScreenOCR()
    blocks = ocr.recognize(frame)
    assert len(blocks) >= 4, blocks
    assert any('Software Engineer' in b.text for b in blocks), [b.text for b in blocks]
    res = ScreenEngine(Translator(retries=2), ocr)._build_result(frame, blocks, time.time())
    assert len(res.items) >= 4, res.items
    joined = ' '.join(i.translated for i in res.items)
    assert 'Инженер' in joined and 'разработчика' in joined, joined
    print(f'OK  OCR + перевод экрана: {len(blocks)} блоков, {len(res.items)} переводов, {res.elapsed_ms} мс')


def check_duplicate_screen_text() -> None:
    """The same word at several screen positions must be hoverable at every position."""
    class EchoTranslator:
        def translate_batch(self, texts, target, source):
            pairs = {'hello': 'привет', 'world': 'мир'}
            return [SimpleNamespace(ok=True, detected='en', translated=pairs[t.casefold()], error='') for t in texts]

    blocks = [OCRBlock('Hello', 0, 0, 50, 20, .99), OCRBlock('Hello', 100, 0, 50, 20, .99),
              OCRBlock('World', 200, 0, 50, 20, .99)]
    res = ScreenEngine(EchoTranslator())._build_result(np.zeros((30, 300, 3), dtype=np.uint8), blocks, time.time())
    hello = [i for i in res.items if i.original == 'Hello']
    assert len(hello) == 2 and len(res.items) == 3, [(i.original, i.box.x) for i in res.items]
    assert hello[0].box.x == 0 and hello[1].box.x == 100
    print('OK  повторяющийся текст: перевод есть у каждого вхождения')

def check_speech() -> None:
    en = decode_audio(str(FIX / 'hr_question_en.mp3'))
    ru = decode_audio(str(FIX / 'answer_ru.wav'))
    seg = SpeechSegmenter()
    evs = []
    for i in range(0, len(en), 1600):
        evs.extend(seg.feed(en[i:i + 1600]))
    tail = seg.flush()
    if tail is not None:
        evs.append(tail)
    assert any(e.final for e in evs), 'VAD не нашёл конца фразы'
    assert any(not e.final for e in evs), 'VAD не выдал частичный субтитр'
    w = WhisperEngine('base')
    t = time.time()
    tr = w.transcribe(en, language='en', hotwords=WhisperEngine.HOTWORDS)
    assert 'challenging project' in tr.text.lower(), tr.text
    assert not looks_unreliable(tr), (tr.min_logprob, tr.max_no_speech, tr.max_compression)
    tr_ru = w.transcribe(ru, language='ru', hotwords=WhisperEngine.HOTWORDS)
    low = tr_ru.text.lower()
    assert ('зеркало' in low or 'zerkalo' in low) and 'времени' in low, tr_ru.text
    assert has_repetition_loop('Я не хочу. ' * 10)
    assert not has_repetition_loop('I have Python experience and I like building things.')
    badges = Transcription('hello', min_logprob=-1.8, max_no_speech=0.4, max_compression=2.0)
    assert looks_unreliable(badges)
    print(f'OK  речь: VAD выдал {len(evs)} событий; Whisper: EN «{tr.text[:58]}…», RU «{tr_ru.text[:55]}…»; {time.time()-t:.1f} с')


def main() -> int:
    check_translation()
    check_ocr()
    check_duplicate_screen_text()
    check_speech()
    print('SMOKE OK')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())