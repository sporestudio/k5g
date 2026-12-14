"""Liveness and readiness endpoints for the kubelet probes.

``/healthz`` answers 200 while the loop keeps running passes: a loop stuck
for longer than ``stale_after`` seconds makes it fail, and kubelet restarts
the pod. ``/readyz`` answers 200 when the last pass succeeded.
"""

from __future__ import annotations

import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from collections.abc import Callable


class Health:
    """Thread-safe record of the loop's progress.

    Args:
        stale_after: Seconds without a finished pass after which the loop counts as stuck.
        clock: Monotonic clock, replaceable in tests.
    """

    def __init__(self, stale_after: float, clock: Callable[[], float] = time.monotonic) -> None:
        """Start with no pass finished, counting from now."""
        self._lock = threading.Lock()
        self._stale_after = stale_after
        self._clock = clock
        self._last_pass = clock()
        self._ready = False

    def record(self, *, ok: bool) -> None:
        """Record a finished pass.

        Args:
            ok: Whether the pass succeeded.
        """
        with self._lock:
            self._last_pass = self._clock()
            self._ready = ok

    def alive(self) -> bool:
        """Return whether a pass finished recently enough.

        Returns:
            True if the loop is making progress.
        """
        with self._lock:
            return self._clock() - self._last_pass <= self._stale_after

    def ready(self) -> bool:
        """Return whether the last pass succeeded.

        Returns:
            True if Vault was in the desired state after the last pass.
        """
        with self._lock:
            return self._ready


def serve(health: Health, port: int, host: str = "0.0.0.0") -> ThreadingHTTPServer:  # noqa: S104 - probes come from kubelet, outside the pod.
    """Start the probe server in a daemon thread.

    Args:
        health: The state to report.
        port: TCP port; 0 picks a free one.
        host: Address to listen on.

    Returns:
        The running server; call ``shutdown()`` to stop it.
    """

    class Handler(BaseHTTPRequestHandler):
        @override
        def log_message(self, format: str, *args: object) -> None:
            """Keep probe requests out of the log."""

        def do_GET(self) -> None:
            """Answer the probes."""
            checks = {"/healthz": health.alive, "/readyz": health.ready}
            check = checks.get(self.path)
            if check is None:
                status = HTTPStatus.NOT_FOUND
            else:
                status = HTTPStatus.OK if check() else HTTPStatus.SERVICE_UNAVAILABLE
            body = f"{status.phrase}\n".encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, name="health", daemon=True).start()
    return server
