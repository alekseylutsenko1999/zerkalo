# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
"""Offline regression tests for Zerkalo's core logic.

Run from the project root:
    .venv/Scripts/python.exe -m unittest discover -s tests -p "test_*.py" -v
No network, audio device or ML model is required.
"""
from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF

from app.call_engine import CallEngine, _DirectionWorker
from app.knowledge import english_knowledge, german_knowledge, hebrew_knowledge, knowledge_base, normalize_for_lookup
from app.languages import has_rtl, is_rtl
from app.ocr import OCRBlock
from app.screen_engine import ScreenEngine
from app.settings import DEFAULTS, sanitize_settings
from app.speech import Transcription, WhisperEngine, normalize_audio_level
from app.transcript import TranscriptEntry, format_transcript
from app.translator import RateLimitError, TranslationItem, Translator
from app.ui.screen_overlay import hit_test
from app.vad import FRAME, SpeechEvent, SpeechSegmenter


class SettingsValidationTests(unittest.TestCase):
    def test_invalid_values_cannot_reach_engine(self) -> None:
        raw = {
            'subtitle_scale': 'oops', 'screen_interval': -5, 'monitor': -1,
            'speech_model': 'huge', 'incoming_enabled': 'false', 'target_lang': 'en<script>',
            'unknown': 'ignored',
        }
        out = sanitize_settings(raw)
        self.assertEqual(out['subtitle_scale'], 1.0)
        self.assertEqual(out['screen_interval'], 1.0)
        self.assertEqual(out['monitor'], 0)
        self.assertEqual(out['speech_model'], 'base')
        self.assertIs(out['incoming_enabled'], True)
        self.assertEqual(out['target_lang'], 'en')
        self.assertNotIn('unknown', out)
        self.assertEqual(set(out), set(DEFAULTS))

    def test_clamps_and_normalises_valid_ranges(self) -> None:
        out = sanitize_settings({
            'subtitle_scale': 99, 'screen_interval': 0.1, 'monitor': 3,
            'speech_model': 'SMALL', 'target_lang': 'EN',
        })
        self.assertEqual(out['subtitle_scale'], 1.3)
        self.assertEqual(out['screen_interval'], 1.0)
        self.assertEqual(out['monitor'], 3)
        self.assertEqual(out['speech_model'], 'small')
        self.assertEqual(out['target_lang'], 'en')
        self.assertIsInstance(out['screen_interval'], float)

    def test_speech_hint_is_trimmed_and_bounded(self) -> None:
        self.assertEqual(sanitize_settings({'speech_hint': '  Acme\n  Python  '})['speech_hint'], 'Acme Python')
        self.assertEqual(len(sanitize_settings({'speech_hint': 'x' * 500})['speech_hint']), 300)
        self.assertEqual(sanitize_settings({'speech_hint': 123})['speech_hint'], '')

    def test_non_dict_falls_back_to_defaults(self) -> None:
        self.assertEqual(sanitize_settings(None), DEFAULTS)
        self.assertEqual(sanitize_settings([1, 2, 3]), DEFAULTS)


class ScreenDedupTests(unittest.TestCase):
    def test_every_occurrence_of_text_becomes_an_item(self) -> None:
        class Echo:
            def __init__(self):
                self.calls = []

            def translate_batch(self, texts, target, source):
                self.calls.append(list(texts))
                lookup = {'hello': 'привет', 'world': 'мир'}
                return [TranslationItem(t, lookup[t.casefold()], 'en') for t in texts]

        tr = Echo()
        blocks = [
            OCRBlock('Hello', 0, 0, 50, 20, .99),
            OCRBlock('HELLO', 100, 0, 50, 20, .99),
            OCRBlock('World', 200, 0, 50, 20, .99),
        ]
        res = ScreenEngine(tr, ocr=object())._build_result(
            np.zeros((30, 300, 3), dtype=np.uint8), blocks, time.time())
        self.assertEqual(tr.calls, [['Hello', 'World']])
        self.assertEqual(len(res.items), 3)
        hello = [i for i in res.items if i.original.casefold() == 'hello']
        self.assertEqual([i.box.x for i in hello], [0, 100])
        self.assertTrue(all(i.translated == 'привет' for i in hello))


