"""The loop, the probes and the command-line entry point."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import httpx

from tests.conftest import DESIRED_YAML
from vault_bootstrap import app
from vault_bootstrap.health import Health, serve
from vault_bootstrap.reconcile import BootstrapError, PassResult
from vault_bootstrap.vault import VaultError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    import pytest

    from tests.fakes import FakeKubernetes, FakeVault


class ScriptedReconciler:
    """Plays back a list of outcomes, one per pass, then stops the loop."""

    def __init__(self, outcomes: list[PassResult | Exception], stop: threading.Event) -> None:
        """Keep the outcomes and the event to set after the last one."""
        self.outcomes = outcomes
        self.stop = stop
        self.passes = 0

    def reconcile(self) -> PassResult:
        """Return or raise the next outcome."""
        outcome = self.outcomes[self.passes]
        self.passes += 1
        if self.passes == len(self.outcomes):
            self.stop.set()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClock:
    """A monotonic clock the test moves by hand."""

    def __init__(self) -> None:
        """Start at zero."""
        self.now = 0.0

    def __call__(self) -> float:
        """Return the current time."""
        return self.now


def test_health_tracks_progress_and_readiness() -> None:
    """Alive while passes keep finishing; ready only after a successful pass."""
    clock = FakeClock()
    health = Health(stale_after=60, clock=clock)
    assert health.alive()
    assert not health.ready()

    health.record(ok=True)
    assert health.ready()

    clock.now = 61
    assert not health.alive()
    health.record(ok=False)
    assert health.alive()
    assert not health.ready()


def test_probe_endpoints() -> None:
    """/healthz and /readyz answer 200 or 503; anything else is 404."""
    health = Health(stale_after=60)
    server = serve(health, port=0, host="127.0.0.1")
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert httpx.get(f"{base}/healthz").status_code == 200
        assert httpx.get(f"{base}/readyz").status_code == 503
        health.record(ok=True)
        assert httpx.get(f"{base}/readyz").status_code == 200
        assert httpx.get(f"{base}/metrics").status_code == 404
    finally:
        server.shutdown()


def test_run_retries_failed_passes(caplog: pytest.LogCaptureFixture) -> None:
    """A failed pass is logged and the loop carries on; changes are logged too."""
    stop = threading.Event()
    reconciler = ScriptedReconciler(
        [VaultError("connection refused"), BootstrapError("sealed"), PassResult(changes=["unsealed Vault"])],
        stop,
    )
    health = Health(stale_after=60)

    with caplog.at_level("INFO", logger="vault_bootstrap"):
        ok = app.run(reconciler, health, interval=0, stop=stop)

    assert ok
    assert reconciler.passes == 3
    assert health.ready()
    assert "pass failed: connection refused" in caplog.text
    assert "unsealed Vault" in caplog.text


def test_run_once_reports_failure() -> None:
    """--once returns the outcome of its only pass."""
    stop = threading.Event()
    reconciler = ScriptedReconciler([httpx.ConnectError("no route"), PassResult()], stop)

    ok = app.run(reconciler, Health(stale_after=60), interval=0, stop=stop, once=True)

    assert not ok
    assert reconciler.passes == 1


def test_main_reports_configuration_errors(caplog: pytest.LogCaptureFixture) -> None:
    """A missing variable stops the program with exit code 2."""
    assert app.main([], env={}) == app.EXIT_CONFIG
    assert "VAULT_ADDR is required" in caplog.text


def test_main_once_against_the_fakes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_vault: FakeVault,
    fake_kubernetes: FakeKubernetes,
) -> None:
    """End to end: environment, config file, one pass, exit code 0."""
    config = tmp_path / "desired.yaml"
    config.write_text(DESIRED_YAML)

    def kubernetes_client(_env: Mapping[str, str]) -> httpx.Client:
        return httpx.Client(base_url="https://k8s", transport=fake_kubernetes.transport())

    def vault_client(address: str) -> httpx.Client:
        return httpx.Client(base_url=address, transport=fake_vault.transport())

    monkeypatch.setattr(app, "in_cluster_client", kubernetes_client)
    monkeypatch.setattr(app, "vault_http", vault_client)
    env = {
        "VAULT_ADDR": "http://vault:8200",
        "VAULT_BOOTSTRAP_CONFIG": str(config),
        "VAULT_BOOTSTRAP_NAMESPACE": "vault",
        "VAULT_BOOTSTRAP_SECRET": "vault-bootstrap",
    }

    assert app.main(["--once"], env=env) == app.EXIT_OK
    assert fake_vault.initialized
    assert not fake_vault.sealed

    fake_vault.stay_sealed = True
    fake_vault.reboot()
    assert app.main(["--once"], env=env) == app.EXIT_PASS_FAILED
