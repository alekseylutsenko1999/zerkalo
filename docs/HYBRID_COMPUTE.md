# Гибридный режим: клиент на Windows + Whisper на VPS

Версия 1.13.0 добавляет `remote_whisper`: локальный интерфейс и захват остаются на Windows, тяжёлый Whisper считается на VPS.

## Что где выполняется

**Windows (лёгкая часть):**
- Qt-окно ZERKALO, overlay, окно собеседника, трей и глобальные Windows-горячие клавиши;
- захват микрофона/loopback через `soundcard`, WebRTC VAD (`SpeechSegmenter`) и локальный tiny-partial планировщик;
- захват экрана `mss`, RapidOCR и hover-overlay;
- вызовы переводчика (Google/Microsoft) и локальные фразники.

**VPS (тяжёлая часть):**
- `WhisperEngine` (base/small + tiny detector) — только он и его модели;
- аудио-чанки приходят по SSH stdin/stdout, ответы возвращаются с тем же id.

То есть экранный перевод продолжает использовать CPU ноутбука (удобно: кадры не гоняются по сети), а звонки получают CPU/RAM сервера. При желании позже можно переносить и OCR на сервер.

## Как включить

В окружении локального процесса:

```
ZERKALO_REMOTE_WHISPER=1
ZERKALO_REMOTE_HOST=root@<vps>
ZERKALO_REMOTE_KEY=C:\Users\<user>\.ssh\astrolog_deploy
ZERKALO_REMOTE_DIR=/opt/zerkalo
ZERKALO_REMOTE_PYTHON=.venv/bin/python
```

Локальный `.ps1`-launcher (значок ZERKALO) ставит эти переменные и запускает `.venv\Scripts\pythonw.exe main.py`. Без переменной `ZERKALO_REMOTE_WHISPER=1` работает прежний локальный движок.

При старте звонка `RemoteWhisperEngine.load()` поднимает SSH-процесс:

```
ssh -T -i <key> <host> "cd /opt/zerkalo && exec .venv/bin/python -m app.remote_whisper_core --model base"
```

Портов сервер не открывает. `app/remote_whisper_core.py` читает JSON-строки из stdin и пишет ответы в stdout; служебные print’ы библиотек уходят в stderr. После `CallEngine.stop()` локальный `RemoteWhisperEngine.close()` закрывает stdin SSH → серверный Python получает EOF и завершается; RAM освобождается. Если процесс приложения убит, закрытие pipe делает то же самое.

## Замеры

- Транскрипция 8.76 с английского аудио через VPS: 1.59 с после загрузки модели; `fast` tiny — 0.92 с.
- RTT локального ПК до VPS: 40–52 мс.
- Локальный процесс UI после запуска без звонка: около 210 МБ WorkingSet.
- Модель/Whisper RAM — на VPS; после `close()` процесс `remote_whisper_core` исчезает.

## Файлы

- `app/remote_whisper_core.py` — серверный worker (stdin/stdout JSON, ThreadPoolExecutor, WhisperEngine).
- `app/remote_whisper.py` — локальный proxy с тем же интерфейсом `transcribe(...) -> Transcription`.
- `app/ui/call_page.py` — выбирает `RemoteWhisperEngine` при включённом флаге.
- `app/warmup.py` — в remote-режиме не импортирует `faster_whisper` локально.
- `tests/test_remote_whisper.py` — тесты флага и PCM/base64 roundtrip.
