"""A small, typed client for the parts of the Vault HTTP API that the tool uses.

Only the endpoints needed for bootstrapping are covered. Responses are parsed
into dataclasses at the edge, so the rest of the code never handles raw JSON.
Error messages carry the status and Vault's error text, never a request body:
those bodies can hold the unseal key or a password.
"""

from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

    import httpx

# KV v2 answers a failed check-and-set write with 400 and this text.
_CAS_MISMATCH = "check-and-set parameter did not match"


class VaultError(Exception):
    """Vault answered with an unexpected status or body."""


@dataclass(frozen=True)
class SealStatus:
    """State reported by ``sys/seal-status``.

    Attributes:
        initialized: Whether ``sys/init`` has run.
        sealed: Whether Vault is sealed.
    """

    initialized: bool
    sealed: bool


@dataclass(frozen=True)
class InitResult:
    """The one and only answer of ``sys/init``.

    Attributes:
        unseal_key: The single unseal key share (hex).
        root_token: The initial root token.
    """

    unseal_key: str
    root_token: str


@dataclass(frozen=True)
class RoleState:
    """The fields of a Kubernetes auth role that the tool manages.

    Attributes:
        service_accounts: Bound service account names, sorted.
        namespaces: Bound namespaces, sorted.
        policies: Token policies, sorted.
        token_ttl: Token lifetime in seconds.
    """

    service_accounts: tuple[str, ...]
    namespaces: tuple[str, ...]
    policies: tuple[str, ...]
    token_ttl: int


class VaultClient:
    """Unauthenticated operations: seal status, init and unseal.

    Args:
        http: An ``httpx.Client`` whose ``base_url`` is the Vault address.
    """

    def __init__(self, http: httpx.Client) -> None:
        """Wrap an HTTP client pointed at Vault."""
        self._http = http

    def seal_status(self) -> SealStatus:
        """Read whether Vault is initialized and sealed.

        Returns:
            The seal status.
        """
        body = _json(self._http.get("/v1/sys/seal-status"), "sys/seal-status")
        return SealStatus(
            initialized=_bool(body, "initialized"),
            sealed=_bool(body, "sealed"),
        )

    def initialize(self) -> InitResult:
        """Initialize Vault with a single key share.

        Returns:
            The unseal key and root token. Vault never returns them again.

        Raises:
            VaultError: The answer has no key or no root token.
        """
        response = self._http.put("/v1/sys/init", json={"secret_shares": 1, "secret_threshold": 1})
        body = _json(response, "sys/init")
        keys = body.get("keys")
        if not isinstance(keys, list) or not keys:
            msg = "sys/init: no unseal key in the answer"
            raise VaultError(msg)
        return InitResult(unseal_key=str(cast("list[object]", keys)[0]), root_token=_str(body, "root_token"))

    def unseal(self, key: str) -> bool:
        """Submit the unseal key.

        Args:
            key: The unseal key share.

        Returns:
            Whether Vault is still sealed afterwards.
        """
        body = _json(self._http.put("/v1/sys/unseal", json={"key": key}), "sys/unseal")
        return _bool(body, "sealed")

    def with_token(self, token: str) -> AuthenticatedVault:
        """Return a client that sends ``token`` with every request.

        Args:
            token: A Vault token.

        Returns:
            The authenticated client.
        """
        return AuthenticatedVault(self._http, token)


