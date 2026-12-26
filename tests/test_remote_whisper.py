# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import base64
import os
import unittest
from unittest.mock import patch

import numpy as np

from app.remote_whisper import RemoteWhisperEngine, enabled
from app.remote_whisper_core import _audio_to_array


class RemoteWhisperTests(unittest.TestCase):
    def test_env_flag_and_audio_roundtrip(self) -> None:
        with patch.dict(os.environ, {'ZERKALO_REMOTE_WHISPER': '1'}):
            self.assertTrue(enabled())
        with patch.dict(os.environ, {'ZERKALO_REMOTE_WHISPER': '0'}):
            self.assertFalse(enabled())
        src = np.array([-0.5, 0.0, 0.5], dtype=np.float32)
        pcm = (src * 32767.0).astype('<i2').tobytes()
        got = _audio_to_array(base64.b64encode(pcm).decode('ascii'))
        self.assertEqual(got.dtype, np.float32)
        self.assertTrue(np.allclose(got, src, atol=1e-4))

    def test_remote_engine_does_not_touch_local_whisper_or_spawn_on_construct(self) -> None:
        e = RemoteWhisperEngine('base')
        self.assertFalse(e.loaded)
        self.assertIsNone(e._proc)
        self.assertTrue(callable(e.transcribe) and callable(e.load) and callable(e.close))
        # Closing a never-started engine must be a harmless no-op.
        e.close()


if __name__ == '__main__':
    unittest.main()