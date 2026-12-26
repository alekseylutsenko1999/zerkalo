# Архитектура и инженерные инварианты «ZERKALO»

Документ описывает, как устроен проект, какие данные и потоки где живут и что нельзя ломать при доработках. Он дополняет README и помогает ревьюеру быстро понять устройство.

## Цели и границы

- **Local-first.** Аудио и изображения обрабатываются на компьютере: Whisper (faster-whisper, CTranslate2 int8), WebRTC VAD, RapidOCR/PP-OCRv6.
- **В сеть уходит только текст.** Перевод — через публичный web-эндпоинт Google Translate, при 429/ошибке — через запасной Microsoft Translator (Edge endpoint). Ключей и аккаунтов не требуется.
- **Graceful degradation.** Ошибка перевода не роняет экран или звонок: показывается оригинал и предупреждение, отдельные блоки не теряются.
- **Только Windows + Python 3.12.** Захват звука — WASAPI loopback через `soundcard`; UI — PySide6 (Qt 6).

## Карта компонентов

```
Qt UI (главный поток)
  MainWindow ── Вкладки: CallPage · ScreenPage · TextPage · SettingsPage
     │      ├─ GlobalHotkeys (Win32 RegisterHotKey) ── Ctrl+Alt+Z → ScreenPage.toggle, Ctrl+Alt+C → CallPage.toggle
     │      └─ AppTray (QSystemTrayIcon) ── quick actions + state labels
     │
     ├─ CallPage ──Signal→ CallEngine
     │                 ├─ _DirectionWorker incoming: AudioCapture(loopback) → SpeechSegmenter → Whisper → Google Translate → ru
     │                 └─ _DirectionWorker outgoing: AudioCapture(mic)     → SpeechSegmenter → Whisper → Google Translate → target
     │                 └─ CallSubtitle → IncomingSubtitleOverlay / PresenterWindow
     ├─ ScreenPage → ScreenEngine(поток сканирования) → ScreenOCR → Translator → ScreenResult
     │                 └─ ScreenTextOverlay: click-through слой с переводом только под курсором
     └─ TextPage → фоновый поток перевода → QSignal → UI
```

Ключевые файлы:

| Файл | Ответственность |
|---|---|
| `app/call_engine.py` | двусторонний конвейер речи, эпохи поколений (`_gen`), latest-only планировщик частичных субтитров |
| `app/audio.py` | `AudioCapture` (loopback/микрофон), 16 kHz mono, poll device list |
| `app/vad.py` | WebRTC VAD + энергетический порог; partial 0.6 с, финал 1.02 с (0.72 с после .?!); сброс короткого шума <120 мс |
| `app/speech.py` | WhisperEngine: main-модель для финала и tiny-модель для partial; domain prompt + пользовательский hint + hotwords; peak-нормализация; фильтр галлюцинаций |
| `app/translator.py` | Перевод: локальные EN/DE/HE ↔ RU базы → Google (LRU-кэш, batching, retry) → Microsoft fallback, прогрессивный cooldown 30→600 с после 429 |
| `app/knowledge.py` + `data/knowledge/{en,de,he}_ru.json` | 546 English ↔ RU, 150 Deutsch ↔ RU, 283 Hebrew ↔ RU; комбинированный нормализованный lookup до сети |
| `app/screen_engine.py` | захват → OCR → переводы; дедупликация текста с сохранением всех вхождений |
| `app/ui/screen_overlay.py` | полноэкранный click-through слой; layout и `hit_test()` |
| `app/transcript.py` | `TranscriptEntry` + `format_transcript()`; экспорт журнала без UI-зависимостей |
| `app/ui/journal_dialog.py` | диалог журнала: копирование, сохранение TXT, очистка (окно исключено из захвата) |
| `app/settings.py` | валидация и атомарная запись `data/settings.json` |
| `app/logging_setup.py` | ротируемый `data/zerkalo.log` без содержимого речи/экрана |
| `app/hotkeys.py` | Windows `RegisterHotKey` + Qt native `WM_HOTKEY` filter |
| `app/ui/tray.py` | иконка в трее, меню действий, уведомления о старте |

## Потоки и владение состоянием

| Поток | Что делает | Что защищено |
|---|---|---|
| Qt main | все виджеты, `ScreenTextOverlay._hover_timer` (45 мс), `CallPage._ticker` (120 мс) | обновлять виджеты можно только здесь |
| `zerkalo-call-loader` | `whisper.load()`, создание воркеров | `_gen` / `_active` под `CallEngine._lock` |
| `zerkalo-audio-*` (2) | `rec.record(1600)` → `SpeechSegmenter.feed()` → latest pending per uid | `_DirectionWorker._pending_cv` |
| `zerkalo-asr-*` (2) | самый важный pending → Whisper → перевод → `CallSubtitle` | финал — `WhisperEngine._infer_lock`; partial — `_fast_infer_lock` |
| `zerkalo-screen` | захват → OCR → batch-перевод; пауза `interval` | один поток, `ScreenEngine._lock` для настроек |

