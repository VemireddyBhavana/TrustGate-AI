from __future__ import annotations

import os
from pathlib import Path


def ensure_video_directory(path: Path, *, shared_group: bool = False) -> None:
    if path.is_symlink():
        raise OSError("Video storage path cannot be a symbolic link.")
    path.mkdir(mode=0o770 if shared_group else 0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise OSError("Video storage directory is unavailable.")
    if os.name == "posix":
        os.chmod(path, 0o2770 if shared_group else 0o700)