class AuthenticatedVault:
    """Operations that need a token: engines, auth methods, policies and KV.

    Args:
        http: An ``httpx.Client`` whose ``base_url`` is the Vault address.
        token: The Vault token sent in ``X-Vault-Token``.
    """

    def __init__(self, http: httpx.Client, token: str) -> None:
        """Wrap an HTTP client and the token to send."""
        self._http = http
        self._headers = {"X-Vault-Token": token}

    def secret_engines(self) -> dict[str, dict[str, object]]:
        """List the mounted secrets engines.

        Returns:
            Mount path (without trailing slash) to its description (``type``, ``options``).
        """
        return self._mounts("/v1/sys/mounts", "sys/mounts")

    def enable_kv2(self, path: str) -> None:
        """Mount a KV version 2 secrets engine.

        Args:
            path: Mount path.
        """
        self._send("POST", f"/v1/sys/mounts/{path}", {"type": "kv", "options": {"version": "2"}})

    def auth_methods(self) -> dict[str, dict[str, object]]:
        """List the enabled auth methods.

        Returns:
            Mount path (without trailing slash) to its description (``type``, ...).
        """
        return self._mounts("/v1/sys/auth", "sys/auth")

    def enable_kubernetes_auth(self) -> None:
        """Enable the Kubernetes auth method at ``kubernetes/``."""
        self._send("POST", "/v1/sys/auth/kubernetes", {"type": "kubernetes"})

    def kubernetes_host(self) -> str | None:
        """Read the API server URL configured for the Kubernetes auth method.

        Returns:
            The URL, or None if the method has no configuration yet.
        """
        response = self._http.get("/v1/auth/kubernetes/config", headers=self._headers)
        if response.status_code == HTTPStatus.NOT_FOUND:
            return None
        data = _data(_json(response, "auth/kubernetes/config"), "auth/kubernetes/config")
        host = data.get("kubernetes_host")
        return host if isinstance(host, str) and host else None

    def configure_kubernetes_auth(self, host: str) -> None:
        """Point the Kubernetes auth method at the API server.

        Running inside the cluster, Vault reviews tokens with its own service
        account token and CA, so only the host is needed.

        Args:
            host: API server URL.
        """
        self._send("POST", "/v1/auth/kubernetes/config", {"kubernetes_host": host})

    def policy(self, name: str) -> str | None:
        """Read an ACL policy.

        Args:
            name: Policy name.

        Returns:
            The policy in HCL, or None if it does not exist.
        """
        response = self._http.get(f"/v1/sys/policies/acl/{name}", headers=self._headers)
        if response.status_code == HTTPStatus.NOT_FOUND:
            return None
        return _str(_data(_json(response, f"policy {name}"), f"policy {name}"), "policy")

    def write_policy(self, name: str, body: str) -> None:
        """Create or replace an ACL policy.

        Args:
            name: Policy name.
            body: The policy in HCL.
        """
        self._send("PUT", f"/v1/sys/policies/acl/{name}", {"policy": body})

    def kubernetes_role(self, name: str) -> RoleState | None:
        """Read a role of the Kubernetes auth method.

        Args:
            name: Role name.

        Returns:
            The managed fields of the role, or None if it does not exist.
        """
        response = self._http.get(f"/v1/auth/kubernetes/role/{name}", headers=self._headers)
        if response.status_code == HTTPStatus.NOT_FOUND:
            return None
        data = _data(_json(response, f"role {name}"), f"role {name}")
        ttl = data.get("token_ttl", 0)
        return RoleState(
            service_accounts=_sorted_strings(data, "bound_service_account_names"),
            namespaces=_sorted_strings(data, "bound_service_account_namespaces"),
            policies=_sorted_strings(data, "token_policies"),
            token_ttl=ttl if isinstance(ttl, int) else 0,
        )

    def write_kubernetes_role(self, name: str, role: RoleState) -> None:
        """Create or replace a role of the Kubernetes auth method.

        Args:
            name: Role name.
            role: The fields to set.
        """
        self._send(
            "POST",
            f"/v1/auth/kubernetes/role/{name}",
            {
                "bound_service_account_names": list(role.service_accounts),
                "bound_service_account_namespaces": list(role.namespaces),
                "token_policies": list(role.policies),
                "token_ttl": role.token_ttl,
            },
        )

    def create_kv_secret(self, mount: str, path: str, data: Mapping[str, str]) -> bool:
        """Write a KV v2 secret only if it does not exist yet.

        Uses check-and-set with ``cas=0``: Vault accepts the write only when
        the secret has no version, so an existing secret is never overwritten,
        even if two writers race.

        Args:
            mount: KV v2 mount path.
            path: Secret path inside the mount.
            data: The key/value pairs.

        Returns:
            True if the secret was created, False if it already existed.

        Raises:
            VaultError: Vault rejected the write for another reason.
        """
        response = self._http.post(
            f"/v1/{mount}/data/{path}",
            headers=self._headers,
            json={"options": {"cas": 0}, "data": dict(data)},
        )
        if response.status_code == HTTPStatus.BAD_REQUEST and _CAS_MISMATCH in response.text:
            return False
        _check(response, f"{mount}/data/{path}")
        return True

    def _mounts(self, url: str, what: str) -> dict[str, dict[str, object]]:
        body = _json(self._http.get(url, headers=self._headers), what)
        # Newer Vault versions nest the mounts under "data"; older ones also
        # repeat them at the top level.
        raw = body.get("data", body)
        if not isinstance(raw, dict):
            msg = f"{what}: unexpected answer"
            raise VaultError(msg)
        mounts: dict[str, dict[str, object]] = {}
        for key, value in cast("dict[object, object]", raw).items():
            if isinstance(key, str) and key.endswith("/") and isinstance(value, dict):
                mounts[key.rstrip("/")] = cast("dict[str, object]", value)
        return mounts

    def _send(self, method: str, url: str, payload: Mapping[str, object]) -> None:
        response = self._http.request(method, url, headers=self._headers, json=dict(payload))
        _check(response, url.removeprefix("/v1/"))


def _check(response: httpx.Response, what: str) -> None:
    if response.is_success:
        return
    errors: object = None
    try:
        body: object = response.json()
        if isinstance(body, dict):
            errors = cast("dict[str, object]", body).get("errors")
    except ValueError:
        errors = None
    if isinstance(errors, list):
        detail = "; ".join(str(error) for error in cast("list[object]", errors))
    else:
        detail = response.reason_phrase
    msg = f"{what}: HTTP {response.status_code}: {detail}"
    raise VaultError(msg)


def _json(response: httpx.Response, what: str) -> dict[str, object]:
    _check(response, what)
    try:
        body: object = response.json()
    except ValueError as error:
        msg = f"{what}: the answer is not JSON"
        raise VaultError(msg) from error
    if not isinstance(body, dict):
        msg = f"{what}: the answer is not a JSON object"
        raise VaultError(msg)
    return cast("dict[str, object]", body)


def _data(body: dict[str, object], what: str) -> dict[str, object]:
    data = body.get("data")
    if not isinstance(data, dict):
        msg = f"{what}: no data in the answer"
        raise VaultError(msg)
    return cast("dict[str, object]", data)


def _bool(body: Mapping[str, object], key: str) -> bool:
    value = body.get(key)
    if not isinstance(value, bool):
        msg = f"field {key!r} is missing or not a boolean"
        raise VaultError(msg)
    return value


def _str(body: Mapping[str, object], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value:
        msg = f"field {key!r} is missing or empty"
        raise VaultError(msg)
    return value


def _sorted_strings(body: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = body.get(key)
    if not isinstance(value, list):
        return ()
    return tuple(sorted(str(item) for item in cast("list[object]", value)))