### Правила конкурентности

1. У `WhisperEngine` два независимых lock: main (`_infer_lock`) и tiny-детектор (`_fast_infer_lock`). Финальные фразы идут main-моделью, частичные — tiny-моделью. Partial не стартует, пока занят main lock или другой tiny-декод — финал всегда важнее. Когда выбран `tiny`, оба этапа используют одну модель и `_infer_lock`.
2. `Translator` использует thread-local `requests.Session`; LRU-кэш и статистика защищены `RLock`.
3. `CallEngine._gen` — эпоха сессии. Поздние callbacks от старого поколения проверяют `_valid(gen)` и игнорируются после `stop()/start()`.
4. `CallEngine._bootstrap` запускает воркеров под `CallEngine._lock`; `_DirectionWorker.start()` проверяет `_stop` до и после `capture.start()`. Поэтому `stop()` во время загрузки не может отменить worker, а затем оживить его захват. Воркер направления держит `_pending` по одному событию на `uid` под `Condition`: новый partial заменяет старый, финалы выбираются раньше partial, самые новые partial — раньше устаревших. `_finalized` не даёт опоздавшему partial перезаписать финал. Если во время ASR partial уже готовится финал, перевод partial пропускается (`should_abort`); уже готовый partial публикуется, даже если в очереди есть следующий снапшот.
5. `CallPage._on_subtitle` обновляет виджеты только в Qt-потоке: сигналы из движка подключены как `QueuedConnection`.
6. `settings.save()` пишет во временный файл и заменяет атомарно, значения проходят типизацию/диапазоны в `sanitize_settings()`.

## Call flow и состояния

`CallPage.state`: `idle → loading → active → idle`.

- `start` включает `CallEngine.start(...)`; `_bootstrap` грузит модель, затем запускает `_DirectionWorker`-ы и эмитит `active`.
- В `loading` кнопка показывает «Отменить загрузку» и активна: `stop()` во время загрузки корректен (поколение инвалидируется).
- Если одна из дорожек не открылась, `on_error(kind, message)` показывает баннер; вторая дорожка продолжает работать.
- После `stop()` `CallEngine._active=False`, `_gen += 1`; поздние `CallSubtitle` больше не публикуются.
- При включённом направлении, но выключенном окне субтитров, `_warn_hidden_windows()` показывает предупреждение.

## Локальные базы знаний English, Deutsch и Hebrew

- `knowledge_base.lookup(text, target, source)` перебирает `english_knowledge`, `german_knowledge` и `hebrew_knowledge` и вызывается в `translate` и `translate_batch` **до** кэша и сети.
- Нормализация: casefold, сжатие пробелов, удаление пунктуации, замена ё→е, снятие ивритских огласовок (niqqud) и нормализация geresh/gershayim, раскрытие распространённых английских сокращений (I'm→I am, don't→do not); направление задаёт `target`, при `source='auto'` направление базы считается определением языка.
- 546 пар лежит в `data/knowledge/en_ru.json`, 150 пар — в `data/knowledge/de_ru.json`, 283 пары — в `data/knowledge/he_ru.json` (ивритские формы — мужской род ед. ч., если не показано множественное); формат и правила пополнения — `docs/KNOWLEDGE_BASE.md`. Это статические базы, ответы разговоров в них не пишутся.
- `app/languages.py`: `is_rtl(code)` и `has_rtl(text)`; `IncomingSubtitleOverlay`, `PresenterWindow`, `TextPage` и live-превью `CallPage` переключают направление и выравнивание для Hebrew.

## Live latency (важно для созвона)

- При HTTP 429 от Google `Translator` включает прогрессивный cooldown: 30 → 60 → 120 → 240 → 480 → 600 с (без повторов 429 на каждый partial) и переключается на Microsoft Translator Edge endpoint; при `auto` язык определяется им же. Для входящих CallEngine передаёт язык, распознанный Whisper. `translate_batch` (экран) тоже умеет fallback. Это убирает `chars=0` и очередь из retry-пауз.

