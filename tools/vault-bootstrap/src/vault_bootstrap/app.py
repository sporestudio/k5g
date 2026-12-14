"""Command-line entry point: the reconcile loop.

Configuration errors stop the program at startup (exit code 2). Errors
during a pass are logged and retried on the next pass: Vault may simply not
be up yet. ``--once`` runs a single pass, for debugging and smoke tests.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
from typing import TYPE_CHECKING, Protocol

import httpx

from vault_bootstrap.config import ConfigError, Settings, load_desired_state
from vault_bootstrap.health import Health, serve
from vault_bootstrap.kube import KubernetesError, SecretStore, in_cluster_client
from vault_bootstrap.reconcile import BootstrapError, PassResult, Reconciler
from vault_bootstrap.vault import VaultClient, VaultError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from types import FrameType

logger = logging.getLogger("vault_bootstrap")

EXIT_OK = 0
EXIT_PASS_FAILED = 1
EXIT_CONFIG = 2

# A pass can fail on these and succeed later (Vault starting, API hiccup).
RETRYABLE = (VaultError, KubernetesError, BootstrapError, httpx.HTTPError)


class Reconciles(Protocol):
    """Anything that can run a reconcile pass."""

    def reconcile(self) -> PassResult:
        """Run one pass and return what it changed."""
        ...


def vault_http(address: str) -> httpx.Client:
    """Build the HTTP client for Vault.

    Args:
        address: Base URL of the Vault API.

    Returns:
        The client.
    """
    return httpx.Client(base_url=address, timeout=10.0)


def run(
    reconciler: Reconciles,
    health: Health,
    interval: float,
    stop: threading.Event,
    *,
    once: bool = False,
) -> bool:
    """Run reconcile passes until ``stop`` is set, or once.

    Args:
        reconciler: Does one pass.
        health: Records the outcome of every pass.
        interval: Seconds to wait between passes.
        stop: Set it to end the loop after the current pass.
        once: Run a single pass and return.

    Returns:
        Whether the last pass succeeded.
    """
    ok = False
    while not stop.is_set():
        try:
            result = reconciler.reconcile()
        except RETRYABLE as error:
            ok = False
            logger.error("pass failed: %s", error)  # noqa: TRY400 - an expected, retried failure; no traceback.
        else:
            ok = True
            for change in result.changes:
                logger.info("%s", change)
        health.record(ok=ok)
        if once:
            break
        stop.wait(interval)
    return ok


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Parse arguments, build the clients and run the loop.

    Args:
        argv: Command-line arguments without the program name; defaults to ``sys.argv[1:]``.
        env: The environment; defaults to ``os.environ``.

    Returns:
        The process exit code.
    """
    parser = argparse.ArgumentParser(prog="vault-bootstrap", description=__doc__)
    parser.add_argument("--once", action="store_true", help="run a single reconcile pass and exit")
    args = parser.parse_args(argv)
    environment = os.environ if env is None else env

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    # httpx logs every request at INFO; the URLs are harmless but noisy.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        settings = Settings.from_env(environment)
        desired = load_desired_state(settings.config_path.read_text(encoding="utf-8"))
        kubernetes = in_cluster_client(environment)
    except (ConfigError, KubernetesError, OSError) as error:
        logger.error("configuration error: %s", error)  # noqa: TRY400 - a clear message is enough; no traceback.
        return EXIT_CONFIG

    stop = threading.Event()

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        logger.info("received signal %d, stopping", signum)
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    health = Health(stale_after=max(60.0, settings.interval * 6))
    server = None if args.once else serve(health, settings.health_port)
    with vault_http(settings.vault_addr) as vault, kubernetes:
        reconciler = Reconciler(
            VaultClient(vault),
            SecretStore(kubernetes, settings.namespace, settings.secret_name),
            desired,
        )
        logger.info("reconciling %s every %.0f s", settings.vault_addr, settings.interval)
        ok = run(reconciler, health, settings.interval, stop, once=args.once)
    if server is not None:
        server.shutdown()
    return EXIT_OK if ok or not args.once else EXIT_PASS_FAILED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