class HoverHitTests(unittest.TestCase):
    def test_ocr_source_wins_over_a_neighbours_expanded_plate(self) -> None:
        first = SimpleNamespace(source=QRectF(0, 0, 100, 50), hit=QRectF(0, 0, 200, 200))
        second = SimpleNamespace(source=QRectF(50, 20, 100, 50), hit=QRectF(50, 20, 200, 200))
        drawables = [first, second]
        self.assertEqual(hit_test(drawables, QPointF(20, 30)), 0)
        self.assertEqual(hit_test(drawables, QPointF(60, 30)), 1)
        self.assertEqual(hit_test(drawables, QPointF(10, 190)), 0)  # plate only, outside both sources
        self.assertIsNone(hit_test(drawables, QPointF(500, 500)))


class _FakeTranslator:
    def __init__(self, translated: str = 'Привет'):
        self.translated = translated
        self.calls = []

    def translate(self, text, target='ru', source='auto'):
        self.calls.append((text, target, source))
        return TranslationItem(text, self.translated, 'en')


class _FakeWhisper:
    def __init__(self, text: str):
        self.text = text
        self.loads = 0
        self.fast_calls = []
        self.kwargs_calls = []

    def load(self) -> None:
        self.loads += 1

    def transcribe(self, audio, language=None, hotwords=None, fast=False, initial_prompt=None):
        self.fast_calls.append(fast)
        self.kwargs_calls.append({'language': language, 'hotwords': hotwords,
                                  'initial_prompt': initial_prompt})
        return Transcription(text=self.text, language=language or 'en', language_probability=.99,
                             duration=len(audio) / 16000, min_logprob=-.1, max_no_speech=.1,
                             max_compression=1.0)


class _FakeCapture:
    def __init__(self, *args, **kwargs):
        self.started = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        pass