- VAD: первый partial через 0.6 с речи, далее каждые 2.0 с; финал — после 34 кадров тишины (~1.02 с). После partial, оканчивающегося на `.?!`, порог уменьшается до 24 кадров (0.72 с); новый voiced-кадр сбрасывает `_early_end`. Короткий шум <120 мс сбрасывается на `silence_limit` (`_discard()`), а не висит до `max_s`.
- Partial caption всегда идёт через tiny-модель (она уже загружена как языковой детектор) — быстрее и сразу заменяется финалом на выбранной модели.
- Перед Whisper сегмент вычитает DC и нормализуется по пику (0.9) — тихий микрофон/loopback распознаётся так же, как громкий. `WhisperEngine.prompt_for(language, user_hint)` даёт EN/RU/HE domain prompt + пользовательский текст из Settings «Свои термины и тема разговора» (≤300 символов); `speech_hint` проходит `CallPage → CallEngine.start → _DirectionWorker → process_transcript`. `hotwords_for(language)` выбирает EN/RU/HE IT-лексику. До подтверждения языка входящего промпт и hotwords берутся из target-языка.
- Финал важнее partial: он не ждёт fast lock; partial не запускается, пока main lock занят. Один pending-элемент на uid. Готовый partial публикуется, даже если пришёл более новый снапшот; после финала `_finalized` блокирует опоздавшие partial.
- **Backpressure под нагрузкой:** если `asr_ms` финала > 2500 мс, воркер направления выставляет `_partials_muted_until = now + 10 с` и пропускает partial-события, отдавая CPU финалам; в лог пишется `call.partials_muted kind=... asr_ms=... for_s=10`. При нормальной скорости partial не затрагиваются.
- В `data/zerkalo.log` пишется `call.final_latency kind=... latency_ms=... queue_ms=... asr_ms=... translate_ms=... audio_s=... chars=...` (без текста) — стадии от события VAD до субтитра.

## Экран: hover-only перевод

0. `ScreenPage` намеренно минимальна: один CTA «Начать перевод экрана», без снимка экрана и списка результатов. После `engine.start(... auto=True ...)` она вызывает `window().showMinimized()`, чтобы не мешать работе в других приложениях. Выбор монитора показывается только при нескольких мониторах.
1. `ScreenEngine._build_result` отбрасывает русский текст, переводит **уникальные** строки одним batch-запросом (до 90), затем применяет результат ко **всем** OCR-боксам с тем же текстом. Поэтому одна и та же кнопка в двух местах экрана переводится в обоих местах.
2. `ScreenTextOverlay._rebuild` строит `_Drawable` для каждого перевода: `plate` (расширенная область плашки) и `source` (исходный OCR-бокс).
3. `hit_test(drawables, point)` сначала ищет попадание в `source` (приоритет у настоящего текста), потом — в `plate`. Это не даёт расширенной плашке соседа перехватить курсор.
4. `_hover_timer` раз в 45 мс читает `QCursor.pos()`, `mapFromGlobal` → `hit_test`; `_drawables` содержит не более одного элемента. Вне текста `_drawables = []`, ничего не рисуется.
5. Слой создан с `WindowTransparentForInput`, `WA_TransparentForMouseEvents`, а после show получает `WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE`. Клики доходят до кнопок под плашкой (проверено через `WindowFromPoint` и реальным кликом).
6. Для слоя и остальных окон ZERKALO (кроме `PresenterWindow`) вызывается `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`. Слой не попадает ни в собственный захват, ни в демонстрацию экрана.
7. Плашки рисуются на непрозрачном фоне, подобранном по яркости исходного блока (светлый/тёмный). Размер шрифта уменьшается до 10 px, если перевод не помещается; высота ограничена следующей строкой OCR.
8. При остановке `ScreenPage._stop`/`shutdown` слои скрываются; при повторном старте `set_result` пересоздаёт layout.

## Горячие клавиши и трей

- `MainWindow._setup_hotkeys()` регистрирует `Ctrl+Alt+Z` (экран) и `Ctrl+Alt+C` (созвон) через `app/hotkeys.py`; `GlobalHotkeys.nativeEventFilter` ловит `WM_HOTKEY` и вызывает `ScreenPage.toggle()` / `CallPage.toggle()` в Qt-потоке.
- `MOD_NOREPEAT` исключает лавину повторов при удержании. Если сочетание занято другим приложением, `RegisterHotKey` возвращает ошибку — она логируется, приложение продолжает работать.
- При закрытии окна `MainWindow.closeEvent` вызывает `GlobalHotkeys.close()` (снимает все регистрации и фильтр), закрывает трей и останавливает движки.
- `AppTray` (при доступном системном трее) показывает «Открыть ZERKALO», «Перевести экран / Остановить», «Начать / Завершить созвон», «Выход»; подписи следуют за `screenStateChanged` и `callStateChanged`, старт дублируется toast-уведомлением. Клик по значку восстанавливает окно.
- После старта перевода экрана `ScreenPage` вызывает `window().showMinimized()`: приложение остаётся доступным в трее и по горячей клавише.

## Журнал перевода

