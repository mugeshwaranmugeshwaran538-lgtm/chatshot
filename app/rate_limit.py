"""Lightweight in-memory sliding-window rate limiter (no external DLLs needed)."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Callable

from flask import current_app, jsonify, request

_LOCK = threading.Lock()
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _client_key(scope: str) -> str:
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    ip = forwarded or request.remote_addr or "unknown"
    return f"{scope}:{ip}"


def reset_rate_limits() -> None:
    """Clear stored counters (useful in automated tests)."""
    with _LOCK:
        _BUCKETS.clear()


def rate_limit(scope: str, max_requests: int, window_seconds: int = 60) -> Callable[..., Any]:
    """Enforce a per-IP sliding-window rate limit on a Flask view."""

    def decorator(view_fn: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(view_fn)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            if not current_app.config.get("RATELIMIT_ENABLED", True):
                return view_fn(*args, **kwargs)

            now = time.monotonic()
            cutoff = now - window_seconds
            key = _client_key(scope)

            with _LOCK:
                dq = _BUCKETS[key]
                while dq and dq[0] <= cutoff:
                    dq.popleft()
                if len(dq) >= max_requests:
                    retry_after = max(1, int(dq[0] + window_seconds - now))
                    resp = jsonify(
                        {
                            "error": f"Too many requests. Please wait {retry_after}s and try again.",
                            "retry_after_seconds": retry_after,
                        }
                    )
                    resp.status_code = 429
                    resp.headers["Retry-After"] = str(retry_after)
                    return resp
                dq.append(now)

            return view_fn(*args, **kwargs)

        return wrapped

    return decorator
