"""Saving files so that pulling the plug at any moment leaves the old file or the new one, never half."""
from __future__ import annotations

import os
from pathlib import Path


def save_text(path: Path, text: str, private: bool = False) -> None:
    """Slow on an SD card, so call it away from the render thread. The file keeps its owner and permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    before = path.stat() if path.exists() else None
    temporary = path.with_name(f"{path.name}.new")
    temporary.unlink(missing_ok=True)      # one left by an earlier power cut may have the wrong permissions
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 if private else 0o644)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        if before:
            os.fchmod(file.fileno(), 0o600 if private else before.st_mode & 0o777)
            if os.geteuid() == 0:
                os.fchown(file.fileno(), before.st_uid, before.st_gid)
        os.fsync(file.fileno())
    temporary.replace(path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)                   # the swap itself has to reach the card too
    finally:
        os.close(folder)