class CallEngineTests(unittest.TestCase):
    @staticmethod
    def _event():
        return SpeechEvent(np.zeros(16000, dtype=np.float32), final=True, uid=1)

    def test_incoming_and_outgoing_transcript_contract(self) -> None:
        incoming = CallEngine(_FakeTranslator('Привет'), _FakeWhisper('Hello world'))
        sub = incoming.process_transcript(0, 'incoming', 1, self._event())
        self.assertIsNotNone(sub)
        self.assertEqual((sub.stream, sub.target_lang, sub.final), ('incoming', 'ru', True))
        self.assertEqual(sub.translated, 'Привет')

        outgoing = CallEngine(_FakeTranslator('Hello there'), _FakeWhisper('Привет мир'))
        sub = outgoing.process_transcript(0, 'outgoing', 1, self._event(), target_lang='en')
        self.assertIsNotNone(sub)
        self.assertEqual((sub.stream, sub.target_lang), ('outgoing', 'en'))
        self.assertEqual(sub.translated, 'Hello there')

    def test_russian_loopback_is_not_retranslated(self) -> None:
        tr = _FakeTranslator('ignored')
        eng = CallEngine(tr, _FakeWhisper('Привет, как дела?'))
        self.assertIsNone(eng.process_transcript(0, 'incoming', 1, self._event()))
        self.assertEqual(tr.calls, [])

    def test_start_without_directions_reports_session_error(self) -> None:
        errors = []
        eng = CallEngine(_FakeTranslator(), _FakeWhisper('Hi'),
                         on_error=lambda kind, msg: errors.append((kind, msg)),
                         capture_cls=_FakeCapture)
        eng.start(incoming_enabled=False, outgoing_enabled=False)
        self.assertEqual(errors[0][0], 'session')
        self.assertFalse(eng.active)

    def test_state_machine_reaches_active_and_stops(self) -> None:
        states = []
        active = threading.Event()

        def on_state(state):
            states.append(state)
            if state == 'active':
                active.set()

        eng = CallEngine(_FakeTranslator(), _FakeWhisper('Hi'), on_state=on_state,
                         capture_cls=_FakeCapture)
        eng.start(incoming_enabled=True, outgoing_enabled=False)
        self.assertTrue(active.wait(2.0), states)
        self.assertIn('loading', states)
        self.assertTrue(eng.active)
        eng.stop()
        self.assertFalse(eng.active)
        self.assertIn('stopped', states)


    def test_partials_use_fast_pass_and_finals_use_the_main_model(self) -> None:
        whisper = _FakeWhisper('Hello')
        eng = CallEngine(_FakeTranslator('Привет'), whisper)
        partial = SpeechEvent(np.zeros(16000, dtype=np.float32), final=False, uid=1)
        final = SpeechEvent(np.zeros(16000, dtype=np.float32), final=True, uid=1)
        eng.process_transcript(0, 'incoming', 1, partial, fast=True)
        eng.process_transcript(0, 'incoming', 1, final, fast=True)
        self.assertEqual(whisper.fast_calls, [True, False])

    def test_pending_scheduler_keeps_latest_and_prioritizes_finals(self) -> None:
        worker = object.__new__(_DirectionWorker)
        worker._stop = threading.Event()
        worker._pending_cv = threading.Condition()
        worker._pending = {}
        old = SpeechEvent(np.zeros(1, dtype=np.float32), final=False, uid=1)
        new = SpeechEvent(np.ones(1, dtype=np.float32), final=True, uid=1)
        other = SpeechEvent(np.ones(1, dtype=np.float32), final=False, uid=2)
        worker._segmenter = SimpleNamespace(feed=lambda samples: [old, new, other])
        worker._on_audio(np.zeros(1, dtype=np.float32))
        self.assertIs(worker._pending[1], new)  # final replaced the older partial snapshot
        self.assertIs(worker._next_event(), new)  # final goes before another pending partial
        self.assertIs(worker._next_event(), other)
        self.assertEqual(worker._pending, {})




class EnglishKnowledgeBaseTests(unittest.TestCase):
    def test_curated_english_phrasebook_is_loaded_in_both_directions(self) -> None:
        self.assertGreaterEqual(english_knowledge.count, 500)
        self.assertEqual(english_knowledge.lookup('  What are your strengths?! ', 'ru'),
                         ('Каковы ваши сильные стороны?', 'en'))
        self.assertEqual(english_knowledge.lookup('привет', 'en', 'ru'), ('Hi!', 'ru'))
        self.assertIsNone(english_knowledge.lookup('What are your strengths?', 'de', 'en'))

    def test_knowledge_hit_does_not_call_network(self) -> None:
        tr = Translator()
        with patch.object(tr, '_request', side_effect=AssertionError('network should not be used')):
            one = tr.translate('Good morning!', 'ru', 'en')
            batch = tr.translate_batch(['Thank you!', 'See you later.'], 'ru', 'auto')
        self.assertTrue(one.ok)
        self.assertEqual(one.translated, 'Доброе утро!')
        self.assertEqual([item.translated for item in batch], ['Спасибо.', 'До встречи.'])



    def test_german_phrasebook_loads_and_aggregates_with_english(self) -> None:
        self.assertGreaterEqual(knowledge_base.counts['en'], 500)
        self.assertEqual(knowledge_base.counts['de'], 150)
        self.assertEqual(knowledge_base.counts['he'], 283)
        self.assertEqual(knowledge_base.lookup('Guten Morgen!', 'ru', 'auto'), ('Доброе утро!', 'de'))
        self.assertEqual(german_knowledge.lookup('до свидания', 'de', 'ru'), ('Auf Wiedersehen.', 'ru'))
        self.assertIsNone(german_knowledge.lookup('Good morning!', 'ru', 'en'))

    def test_german_known_phrase_skips_network(self) -> None:
        tr = Translator()
        with patch.object(tr, '_request', side_effect=AssertionError('network should not be used')):
            item = tr.translate('Guten Morgen!', 'ru', 'de')
        self.assertTrue(item.ok)
        self.assertEqual(item.translated, 'Доброе утро!')
        self.assertEqual(item.detected, 'de')



    def test_english_lookup_handles_contractions_and_punctuation(self) -> None:
        self.assertEqual(normalize_for_lookup('  I’m  sorry!!! '), 'i am sorry')
        self.assertEqual(english_knowledge.lookup('I’m sorry', 'ru', 'en'), ('Мне жаль.', 'en'))
        self.assertEqual(english_knowledge.lookup('I would like to add a few points', 'ru', 'en'),
                         ('Я хотел бы добавить несколько пунктов.', 'en'))

    def test_stop_during_model_load_never_creates_capture(self) -> None:
        import threading as _th
        class SlowWhisper(_FakeWhisper):
            def __init__(self):
                super().__init__('Hi')
                self.loading = _th.Event()
                self.release = _th.Event()
            def load(self):
                self.loading.set()
                self.release.wait(2.0)
        class TrackingCapture(_FakeCapture):
            instances = []
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                TrackingCapture.instances.append(self)
        whisper = SlowWhisper()
        eng = CallEngine(_FakeTranslator(), whisper, capture_cls=TrackingCapture)
        eng.start(incoming_enabled=True, outgoing_enabled=False)
        self.assertTrue(whisper.loading.wait(1.0))
        eng.stop()
        whisper.release.set()
        time.sleep(0.1)
        self.assertFalse(eng.active)
        self.assertEqual(TrackingCapture.instances, [])


