"""Narration tracking: builds the SRT subtitle file + demo_manifest.json.

The recorder calls ``begin_step(name, narration, duration_s)`` at the start
of each beat and ``finalize()`` at the end. The output is exact-frame-aligned
subtitles a video editor can drop straight into DaVinci or Premiere.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _fmt_srt_time(seconds: float) -> str:
    """00:00:00,000 format."""
    if seconds < 0:
        seconds = 0.0
    total_ms = int(round(seconds * 1000))
    h, rem = divmod(total_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


@dataclass
class StepRecord:
    idx: int
    name: str
    action: str
    narration: str
    start_s: float
    end_s: float
    screenshot: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


class Narrator:
    def __init__(self, subtitle_path: Path, manifest_path: Path,
                 base_url: str, storyboard_name: str = "Priya's 60-second walkthrough"):
        self.subtitle_path = Path(subtitle_path)
        self.manifest_path = Path(manifest_path)
        self.base_url = base_url
        self.storyboard_name = storyboard_name
        self.records: list[StepRecord] = []
        self._t = 0.0
        self._next_idx = 1

    def begin_step(self, name: str, action: str, narration: str, duration_s: float) -> StepRecord:
        rec = StepRecord(
            idx=self._next_idx, name=name, action=action,
            narration=narration.strip(),
            start_s=self._t, end_s=self._t + duration_s,
        )
        self.records.append(rec)
        self._next_idx += 1
        self._t += duration_s
        return rec

    @property
    def total_duration_s(self) -> float:
        return self._t

    def write_srt(self) -> None:
        lines: list[str] = []
        for r in self.records:
            if not r.narration:
                continue
            lines.append(str(r.idx))
            lines.append(f"{_fmt_srt_time(r.start_s)} --> {_fmt_srt_time(r.end_s)}")
            lines.append(r.narration)
            lines.append("")
        self.subtitle_path.parent.mkdir(parents=True, exist_ok=True)
        self.subtitle_path.write_text("\n".join(lines), encoding="utf-8")

    def write_manifest(self, video_path: Path | None = None) -> None:
        payload = {
            "storyboard_name": self.storyboard_name,
            "base_url": self.base_url,
            "total_duration_s": round(self._t, 3),
            "video_path": str(video_path) if video_path else None,
            "subtitle_path": str(self.subtitle_path),
            "steps": [
                {
                    "idx": r.idx,
                    "name": r.name,
                    "action": r.action,
                    "start_s": round(r.start_s, 3),
                    "end_s": round(r.end_s, 3),
                    "duration_s": round(r.end_s - r.start_s, 3),
                    "narration": r.narration,
                    "screenshot": r.screenshot,
                    "detail": r.detail,
                }
                for r in self.records
            ],
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        with self.manifest_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)

    def finalize(self, video_path: Path | None = None) -> None:
        self.write_srt()
        self.write_manifest(video_path)
