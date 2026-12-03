# SPDX-License-Identifier: GPL-3.0-only
"""Serves the map page from squawk://app/ instead of file://.

With file:// the page needs LocalContentCanAccessFileUrls, which would let any script running
in it (e.g. through an escaping bug in API-supplied text) read files from your home directory.
The custom scheme serves only the files below web/ and keeps that switch off.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QFile, QIODevice, QUrl
from PySide6.QtWebEngineCore import (QWebEngineUrlRequestJob, QWebEngineUrlScheme,
                                     QWebEngineUrlSchemeHandler)

SCHEME = b"squawk"
HOST = "app"
HOME = QUrl("squawk://app/index.html")

MIME = {".html": b"text/html", ".js": b"text/javascript", ".css": b"text/css",
        ".png": b"image/png", ".svg": b"image/svg+xml", ".woff2": b"font/woff2"}
# Provided by Qt itself; the page loads it as squawk://app/qwebchannel.js.
QWEBCHANNEL_JS = ":/qtwebchannel/qwebchannel.js"


def register_scheme() -> None:
    """Must run before the QApplication is created."""
    s = QWebEngineUrlScheme(SCHEME)
    s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    s.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.CorsEnabled)
    QWebEngineUrlScheme.registerScheme(s)


def is_home(url: QUrl) -> bool:
    return url.scheme() == SCHEME.decode() and url.host() == HOST and url.path() == "/index.html"


def resolve(root: Path, path: str) -> tuple[bytes, bytes] | None:
    """(data, mime) for a request path below root, or None if it may not be served."""
    if path == "/qwebchannel.js":
        f = QFile(QWEBCHANNEL_JS)
        if not f.open(QIODevice.ReadOnly):
            return None
        return bytes(f.readAll().data()), MIME[".js"]
    # "\\" and ":" are separators or drive/stream markers on Windows. web/ uses neither, so
    # refuse them on every platform and the same rules apply on Linux and Windows.
    if "\\" in path or ":" in path:
        return None
    root = root.resolve()
    try:
        target = (root / path.lstrip("/")).resolve()
    except (OSError, ValueError):
        return None
    if not target.is_relative_to(root) or not target.is_file() or target.suffix not in MIME:
        return None
    # Exact match only. Windows resolves case-insensitively and returns the on-disk case
    # (INDEX.HTML -> index.html); requiring the request to name the real path keeps the rules
    # identical on Linux and Windows. Chromium normalizes request paths, so the page itself
    # never sends "..", "." or double slashes.
    if target.relative_to(root).as_posix() != path.lstrip("/"):
        return None
    try:
        return target.read_bytes(), MIME[target.suffix]
    except OSError:
        return None


class WebSchemeHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = root

    def requestStarted(self, job: QWebEngineUrlRequestJob):
        url = job.requestUrl()
        if bytes(job.requestMethod().data()) != b"GET" or url.host() != HOST:
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        hit = resolve(self.root, url.path())
        if hit is None:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        data, mime = hit
        buf = QBuffer(job)  # owned by the job, freed with it
        buf.setData(data)
        buf.open(QIODevice.ReadOnly)
        job.reply(mime, buf)