class HebrewKnowledgeTests(unittest.TestCase):
    def test_hebrew_phrasebook_is_bidirectional_and_shared(self) -> None:
        self.assertEqual(hebrew_knowledge.lookup('שלום!', 'ru', 'he'), ('Привет!', 'he'))
        self.assertEqual(knowledge_base.lookup('Привет!', 'he', 'ru'), ('שלום!', 'ru'))
        self.assertEqual(knowledge_base.lookup('  בוקר טוב!!! ', 'ru'), ('Доброе утро!', 'he'))
        self.assertEqual(knowledge_base.lookup('תודה', 'ru', 'he'), ('Спасибо.', 'he'))
        self.assertEqual(knowledge_base.counts['he'], 283)
        self.assertIsNone(hebrew_knowledge.lookup('Hello', 'ru', 'en'))

    def test_hebrew_lookup_ignores_niqqud_and_punctuation(self) -> None:
        self.assertEqual(normalize_for_lookup('שָׁלוֹם!!!'), 'שלום')
        self.assertEqual(hebrew_knowledge.lookup('שָׁלוֹם', 'ru', 'he'), ('Привет!', 'he'))

    def test_hebrew_prompt_and_rtl_helpers(self) -> None:
        self.assertTrue(is_rtl('he'))
        self.assertFalse(is_rtl('en'))
        self.assertTrue(has_rtl('שלום'))
        self.assertFalse(has_rtl('Hello'))
        p = WhisperEngine.prompt_for('he') or ''
        self.assertIn('ריאיון', p)
        self.assertIn('מיקרו', WhisperEngine.hotwords_for('he'))
        self.assertIn('ריאיון', WhisperEngine.prompt_for('he', 'ריאיון מפתח תוכנה') or '')


