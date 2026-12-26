# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
"""ZERKALO remote Whisper worker.

Started per SSH session by the local thin client, speaks line-delimited JSON on
stdin/stdout and exits when the SSH pipe closes. It never listens on a port.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .speech import WhisperEngine

log = logging.getLogger('zerkalo.remote_whisper_core')


def _audio_to_array(b64: str) -> np.ndarray:
    raw = base64.b64decode(b64)
    return np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32767.0


def _transcription_payload(tr) -> dict:
    return {'text': tr.text, 'language': tr.language,
            'language_probability': tr.language_probability,
            'duration': tr.duration, 'min_logprob': tr.min_logprob,
            'max_no_speech': tr.max_no_speech, 'max_compression': tr.max_compression}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default='base')
    args = ap.parse_args(argv)
    real_out = sys.stdout
    sys.stdout = sys.stderr  # library prints must never corrupt the protocol
    out_lock = threading.Lock()

    def send(payload: dict) -> None:
        line = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        with out_lock:
            real_out.write(line + '\n')
            real_out.flush()

    engine = WhisperEngine(args.model)
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix='zk-remote-asr')

    def handle(req: dict) -> None:
        rid = req.get('id')
        try:
            kind = req.get('type')
            if kind == 'load':
                engine.load()
                send({'id': rid, 'ok': True})
            elif kind == 'transcribe':
                audio = _audio_to_array(str(req.get('audio') or ''))
                tr = engine.transcribe(
                    audio,
                    language=req.get('language'),
                    hotwords=req.get('hotwords'),
                    fast=bool(req.get('fast')),
                    initial_prompt=req.get('initial_prompt'),
                )
                payload = {'id': rid, 'ok': True}
                payload.update(_transcription_payload(tr))
                send(payload)
            elif kind == 'ping':
                send({'id': rid, 'ok': True})
            else:
                send({'id': rid, 'ok': False, 'error': 'unknown request type'})
        except Exception as exc:
            log.exception('remote_whisper.request_failed')
            send({'id': rid, 'ok': False, 'error': str(exc) or exc.__class__.__name__})

    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except ValueError:
                log.warning('remote_whisper.bad_json')
                continue
            if isinstance(req, dict):
                pool.submit(handle, req)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
