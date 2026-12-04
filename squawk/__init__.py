# SPDX-License-Identifier: GPL-3.0-only
"""Squawk — live ADS-B flight tracker for the Linux desktop."""

__version__ = "0.5.0"

REPO_URL = "https://github.com/NyxeI/squawk"
# Identifies the app (as API and OSM tile policies ask) without linking requests to an account.
USER_AGENT = f"Squawk/{__version__}"
HTTP_TIMEOUT_S = 10
