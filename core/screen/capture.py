"""Capture screenshots on macOS."""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def capture_region_interactive() -> bytes | None:
    """
    User selects a screen region with the system crosshair (screencapture -i).
    Returns None if cancelled or capture failed.
    """
    path = Path(tempfile.mktemp(suffix=".png", prefix="lazur_"))
    try:
        result = subprocess.run(
            ["/usr/sbin/screencapture", "-i", "-x", "-t", "png", str(path)],
            capture_output=True,
            timeout=120,
        )
        if result.returncode != 0:
            logger.info("screencapture cancelled (code %s)", result.returncode)
            return None
        if not path.exists():
            return None
        data = path.read_bytes()
        if len(data) < 200:
            logger.warning("screencapture too small: %d bytes", len(data))
            return None
        return data
    except subprocess.TimeoutExpired:
        logger.warning("screencapture timed out")
        return None
    except Exception:
        logger.exception("interactive screencapture failed")
        return None
    finally:
        path.unlink(missing_ok=True)
