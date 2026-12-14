"""Read and write the one Kubernetes Secret that holds Vault's credentials.

Only three API calls are needed (get, create, patch), so the tool talks to
the API server directly instead of pulling in the full Kubernetes client.
"""

from __future__ import annotations

import base64
import binascii
import ssl
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast, override

import httpx

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

SERVICE_ACCOUNT_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")

# Keys of the Secret.
UNSEAL_KEY = "unseal-key"
ROOT_TOKEN = "root-token"  # noqa: S105 - the name of a key, not a password.


class KubernetesError(Exception):
    """The Kubernetes API answered with an unexpected status or body."""


class ServiceAccountAuth(httpx.Auth):
    """Bearer authentication with the pod's service account token.

    The token file is read on every request: kubelet rotates projected
    tokens, so a token read once at startup expires.

    Args:
        token_path: Path of the token file.
    """

    def __init__(self, token_path: Path) -> None:
        """Remember where the token file is."""
        self._token_path = token_path

    @override
    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        token = self._token_path.read_text(encoding="utf-8").strip()
        request.headers["Authorization"] = f"Bearer {token}"
        yield request


def in_cluster_client(env: Mapping[str, str], service_account_dir: Path = SERVICE_ACCOUNT_DIR) -> httpx.Client:
    """Build an HTTP client for the API server, from inside a pod.

    Args:
        env: The environment; kubelet sets ``KUBERNETES_SERVICE_HOST`` and ``KUBERNETES_SERVICE_PORT``.
        service_account_dir: Directory with the mounted ``token`` and ``ca.crt``.

    Returns:
        A client with the API server as base URL, its CA and the token.

    Raises:
        KubernetesError: Not running inside a pod.
    """
    host = env.get("KUBERNETES_SERVICE_HOST")
    port = env.get("KUBERNETES_SERVICE_PORT", "443")
    if not host:
        msg = "KUBERNETES_SERVICE_HOST is not set: not running inside a pod"
        raise KubernetesError(msg)
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    return httpx.Client(
        base_url=f"https://{host}:{port}",
        verify=ssl.create_default_context(cafile=service_account_dir / "ca.crt"),
        auth=ServiceAccountAuth(service_account_dir / "token"),
        timeout=10.0,
    )


class SecretStore:
    """Get, create and patch one Secret.

    Args:
        http: An ``httpx.Client`` whose ``base_url`` is the API server.
        namespace: Namespace of the Secret.
        name: Name of the Secret.
    """

    def __init__(self, http: httpx.Client, namespace: str, name: str) -> None:
        """Wrap an HTTP client and the Secret's coordinates."""
        self._http = http
        self._name = name
        self._collection = f"/api/v1/namespaces/{namespace}/secrets"
        self._url = f"{self._collection}/{name}"

    def read(self) -> dict[str, str] | None:
        """Read the Secret's data.

        Returns:
            The decoded key/value pairs (empty if the Secret has no data), or
            None if the Secret does not exist.

        Raises:
            KubernetesError: The API call failed or a value is not valid base64.
        """
        response = self._http.get(self._url)
        if response.status_code == HTTPStatus.NOT_FOUND:
            return None
        body = _json(response, f"get secret {self._name}")
        data: object = body.get("data", {})
        if data is None:  # a Secret created without data
            data = {}
        if not isinstance(data, dict):
            msg = f"secret {self._name}: data is not a mapping"
            raise KubernetesError(msg)
        decoded: dict[str, str] = {}
        for key, value in cast("dict[str, object]", data).items():
            try:
                decoded[key] = base64.b64decode(str(value), validate=True).decode()
            except (binascii.Error, UnicodeDecodeError) as error:
                msg = f"secret {self._name}: key {key} is not valid base64 text"
                raise KubernetesError(msg) from error
        return decoded

    def ensure_exists(self) -> None:
        """Create the Secret, empty, if it does not exist.

        Called before ``sys/init``: if the tool cannot write the Secret, it
        must find out before Vault hands over keys it will never show again.

        Raises:
            KubernetesError: The API call failed.
        """
        response = self._http.post(
            self._collection,
            json={
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {
                    "name": self._name,
                    "labels": {"app.kubernetes.io/managed-by": "vault-bootstrap"},
                },
                "type": "Opaque",
            },
        )
        if response.status_code == HTTPStatus.CONFLICT:
            return
        _json(response, f"create secret {self._name}")

    def write(self, data: Mapping[str, str]) -> None:
        """Set keys of the Secret, keeping the others.

        Args:
            data: The key/value pairs to set.

        Raises:
            KubernetesError: The API call failed.
        """
        encoded = {key: base64.b64encode(value.encode()).decode() for key, value in data.items()}
        response = self._http.patch(
            self._url,
            json={"data": encoded},
            headers={"Content-Type": "application/merge-patch+json"},
        )
        _json(response, f"patch secret {self._name}")


def _json(response: httpx.Response, what: str) -> dict[str, object]:
    if not response.is_success:
        msg = f"{what}: HTTP {response.status_code}"
        raise KubernetesError(msg)
    try:
        body: object = response.json()
    except ValueError as error:
        msg = f"{what}: the answer is not JSON"
        raise KubernetesError(msg) from error
    if not isinstance(body, dict):
        msg = f"{what}: the answer is not a JSON object"
        raise KubernetesError(msg)
    return cast("dict[str, object]", body)
