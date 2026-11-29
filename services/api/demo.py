"""
Public demo mode for the hosted Docu-Sync (DOCUSYNC_DEMO_MODE=1).

- No GitHub token: /create-pr returns a preview of the README change instead of opening a PR.
- Gemini calls are rate limited per visitor and capped per day, so the free key cannot be drained.
"""

import difflib
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from updater import ensure_markers_exist, replace_between_markers

DEMO_MODE = os.getenv("DOCUSYNC_DEMO_MODE", "0") == "1"
PER_VISITOR_PER_HOUR = int(os.getenv("DEMO_RUNS_PER_HOUR", "6"))
DAILY_CAP = int(os.getenv("DEMO_DAILY_CAP", "200"))

SAMPLE_README_PATH = Path(__file__).parent / "static" / "samples" / "README.md"

_lock = threading.Lock()
_visitor_hits: dict[str, deque] = defaultdict(deque)
_day = {"date": None, "count": 0}


def sample_readme() -> str:
    return SAMPLE_README_PATH.read_text(encoding="utf-8")


def client_ip(request) -> str:
    fwd = request.headers.get("X-Forwarded-For", "")
    return fwd.split(",")[0].strip() if fwd else (request.remote_addr or "unknown")


def check_quota(ip: str) -> str | None:
    """Count one Gemini-backed call. Returns an error message if over a limit, else None."""
    now = time.time()
    today = time.strftime("%Y-%m-%d", time.gmtime(now))
    with _lock:
        if _day["date"] != today:
            _day["date"], _day["count"] = today, 0
        if _day["count"] >= DAILY_CAP:
            return ("The public demo has reached its daily limit for AI calls. "
                    "Please try again tomorrow, or run Docu-Sync locally from the GitHub repo.")
        hits = _visitor_hits[ip]
        while hits and now - hits[0] > 3600:
            hits.popleft()
        # Each pipeline run makes two Gemini-backed calls (detect + generate)
        if len(hits) >= PER_VISITOR_PER_HOUR * 2:
            return ("You've reached the demo limit for this hour. "
                    "Please try again later, or run Docu-Sync locally from the GitHub repo.")
        hits.append(now)
        _day["count"] += 1
    return None


def preview_pr(new_text: str, branch: str, readme: str | None = None) -> dict:
    """Build the README change Docu-Sync would commit, without touching GitHub."""
    current = readme if readme and readme.strip() else sample_readme()
    _, with_markers = ensure_markers_exist(current)
    updated = replace_between_markers(with_markers, new_text)
    diff = "".join(difflib.unified_diff(
        current.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile="a/README.md",
        tofile="b/README.md",
    ))
    return {
        "success": True,
        "preview": True,
        "branch": branch,
        "title": "docs: auto-update documentation via Docu-Sync",
        "diff": diff,
        "updated_readme": updated,
        "note": "Public demo: this is the change Docu-Sync would commit. "
                "With a GitHub token configured, it opens this as a pull request.",
    }
