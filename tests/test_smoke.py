# SPDX-License-Identifier: GPL-3.0-only
"""Launch the real app offscreen in --mock mode and check for JS errors (SPEC §10)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets", exc_type=ImportError)

ROOT = Path(__file__).resolve().parent.parent


def test_smoke_offscreen(tmp_path):
    shot = tmp_path / "smoke.png"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
               XDG_CONFIG_HOME=str(tmp_path / "config"),  # don't touch real settings
               XDG_DATA_HOME=str(tmp_path / "data"),
               XDG_CACHE_HOME=str(tmp_path / "cache"))  # don't read or fill the real tile cache
    proc = subprocess.run(
        [sys.executable, "-m", "squawk", "--mock", "--smoke-test", "5", "--screenshot", str(shot)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
    lines = [l for l in proc.stdout.splitlines() if l.startswith("{")]
    assert lines, f"no result line\nstdout:{proc.stdout}\nstderr:{proc.stderr[-3000:]}"
    result = json.loads(lines[-1])
    assert result["js_errors"] == []
    assert result["stats"]["count"] > 0
    assert proc.returncode == 0, proc.stderr[-3000:]
    assert shot.exists() and shot.stat().st_size > 0
