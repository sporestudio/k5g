"""In-memory fakes of the Vault and Kubernetes HTTP APIs.

They are plugged in with ``httpx.MockTransport``, so the code under test
runs unchanged, down to the HTTP requests. Each fake keeps a list of the
writes it received: the idempotence tests assert that a second pass sends
none.
"""

from __future__ import annotations

import base64
import json
from typing import cast

import httpx

ROOT_TOKEN = "root-token-for-tests"  # noqa: S105 - a fake token for the fake Vault.
UNSEAL_KEY = "unseal-key-for-tests"
READS = {"GET"}


def _body(request: httpx.Request) -> dict[str, object]:
    if not request.content:
        return {}
    return cast("dict[str, object]", json.loads(request.content))


def _ok(payload: dict[str, object] | None = None) -> httpx.Response:
    if payload is None:
        return httpx.Response(204)
    return httpx.Response(200, json=payload)


def _error(status: int, message: str) -> httpx.Response:
    return httpx.Response(status, json={"errors": [message]})


class FakeVault:
    """A Vault server that keeps just enough state for the tool.

    It starts like a fresh server: uninitialized, sealed, with the default
    ``secret/`` engine, the token auth method and the default policy.
    """

    def __init__(self) -> None:
        """Start uninitialized and sealed."""
        self.initialized = False
        self.sealed = True
        self.stay_sealed = False  # makes every unseal fail, as with a wrong key
        self.mounts: dict[str, dict[str, object]] = {"secret": {"type": "kv", "options": {"version": "2"}}}
        self.auth: dict[str, dict[str, object]] = {"token": {"type": "token"}}
        self.kubernetes_config: dict[str, object] | None = None
        self.policies: dict[str, str] = {"default": "# default"}
        self.roles: dict[str, dict[str, object]] = {}
        self.kv: dict[str, dict[str, str]] = {}
        self.writes: list[str] = []

    def reboot(self) -> None:
        """Simulate a restart: the data survives, Vault comes back sealed."""
        self.sealed = True

    def transport(self) -> httpx.MockTransport:
        """Return a transport that routes requests to this fake."""
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:  # noqa: C901, PLR0911, PLR0912 - a router, one branch per endpoint.
        """Answer one request like Vault would."""
        path = request.url.path.removeprefix("/v1/")
        if request.method not in READS:
            self.writes.append(f"{request.method} {path}")

        if path == "sys/seal-status":
            return _ok({"initialized": self.initialized, "sealed": self.sealed})
        if path == "sys/init":
            if self.initialized:
                return _error(400, "Vault is already initialized")
            self.initialized = True
            return _ok({"keys": [UNSEAL_KEY], "keys_base64": ["dW5zZWFs"], "root_token": ROOT_TOKEN})
        if path == "sys/unseal":
            if _body(request).get("key") == UNSEAL_KEY and not self.stay_sealed:
                self.sealed = False
            return _ok({"sealed": self.sealed})

        if request.headers.get("X-Vault-Token") != ROOT_TOKEN:
            return _error(403, "permission denied")
        if self.sealed:
            return _error(503, "Vault is sealed")

        if path == "sys/mounts":
            return _ok({"data": {f"{k}/": v for k, v in self.mounts.items()}})
        if path.startswith("sys/mounts/"):
            self.mounts[path.removeprefix("sys/mounts/")] = _body(request)
            return _ok()
        if path == "sys/auth":
            return _ok({"data": {f"{k}/": v for k, v in self.auth.items()}})
        if path == "sys/auth/kubernetes":
            self.auth["kubernetes"] = {"type": "kubernetes"}
            return _ok()
        if path == "auth/kubernetes/config":
            if request.method == "GET":
                if self.kubernetes_config is None:
                    return _error(404, "")
                return _ok({"data": self.kubernetes_config})
            self.kubernetes_config = _body(request)
            return _ok()
        if path.startswith("sys/policies/acl/"):
            name = path.removeprefix("sys/policies/acl/")
            if request.method == "GET":
                if name not in self.policies:
                    return _error(404, "")
                return _ok({"data": {"name": name, "policy": self.policies[name]}})
            self.policies[name] = str(_body(request)["policy"])
            return _ok()
        if path.startswith("auth/kubernetes/role/"):
            name = path.removeprefix("auth/kubernetes/role/")
            if request.method == "GET":
                if name not in self.roles:
                    return _error(404, "")
                return _ok({"data": self.roles[name]})
            self.roles[name] = _body(request)
            return _ok()
        mount, _, rest = path.partition("/data/")
        if rest and mount in self.mounts:
            return self._kv_write(f"{mount}/{rest}", _body(request))
        return _error(404, f"no handler for {request.method} {path}")

    def _kv_write(self, key: str, body: dict[str, object]) -> httpx.Response:
        options = cast("dict[str, object]", body.get("options", {}))
        if options.get("cas") == 0 and key in self.kv:
            return _error(400, "check-and-set parameter did not match the current version")
        self.kv[key] = cast("dict[str, str]", body["data"])
        return _ok({"data": {"version": 1}})


class FakeKubernetes:
    """An API server that holds Secrets in one namespace."""

    def __init__(self, namespace: str = "vault") -> None:
        """Start with no Secrets."""
        self.namespace = namespace
        self.secrets: dict[str, dict[str, str]] = {}
        self.writes: list[str] = []
        self.fail_methods: set[str] = set()  # these methods answer 500, like an unhealthy API server
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        """Return a transport that routes requests to this fake."""
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911 - a router, one return per case.
        """Answer one request like the API server would."""
        self.requests.append(request)
        prefix = f"/api/v1/namespaces/{self.namespace}/secrets"
        path = request.url.path
        if not path.startswith(prefix):
            return httpx.Response(404)
        if request.method != "GET":
            self.writes.append(f"{request.method} {path}")
            if request.method in self.fail_methods:
                return httpx.Response(500, json={"message": "etcd is down"})
        name = path.removeprefix(prefix).strip("/")
        if request.method == "GET":
            if name not in self.secrets:
                return httpx.Response(404, json={"reason": "NotFound"})
            encoded = {k: base64.b64encode(v.encode()).decode() for k, v in self.secrets[name].items()}
            return httpx.Response(200, json={"metadata": {"name": name}, "data": encoded or None})
        if request.method == "POST":
            body = _body(request)
            new = str(cast("dict[str, object]", body["metadata"])["name"])
            if new in self.secrets:
                return httpx.Response(409, json={"reason": "AlreadyExists"})
            self.secrets[new] = {}
            return httpx.Response(201, json=body)
        if request.method == "PATCH":
            if name not in self.secrets:
                return httpx.Response(404, json={"reason": "NotFound"})
            data = cast("dict[str, str]", _body(request)["data"])
            self.secrets[name].update({k: base64.b64decode(v).decode() for k, v in data.items()})
            return httpx.Response(200, json={"metadata": {"name": name}})
        return httpx.Response(405)
