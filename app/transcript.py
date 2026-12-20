# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TranscriptEntry:
    """One final translated utterance kept in memory for the call journal."""

    at: float
    stream: str          # 'incoming' | 'outgoing'
    original: str
    translated: str
    ok: bool = True


def speaker_label(stream: str) -> str:
    return 'СОБЕСЕДНИК → ВЫ' if stream == 'incoming' else 'ВЫ → СОБЕСЕДНИК'


def _counts(entries: list[TranscriptEntry]) -> tuple[int, int]:
    incoming = sum(1 for e in entries if e.stream == 'incoming')
    return incoming, len(entries) - incoming


def format_transcript(entries: Iterable[TranscriptEntry]) -> str:
    """Plain-text journal: chronological finals with both original and translation."""
    ordered = sorted(entries, key=lambda e: e.at)
    incoming, outgoing = _counts(ordered)
    lines = [
        'ZERKALO · ЖУРНАЛ ПЕРЕВОДА',
        f'Финальных реплик: {len(ordered)}  ·  входящих: {incoming}  ·  исходящих: {outgoing}',
        '',
    ]
    if not ordered:
        lines.append('Пока нет финальных субтитров.')
        return '\n'.join(lines) + '\n'
    for entry in ordered:
        stamp = datetime.fromtimestamp(entry.at).strftime('%d.%m.%Y %H:%M:%S')
        lines.append(f'[{stamp}] {speaker_label(entry.stream)}')
        if entry.original:
            lines.append(f'  Оригинал: {entry.original}')
        if entry.ok and entry.translated and entry.translated.strip() != entry.original.strip():
            lines.append(f'  Перевод: {entry.translated}')
        elif not entry.ok:
            lines.append('  Перевод недоступен — показан оригинал.')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'