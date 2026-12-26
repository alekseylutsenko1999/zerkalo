# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
"""Local proxy for Whisper running on the ZERKALO VPS over SSH stdin/stdout.

The UI, audio capture, VAD and translation stay local; only the heavy neural
speech decoder is executed remotely. One ssh subprocess is created per model
session and dies with its pipe, so the server holds no model RAM at rest.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import queue
import shlex
import shutil
import subprocess
import threading

import numpy as np

from .speech import Transcription

log = logging.getLogger('zerkalo.remote_whisper')


def enabled() -> bool:
    return os.environ.get('ZERKALO_REMOTE_WHISPER', '').strip().lower() in {'1', 'true', 'yes', 'on'}


class RemoteWhisperEngine:
    """Duck-typed subset of WhisperEngine used by CallEngine."""

    def __init__(self, model_key: str = 'base'):
        self.model_key = (model_key or 'base').lower()
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._responses: dict[int, queue.Queue] = {}
        self._next_id = 0
        self._loaded = False
        self._closed = False
        self._reader: threading.Thread | None = None
        self._stderr: threading.Thread | None = None

    @property
    def loaded(self) -> bool:
        return self._loaded

    def _ssh_settings(self) -> tuple[str, str, str, str]:
        ssh = shutil.which('ssh') or os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'OpenSSH', 'ssh.exe')
        host = os.environ.get('ZERKALO_REMOTE_HOST', '').strip()
        key = os.environ.get('ZERKALO_REMOTE_KEY', '').strip() or os.path.join(os.path.expanduser('~'), '.ssh', 'astrolog_deploy')
        remote_dir = os.environ.get('ZERKALO_REMOTE_DIR', '/opt/zerkalo').strip() or '/opt/zerkalo'
        if not host:
            raise RuntimeError('Не задан ZERKALO_REMOTE_HOST (например root@169.58.99.241).')
        if not os.path.exists(ssh):
            raise RuntimeError('Не найден ssh.exe (OpenSSH Client).')
        return ssh, host, key, remote_dir

    def _start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        ssh, host, key, remote_dir = self._ssh_settings()
        # The model key is validated to a simple token and shell-quoted anyway.
        token = ''.join(c for c in self.model_key if c.isalnum() or c in '-_') or 'base'
        py = os.environ.get('ZERKALO_REMOTE_PYTHON', '.venv/bin/python')
        remote_cmd = f'cd {shlex.quote(remote_dir)} && exec {shlex.quote(py)} -m app.remote_whisper_core --model {shlex.quote(token)}'
        argv = [ssh, '-T', '-q', '-i', key, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
                '-o', 'StrictHostKeyChecking=accept-new', host, remote_cmd]
        kwargs: dict = {'stdin': subprocess.PIPE, 'stdout': subprocess.PIPE,
                        'stderr': subprocess.PIPE, 'bufsize': 0}
        if os.name == 'nt':
            kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
        self._proc = subprocess.Popen(argv, **kwargs)
        self._reader = threading.Thread(target=self._read_stdout, name='zk-remote-reader', daemon=True)
        self._stderr = threading.Thread(target=self._read_stderr, name='zk-remote-stderr', daemon=True)
        self._reader.start(); self._stderr.start()
        log.info('remote_whisper.start model=%s host=%s', token, host)

    def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        try:
            for raw in iter(proc.stderr.readline, b''):
                line = raw.decode('utf-8', 'replace').strip()
                if line:
                    log.debug('remote_whisper.stderr %s', line[:300])
        except Exception:
            pass

    def _read_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            for raw in iter(proc.stdout.readline, b''):
                if not raw.strip():
                    continue
                try:
                    msg = json.loads(raw.decode('utf-8', 'replace'))
                except ValueError:
                    log.debug('remote_whisper.nonjson %r', raw[:120])
                    continue
                q = self._responses.get(int(msg.get('id', -1)))
                if q is not None:
                    q.put(msg)
        except Exception:
            log.exception('remote_whisper.reader_failed')
        finally:
            err = 'SSH-сессия Whisper завершилась.'
            with self._lock:
                queues = list(self._responses.values())
            for q in queues:
                q.put({'ok': False, 'error': err})

    def _call(self, payload: dict, timeout: float) -> dict:
        self._start()
        q: queue.Queue = queue.Queue(maxsize=1)
        with self._lock:
            self._next_id += 1
            rid = self._next_id
            self._responses[rid] = q
        payload = dict(payload, id=rid)
        data = (json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
        try:
            with self._write_lock:
                if self._proc is None or self._proc.stdin is None:
                    raise RuntimeError('Нет SSH-канала Whisper.')
                self._proc.stdin.write(data); self._proc.stdin.flush()
            try:
                msg = q.get(timeout=timeout)
            except queue.Empty:
                raise TimeoutError('Whisper на сервере не ответил вовремя.') from None
            if not msg.get('ok'):
                raise RuntimeError(str(msg.get('error') or 'Ошибка Whisper на сервере'))
            return msg
        finally:
            with self._lock:
                self._responses.pop(rid, None)

    def load(self) -> None:
        if self._loaded:
            return
        self._call({'type': 'load'}, timeout=180.0)
        self._loaded = True
        log.info('remote_whisper.loaded model=%s', self.model_key)

    def transcribe(self, audio: np.ndarray, language: str | None = None,
                   hotwords: str | None = None, fast: bool = False,
                   initial_prompt: str | None = None) -> Transcription:
        if not self._loaded:
            self.load()
        arr = np.asarray(audio, dtype=np.float32).reshape(-1)
        pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype('<i2').tobytes()
        msg = self._call({'type': 'transcribe', 'audio': base64.b64encode(pcm).decode('ascii'),
                          'language': language, 'hotwords': hotwords, 'fast': bool(fast),
                          'initial_prompt': initial_prompt}, timeout=120.0)
        return Transcription(text=str(msg.get('text') or ''),
                              language=str(msg.get('language') or ''),
                              language_probability=float(msg.get('language_probability') or 0.0),
                              duration=float(msg.get('duration') or 0.0),
                              min_logprob=float(msg.get('min_logprob') or 0.0),
                              max_no_speech=float(msg.get('max_no_speech') or 0.0),
                              max_compression=float(msg.get('max_compression') or 0.0))

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        self._loaded = False
        self._closed = True
        if proc is not None:
            try:
                if proc.stdin is not None:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
        log.info('remote_whisper.closed model=%s', self.model_key)