class VadAndPromptTests(unittest.TestCase):
    def test_short_blip_does_not_lock_vad_collector(self) -> None:
        class FakeVad:
            on = True
            def is_speech(self, pcm, sr):
                return self.on

        seg = SpeechSegmenter()
        fv = FakeVad()
        seg.vad = fv
        x = (np.sin(np.arange(FRAME) * 2 * np.pi * 200 / 16000) * 0.1).astype(np.float32)
        z = np.zeros(FRAME, dtype=np.float32)
        for _ in range(3):
            seg.feed(x)
        self.assertTrue(seg._collecting)
        fv.on = False
        events = []
        for _ in range(seg.silence_limit + 2):
            events += seg.feed(z)
        self.assertFalse(seg._collecting)     # blip was discarded, not stuck until 16 s
        self.assertEqual(events, [])
        fv.on = True
        for _ in range(4):
            seg.feed(x)
        fv.on = False
        for _ in range(seg.silence_limit + 2):
            events += seg.feed(z)
        self.assertTrue(any(e.final for e in events))

    def test_screen_engine_has_capture_hooks_by_default(self) -> None:
        from app.screen_engine import ScreenEngine
        e = ScreenEngine(object(), ocr=object())
        self.assertIsNone(e._before_capture)
        self.assertIsNone(e._after_capture)

    def test_punctuation_hint_ends_turn_earlier(self) -> None:
        class FakeVad:
            on = True
            def is_speech(self, pcm, sr):
                return self.on

        seg = SpeechSegmenter()
        fv = FakeVad()
        seg.vad = fv
        x = (np.sin(np.arange(FRAME) * 2 * np.pi * 200 / 16000) * 0.1).astype(np.float32)
        z = np.zeros(FRAME, dtype=np.float32)
        for _ in range(4):
            seg.feed(x)
        seg.note_partial_text(seg._uid, 'Hello world.')
        self.assertTrue(seg._early_end)
        seg.feed(x)
        self.assertFalse(seg._early_end)   # speech resumed -> normal silence limit
        seg.note_partial_text(seg._uid, 'Hello world.')
        fv.on = False
        events = []
        for _ in range(23):
            events += seg.feed(z)
        self.assertFalse(any(e.final for e in events))
        events += seg.feed(z)
        self.assertTrue(any(e.final for e in events))  # 24 frames = 0.72 s, not 1.02 s

    def test_quiet_audio_is_peak_normalized(self) -> None:
        x = np.sin(np.arange(16000) * 2 * np.pi * 200 / 16000).astype(np.float32) * 0.01
        out = normalize_audio_level(x)
        self.assertAlmostEqual(float(np.max(np.abs(out))), 0.9, places=4)
        self.assertEqual(float(np.max(np.abs(normalize_audio_level(np.zeros(160))))), 0.0)

    def test_domain_prompts_and_hotwords_for_both_languages(self) -> None:
        self.assertIn('software', (WhisperEngine.prompt_for('en') or '').lower())
        self.assertIn('разработ', (WhisperEngine.prompt_for('ru') or '').lower())
        self.assertIsNone(WhisperEngine.prompt_for('fr'))
        self.assertIn('Kubernetes', WhisperEngine.HOTWORDS)
        self.assertIn('микросервис', WhisperEngine.HOTWORDS_RU)
        self.assertIn('Acme Python', WhisperEngine.prompt_for('en', '  Acme  Python ') or '')

    def test_call_passes_prompt_and_hotwords_by_language(self) -> None:
        whisper = _FakeWhisper('Hello world')
        eng = CallEngine(_FakeTranslator('Привет'), whisper)
        ev = SpeechEvent(np.zeros(16000, dtype=np.float32), final=True, uid=1)
        eng.process_transcript(0, 'incoming', 1, ev, language_hint='en', speech_hint='Acme Python')
        eng.process_transcript(0, 'outgoing', 2, ev, target_lang='en', speech_hint='Acme Python')
        self.assertIn('software', (whisper.kwargs_calls[0]['initial_prompt'] or '').lower())
        self.assertIn('Kubernetes', whisper.kwargs_calls[0]['hotwords'])
        self.assertIn('разработ', (whisper.kwargs_calls[1]['initial_prompt'] or '').lower())
        self.assertIn('микросервис', whisper.kwargs_calls[1]['hotwords'])
        self.assertIn('Acme Python', whisper.kwargs_calls[1]['initial_prompt'])

    def test_first_incoming_partial_gets_target_language_prompt(self) -> None:
        whisper = _FakeWhisper('Hello world')
        eng = CallEngine(_FakeTranslator('Привет'), whisper)
        ev = SpeechEvent(np.zeros(16000, dtype=np.float32), final=False, uid=1)
        eng.process_transcript(0, 'incoming', 1, ev)  # language_hint=None, target=en
        self.assertEqual(whisper.kwargs_calls[0]['language'], None)
        self.assertIn('software', (whisper.kwargs_calls[0]['initial_prompt'] or '').lower())
        self.assertIn('Kubernetes', whisper.kwargs_calls[0]['hotwords'])

    def test_google_429_cooldown_backs_off(self) -> None:
        tr = Translator()
        with patch('app.translator.time.monotonic', return_value=100.0):
            for _ in range(8):
                tr._cool_down_google()
            self.assertEqual(tr._google_strikes, 6)
            self.assertEqual(tr._google_until, 700.0)   # cap 10 minutes
            self.assertFalse(tr._google_available())


