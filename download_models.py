# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from pathlib import Path

from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / 'models'
REPOS = {
    'tiny': 'Systran/faster-whisper-tiny',
    'base': 'Systran/faster-whisper-base',
    'small': 'Systran/faster-whisper-small',
}


def main() -> None:
    for key, repo_id in REPOS.items():
        target = MODELS / f'whisper-{key}'
        target.mkdir(parents=True, exist_ok=True)
        print(f'Downloading {repo_id} -> {target}')
        snapshot_download(repo_id=repo_id, local_dir=str(target))
    print('Готово. Модели лежат в models/whisper-tiny, whisper-base и whisper-small.')


if __name__ == '__main__':
    main()
