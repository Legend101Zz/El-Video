"""Generate a short test fixture: 3 solid-colour scenes with TTS speech.

Run with the repo venv active:
    python tests/fixtures/generate_sample.py
Output: tests/fixtures/sample.mp4 (gitignored)
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures"
FIXTURES.mkdir(parents=True, exist_ok=True)

SCENES = [
    ("red", "Hello and welcome to El Video."),
    ("green", "This product is amazing."),
    ("blue", "Get fifty percent off today."),
]


def run(cmd: list[str], **kwargs):
    print("$", " ".join(cmd), file=sys.stderr)
    subprocess.run(cmd, check=True, **kwargs)


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]).decode().strip()
    return float(out)


def main() -> int:
    if shutil.which("say") is None or shutil.which("ffmpeg") is None:
        print("Requires macOS `say` and `ffmpeg`", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(dir=FIXTURES) as td:
        tmp = Path(td)
        scene_files: list[Path] = []
        durations: list[float] = []

        for i, (colour, text) in enumerate(SCENES):
            aiff = tmp / f"scene_{i:03d}.aiff"
            mp4 = tmp / f"scene_{i:03d}.mp4"
            run(["say", "-o", str(aiff), text])
            dur = ffprobe_duration(aiff)
            # Round up to nearest 0.5s so each scene has a tiny tail of silence;
            # this keeps total duration deterministic and aids cut testing.
            dur = max(dur, 3.0)
            run([
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", f"color=c={colour}:s=640x480:r=30",
                "-i", str(aiff),
                "-shortest",
                "-t", str(dur),
                "-c:v", "libx264", "-c:a", "aac", "-b:a", "128k",
                "-pix_fmt", "yuv420p",
                str(mp4),
            ])
            scene_files.append(mp4)
            durations.append(dur)

        list_file = tmp / "concat_list.txt"
        list_file.write_text(
            "\n".join(f"file '{p.name}'" for p in scene_files) + "\n"
        )
        sample = FIXTURES / "sample.mp4"
        run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-c", "copy",
            str(sample),
        ], cwd=str(tmp))

    total = ffprobe_duration(sample)
    print(f"Wrote {sample} ({total:.2f}s across {len(SCENES)} scenes)")
    print("Scene durations:", json.dumps(durations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