- В `CallPage._journal` попадают только финальные `CallSubtitle`; лимит — 2000 записей, старые вытесняются. Журнал живёт в памяти и не пишется в лог.
- `format_transcript()` сортирует реплики по времени, печатает сторону, оригинал и перевод; ошибка перевода остаётся видимой как «Перевод недоступен — показан оригинал».
- Кнопка `Журнал · N` видна после первого финала. Диалог умеет копировать, сохранять TXT (UTF-8 with BOM) и очищать журнал; сам диалог тоже исключён из Windows-захвата.

## Надёжность и наблюдаемость

- `app/logging_setup.py` пишет `data/zerkalo.log` (1 МБ × 3 ротации): старт/стоп, состояния, коды ошибок, количество символов/секунд — **без текста речи и OCR**.
- `data/error.log` — только traceback необработанных исключений (для баг-репорта).
- Настройки лежат в `data/settings.json`; битые/неизвестные значения безопасно заменяются дефолтами или зажимаются в диапазон.
- Lookback: `CallEngine` не хранит аудио/текст после остановки; история субтитров живёт только в виджетах до сброса.

## Тестовая стратегия

1. **Offline unit tests** (`tests/test_offline.py`, 33 теста, без сети/моделей): валидация настроек, дедупликация экранного OCR со всеми вхождениями, приоритет hit-test, контракт `process_transcript`, запрет повторного перевода русского loopback, state machine `loading → active → stopped`, формат журнала.
2. **Headless UI tests** (`tests/test_screen_page_ui.py`, 3 теста; `tests/test_call_page_ui.py`, 1 тест): старт экранного перевода включает auto и минимизирует окно, overlay ставится на результат, устаревший результат после стопа игнорируется; ошибка экрана исчезает после успеха/стопа; загрузка созвона отменяется повторным нажатием. `tests/test_hotkeys.py` — реальная Win32-регистрация и доставка WM_HOTKEY.
3. **Smoke** (`tests/smoke_core.py`): реальный Google Translate, RapidOCR на фикстуре, VAD, Whisper EN/RU, фильтр галлюцинаций и регрессия дублей.
4. **Ручной end-to-end** на Windows: TTS в Speakers → loopback → русские субтитры; TTS в микрофон → английские; `ScreenTextOverlay` — 45/45 контрольных точек, пустой экран → нет плашек; click-through; WDA.
5. **Статика**: `ruff check app main.py tests` (правила E4/E9/F/I/UP/B/C4), `python -m compileall -q app main.py`.

## Осознанные компромиссы

- Нет глобального mouse hook: приложение не следит за мышью вне своего активного оверлея. Hover-опрос работает только пока включён экранный перевод.
- OCR/перевод выполняются на CPU и не мгновенны: экран опрашивается раз в 1 с (по умолчанию), новая надпись может появиться через несколько секунд.
- Публичный Google Translate web endpoint не SLA; при ошибке UI показывает оригинал и предупреждение.
- Мультимониторность: один выбранный монитор. Для других мониторов — переключить в контроле «Монитор».
- Источник речи исходящего направления — русский; переключение языка на лету не поддерживается.

## Linux/X11 (VPS)

- `docs/LINUX_VPS.md` — установка на Ubuntu 24.04 + xrdp/XFCE, запуск только со значка (нет службы/autostart), root PipeWire для xrdp.
- `ScreenEngine.set_capture_hooks(before, after)` — на Linux `ScreenPage` скрывает overlay на время снимка и возвращает после (`capture_begin`/`capture_end` queued-сигналы). На Windows остаётся `WDA_EXCLUDEFROMCAPTURE`.
- `sys.platform`-зависимые подсказки: Windows-горячие клавиши не показываются на Linux; `tray.unavailable` не является ошибкой.

## Гибридный звонок (1.13)

- `ZERKALO_REMOTE_WHISPER=1`: `CallPage._ensure_engine` создаёт `RemoteWhisperEngine` (`app/remote_whisper.py`). Он поднимает один SSH-процесс на модель и общается JSON-строками back-to-back (stdin/stdout), без сетевых портов.
- Сервер: `python -m app.remote_whisper_core --model base` → `WhisperEngine` + ThreadPoolExecutor, PCM int16 → base64. Ответ возвращает `Transcription`-поля. Серверный процесс завершается на EOF.
- Локально остаются `soundcard`, `SpeechSegmenter`/VAD, UI/overlay, OCR экрана и перевод. `warmup()` пропускает `faster_whisper` при remote-флаге.
- `CallEngine.stop()` вызывает `whisper.close()` (если он есть): `RemoteWhisperEngine.close()` закрывает SSH stdin. Следующий start снова вызовет `load()`.
- Подробности: `docs/HYBRID_COMPUTE.md`.