class TranslatorFallbackTests(unittest.TestCase):
    def test_rate_limit_uses_microsoft_and_opens_circuit_breaker(self) -> None:
        tr = Translator()
        def denied(*args, **kwargs):
            tr._google_until = time.monotonic() + 30
            raise RateLimitError('HTTP 429')
        with patch.object(tr, '_request', side_effect=denied) as request, \
                patch.object(tr, '_translate_microsoft', return_value=[TranslationItem('Hello', 'Привет', 'en')]) as alt:
            first = tr.translate('Test sentence one', 'ru', 'en')
            second = tr.translate('Test sentence two', 'ru', 'en')
        self.assertTrue(first.ok)
        self.assertTrue(second.ok)
        self.assertEqual(request.call_count, 1)  # no second Google attempt during cooldown
        self.assertEqual(alt.call_count, 2)      # both translations came from the fallback
        self.assertFalse(tr._google_available())

    def test_microsoft_fallback_parses_response_escapes_and_detects_language(self) -> None:
        tr = Translator()
        class _Response:
            status_code = 200
            def json(self):
                return [{'detectedLanguage': {'language': 'en'},
                         'translations': [{'text': 'Привет &lt;мир&gt;'}]}]
        class _Session:
            def __init__(self): self.kwargs = None
            def post(self, url, **kwargs):
                self.kwargs = kwargs
                return _Response()
        session = _Session()
        with patch.object(tr, '_session', return_value=session):
            items = tr._translate_microsoft(['Hello <world>'], 'ru', 'auto')
        self.assertIsNotNone(items)
        self.assertEqual(session.kwargs['params']['from'], '')
        self.assertEqual(session.kwargs['json'], ['Hello &lt;world&gt;'])
        self.assertEqual(items[0].translated, 'Привет <мир>')
        self.assertEqual(items[0].detected, 'en')


class TranscriptJournalTests(unittest.TestCase):
    def test_chronological_journal_contains_both_sides_and_translation(self) -> None:
        entries = [
            TranscriptEntry(200.0, 'outgoing', 'Здравствуйте', 'Hello', True),
            TranscriptEntry(100.0, 'incoming', 'Hi', 'Привет', True),
        ]
        text = format_transcript(entries)
        self.assertIn('Финальных реплик: 2', text)
        self.assertIn('входящих: 1', text)
        self.assertIn('исходящих: 1', text)
        self.assertLess(text.index('СОБЕСЕДНИК → ВЫ'), text.index('ВЫ → СОБЕСЕДНИК'))
        self.assertIn('Оригинал: Hi', text)
        self.assertIn('Перевод: Привет', text)
        self.assertIn('Оригинал: Здравствуйте', text)

    def test_failed_translation_is_explained_not_hidden(self) -> None:
        text = format_transcript([TranscriptEntry(1.0, 'incoming', 'Hello', '', False)])
        self.assertIn('Hello', text)
        self.assertIn('Перевод недоступен', text)

    def test_empty_journal_has_friendly_message(self) -> None:
        self.assertIn('Пока нет финальных субтитров', format_transcript([]))

if __name__ == '__main__':
    unittest.main(verbosity=2)
