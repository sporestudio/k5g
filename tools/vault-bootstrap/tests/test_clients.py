"""Edge cases of the Vault and Kubernetes clients."""

from __future__ import annotations

import base64
import shutil
import subprocess
from typing import TYPE_CHECKING

import httpx
import pytest

from vault_bootstrap.kube import KubernetesError, SecretStore, ServiceAccountAuth, in_cluster_client
from vault_bootstrap.vault import VaultClient, VaultError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from tests.fakes import FakeKubernetes


def vault_with(handler: Callable[[httpx.Request], httpx.Response]) -> VaultClient:
    """A Vault client whose every request is answered by ``handler``."""
    return VaultClient(httpx.Client(base_url="http://vault", transport=httpx.MockTransport(handler)))


def store_with(handler: Callable[[httpx.Request], httpx.Response]) -> SecretStore:
    """A SecretStore whose every request is answered by ``handler``."""
    return SecretStore(httpx.Client(base_url="https://k8s", transport=httpx.MockTransport(handler)), "vault", "s")


def test_vault_errors_show_status_and_vault_message() -> None:
    """Vault's own error text is reported; the request body is not."""
    client = vault_with(lambda _: httpx.Response(400, json={"errors": ["bad thing", "worse thing"]}))

    with pytest.raises(VaultError, match=r"sys/unseal: HTTP 400: bad thing; worse thing") as error:
        client.unseal("super-secret-key")

    assert "super-secret-key" not in str(error.value)


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(502, text="<html>proxy</html>"), "HTTP 502: Bad Gateway"),
        (httpx.Response(200, text="not json"), "not JSON"),
        (httpx.Response(200, json=["a", "list"]), "not a JSON object"),
        (httpx.Response(200, json={"initialized": "yes", "sealed": False}), "not a boolean"),
    ],
)
def test_vault_rejects_unexpected_answers(response: httpx.Response, message: str) -> None:
    """Malformed answers raise VaultError instead of propagating bad data."""
    client = vault_with(lambda _: response)

    with pytest.raises(VaultError, match=message):
        client.seal_status()


@pytest.mark.parametrize(
    "body",
    [{"keys": [], "root_token": "t"}, {"keys": ["k"], "root_token": ""}, {"root_token": "t"}],
)
def test_vault_init_needs_a_key_and_a_token(body: dict[str, object]) -> None:
    """An init answer without credentials is an error, not an empty Secret."""
    client = vault_with(lambda _: httpx.Response(200, json=body))

    with pytest.raises(VaultError):
        client.initialize()


def test_vault_reads_answers_without_the_data_envelope() -> None:
    """Older answers list mounts at the top level; non-mount keys are ignored."""
    body = {"kv/": {"type": "kv"}, "request_id": "x", "lease_duration": 0}
    vault = vault_with(lambda _: httpx.Response(200, json=body)).with_token("t")

    assert vault.secret_engines() == {"kv": {"type": "kv"}}


def test_vault_rejects_mounts_that_are_not_a_mapping() -> None:
    """A data field of the wrong shape is an error."""
    vault = vault_with(lambda _: httpx.Response(200, json={"data": ["kv/"]})).with_token("t")

    with pytest.raises(VaultError, match="unexpected answer"):
        vault.auth_methods()


def test_vault_answers_need_data() -> None:
    """Endpoints that wrap their answer in data fail without it."""
    vault = vault_with(lambda _: httpx.Response(200, json={"warnings": []})).with_token("t")

    with pytest.raises(VaultError, match="no data"):
        vault.policy("p")


def test_vault_role_tolerates_missing_fields() -> None:
    """Fields Vault leaves out read as empty, so any difference triggers a rewrite."""
    vault = vault_with(lambda _: httpx.Response(200, json={"data": {"token_ttl": "1h"}})).with_token("t")

    role = vault.kubernetes_role("r")

    assert role is not None
    assert (role.service_accounts, role.token_ttl) == ((), 0)


def test_vault_kubernetes_host_empty_config() -> None:
    """A configuration without a host reads as no configuration."""
    vault = vault_with(lambda _: httpx.Response(200, json={"data": {"kubernetes_host": ""}})).with_token("t")

    assert vault.kubernetes_host() is None


def test_vault_kv_write_other_errors() -> None:
    """A KV write refused for another reason than check-and-set is an error."""
    vault = vault_with(lambda _: httpx.Response(403, json={"errors": ["permission denied"]})).with_token("t")

    with pytest.raises(VaultError, match="permission denied"):
        vault.create_kv_secret("kv", "a", {"k": "v"})


def test_secret_store_round_trip(store: SecretStore, fake_kubernetes: FakeKubernetes) -> None:
    """Create, patch and read a Secret; values travel base64-encoded."""
    assert store.read() is None

    store.ensure_exists()
    store.ensure_exists()  # a conflict is fine
    assert store.read() == {}

    store.write({"a": "1"})
    store.write({"b": "2"})
    assert store.read() == {"a": "1", "b": "2"}

    patch = fake_kubernetes.requests[-3]
    assert patch.method == "PATCH"
    assert patch.headers["Content-Type"] == "application/merge-patch+json"


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, json={"data": {"k": "%%%"}}), "not valid base64"),
        (httpx.Response(200, json={"data": {"k": base64.b64encode(b"\xff").decode()}}), "not valid base64"),
        (httpx.Response(200, json={"data": ["k"]}), "not a mapping"),
        (httpx.Response(200, text="nope"), "not JSON"),
        (httpx.Response(200, json=[]), "not a JSON object"),
        (httpx.Response(403, json={}), "HTTP 403"),
    ],
)
def test_secret_store_rejects_bad_answers(response: httpx.Response, message: str) -> None:
    """Malformed answers raise KubernetesError."""
    with pytest.raises(KubernetesError, match=message):
        store_with(lambda _: response).read()


def test_service_account_token_is_read_on_every_request(tmp_path: Path) -> None:
    """A rotated token is picked up without a restart."""
    token = tmp_path / "token"
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["Authorization"])
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handler), auth=ServiceAccountAuth(token)) as http:
        token.write_text("first\n")
        http.get("https://k8s/api")
        token.write_text("second")
        http.get("https://k8s/api")

    assert seen == ["Bearer first", "Bearer second"]


def test_in_cluster_client_outside_a_pod() -> None:
    """Without the kubelet's variables there is no API server to talk to."""
    with pytest.raises(KubernetesError, match="not running inside a pod"):
        in_cluster_client({})


@pytest.fixture
def ca_file(tmp_path: Path) -> Path:
    """A throwaway self-signed CA certificate, so the client can build its TLS context."""
    openssl = shutil.which("openssl")
    if openssl is None:  # pragma: no cover - openssl is on every supported runner.
        pytest.skip("openssl is not installed")
    path = tmp_path / "ca.crt"
    subprocess.run(  # noqa: S603 - fixed arguments, no user input.
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=test-ca",
            "-keyout",
            str(tmp_path / "ca.key"),
            "-out",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


@pytest.mark.parametrize(
    ("host", "base_url"),
    [("10.96.0.1", "https://10.96.0.1:6443"), ("fd00::1", "https://[fd00::1]:6443")],
)
def test_in_cluster_client_base_url(ca_file: Path, host: str, base_url: str) -> None:
    """The base URL comes from the kubelet's variables; IPv6 literals get brackets."""
    client = in_cluster_client({"KUBERNETES_SERVICE_HOST": host, "KUBERNETES_SERVICE_PORT": "6443"}, ca_file.parent)

    assert str(client.base_url).rstrip("/") == base_url
