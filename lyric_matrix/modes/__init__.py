"""Mode discovery. Drop a .py file with a Mode subclass in here and it is found."""
from __future__ import annotations

import importlib
import logging
import pkgutil

from .base import Mode, Services

log = logging.getLogger(__name__)

__all__ = ["Mode", "Services", "discover"]


def discover() -> dict[str, type[Mode]]:
    """Import every file in this folder and return {mode name: class}.

    A file that fails to import is logged and left out.
    """
    for module in pkgutil.iter_modules(__path__):
        if module.name == "base":
            continue
        try:
            importlib.import_module(f"{__name__}.{module.name}")
        except Exception:
            log.exception("mode_import_failed", extra={"file": f"{module.name}.py"})
    return dict(Mode.registry)
