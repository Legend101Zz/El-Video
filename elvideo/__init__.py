"""El-Video: shot-level text index + typed edit-plan + deterministic ffmpeg render."""

import os
import shutil

__version__ = "0.1.0"

# Prefer a Homebrew "ffmpeg-full" installation (which includes libass and
# libfreetype) over the default Homebrew "ffmpeg" binary.
_FFMPEG_FULL_BIN = "/opt/homebrew/opt/ffmpeg-full/bin"
if os.path.isdir(_FFMPEG_FULL_BIN) and shutil.which("ffmpeg") != os.path.join(_FFMPEG_FULL_BIN, "ffmpeg"):
    os.environ["PATH"] = _FFMPEG_FULL_BIN + os.pathsep + os.environ.get("PATH", "")
