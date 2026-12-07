"""Vercel serverless entry point for the API.

Vercel's Python runtime serves a module-level `handler` (a BaseHTTPRequestHandler
subclass). We reuse the *exact same* request handler as the local server, so the
API behaves identically whether it runs locally (server.py) or on Vercel.

`vercel.json` rewrites every /api/* request to this function; the handler routes
internally on the request path. The static frontend is served by Vercel from
`public/`, so this function only ever handles /api/* and /healthz.
"""
import os
import sys

# The backend modules (backend/engine/quality/valuation/holdings) live at the repo
# root, one level above this api/ folder — add it to the import path.
# NOTE: the HTTP handler module is named backend.py (NOT server.py) on purpose:
# Vercel's Python runtime treats a root-level server.py/app.py/index.py/main.py
# as a standalone app entrypoint, which suppresses the /api file-based functions.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backend import Handler  # noqa: E402

# Vercel's @vercel/python builder statically scans this file for a top-level
# `app`, `application`, or `handler`. An `import ... as handler` ALIAS is not
# recognised by that scan, so we define `handler` as a real subclass here
# (identical behaviour to backend.Handler — a BaseHTTPRequestHandler subclass).
class handler(Handler):  # noqa: E402  (Vercel uses this class as the request handler)
    pass
