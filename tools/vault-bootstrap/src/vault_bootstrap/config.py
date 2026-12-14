"""Runtime settings (environment variables) and the desired state (YAML file).

Both are parsed into frozen dataclasses at startup, so a typo fails fast with a
clear message instead of half-way through a reconcile pass.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

import yaml

if TYPE_CHECKING:
    from collections.abc import Mapping

DEFAULT_INTERVAL_SECONDS = 10.0
DEFAULT_HEALTH_PORT = 8080
DEFAULT_TOKEN_TTL_SECONDS = 3600
DEFAULT_PASSWORD_LENGTH = 32
MIN_PASSWORD_LENGTH = 16

# Vault paths and names: letters, digits and - _ / only, no leading slash.
_NAME = re.compile(r"^[A-Za-z0-9_-]+$")
_PATH = re.compile(r"^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*$")


class ConfigError(Exception):
    """The settings or the desired state are invalid."""


@dataclass(frozen=True)
class Settings:
    """Runtime settings, read from environment variables.

    Attributes:
        vault_addr: Base URL of the Vault API, for example ``http://vault.vault.svc:8200``.
        config_path: Path of the desired-state YAML file.
        namespace: Namespace of the Kubernetes Secret that holds the credentials.
        secret_name: Name of that Secret.
        interval: Seconds between two reconcile passes.
        health_port: TCP port of the ``/healthz`` and ``/readyz`` endpoints.
    """

    vault_addr: str
    config_path: Path
    namespace: str
    secret_name: str
    interval: float = DEFAULT_INTERVAL_SECONDS
    health_port: int = DEFAULT_HEALTH_PORT

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        """Build the settings from environment variables.

        Args:
            env: The environment, usually ``os.environ``.

        Returns:
            The validated settings.

        Raises:
            ConfigError: A required variable is missing or a value is invalid.
        """

        def required(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                msg = f"environment variable {name} is required"
                raise ConfigError(msg)
            return value

        try:
            interval = float(env.get("VAULT_BOOTSTRAP_INTERVAL", str(DEFAULT_INTERVAL_SECONDS)))
            health_port = int(env.get("VAULT_BOOTSTRAP_HEALTH_PORT", str(DEFAULT_HEALTH_PORT)))
        except ValueError as error:
            msg = f"invalid number in the environment: {error}"
            raise ConfigError(msg) from error
        if interval <= 0:
            msg = "VAULT_BOOTSTRAP_INTERVAL must be greater than 0"
            raise ConfigError(msg)

        return cls(
            vault_addr=required("VAULT_ADDR").rstrip("/"),
            config_path=Path(required("VAULT_BOOTSTRAP_CONFIG")),
            namespace=required("VAULT_BOOTSTRAP_NAMESPACE"),
            secret_name=required("VAULT_BOOTSTRAP_SECRET"),
            interval=interval,
            health_port=health_port,
        )


@dataclass(frozen=True)
class KubernetesRole:
    """A role of Vault's Kubernetes auth method.

    Attributes:
        name: Role name.
        service_accounts: Service accounts allowed to log in with this role.
        namespaces: Namespaces of those service accounts.
        policies: Vault policies attached to the issued tokens.
        token_ttl: Lifetime of the issued tokens, in seconds.
    """

    name: str
    service_accounts: tuple[str, ...]
    namespaces: tuple[str, ...]
    policies: tuple[str, ...]
    token_ttl: int = DEFAULT_TOKEN_TTL_SECONDS


@dataclass(frozen=True)
class GeneratedSecret:
    """A KV secret whose values are random passwords, created once.

    Attributes:
        path: Path inside the KV mount, for example ``mariadb/root``.
        keys: Keys of the secret; each one gets its own password.
        length: Length of every password, in characters.
    """

    path: str
    keys: tuple[str, ...]
    length: int = DEFAULT_PASSWORD_LENGTH


@dataclass(frozen=True)
class DesiredState:
    """What Vault must contain after a reconcile pass.

    Attributes:
        kv_mount: Path of the KV version 2 secrets engine.
        kubernetes_host: API server URL that Vault uses to review service account tokens.
        policies: ACL policies, by name, in HCL.
        kubernetes_roles: Roles of the Kubernetes auth method.
        generated: Secrets with random passwords, created once and never overwritten.
    """

    kv_mount: str
    kubernetes_host: str
    policies: Mapping[str, str]
    kubernetes_roles: tuple[KubernetesRole, ...]
    generated: tuple[GeneratedSecret, ...]


def load_desired_state(text: str) -> DesiredState:
    """Parse and validate the desired-state YAML document.

    Args:
        text: The YAML document.

    Returns:
        The validated desired state.

    Raises:
        ConfigError: The document is not valid YAML or does not match the schema.
    """
    try:
        document: object = yaml.safe_load(text)
    except yaml.YAMLError as error:
        msg = f"desired state is not valid YAML: {error}"
        raise ConfigError(msg) from error

    root = _mapping(document, "desired state")
    _reject_unknown(root, {"kv_mount", "kubernetes_auth", "policies", "generated"}, "desired state")

    auth = _mapping(root.get("kubernetes_auth", {}), "kubernetes_auth")
    _reject_unknown(auth, {"kubernetes_host", "roles"}, "kubernetes_auth")

    policies = {
        _name(name, "policy name"): _string(body, f"policies.{name}")
        for name, body in _mapping(root.get("policies", {}), "policies").items()
    }
    roles = tuple(
        _role(item, f"kubernetes_auth.roles[{index}]")
        for index, item in enumerate(_list(auth.get("roles", []), "kubernetes_auth.roles"))
    )
    for role in roles:
        missing = sorted(set(role.policies) - set(policies))
        if missing:
            msg = f"role {role.name} uses undeclared policies: {', '.join(missing)}"
            raise ConfigError(msg)

    generated_items = _list(root.get("generated", []), "generated")
    generated = tuple(_generated(item, f"generated[{index}]") for index, item in enumerate(generated_items))
    _reject_duplicates([role.name for role in roles], "kubernetes_auth.roles")
    _reject_duplicates([secret.path for secret in generated], "generated")

    return DesiredState(
        kv_mount=_name(root.get("kv_mount", "kv"), "kv_mount"),
        kubernetes_host=_string(auth.get("kubernetes_host", "https://kubernetes.default.svc"), "kubernetes_host"),
        policies=policies,
        kubernetes_roles=roles,
        generated=generated,
    )


def _role(value: object, where: str) -> KubernetesRole:
    item = _mapping(value, where)
    _reject_unknown(item, {"name", "service_accounts", "namespaces", "policies", "token_ttl"}, where)
    return KubernetesRole(
        name=_name(item.get("name"), f"{where}.name"),
        service_accounts=_names(item.get("service_accounts"), f"{where}.service_accounts"),
        namespaces=_names(item.get("namespaces"), f"{where}.namespaces"),
        policies=_names(item.get("policies"), f"{where}.policies"),
        token_ttl=_positive_int(item.get("token_ttl", DEFAULT_TOKEN_TTL_SECONDS), f"{where}.token_ttl"),
    )


def _generated(value: object, where: str) -> GeneratedSecret:
    item = _mapping(value, where)
    _reject_unknown(item, {"path", "keys", "length"}, where)
    path = _string(item.get("path"), f"{where}.path")
    if not _PATH.match(path):
        msg = f"{where}.path must look like a/b/c, got {path!r}"
        raise ConfigError(msg)
    length = _positive_int(item.get("length", DEFAULT_PASSWORD_LENGTH), f"{where}.length")
    if length < MIN_PASSWORD_LENGTH:
        msg = f"{where}.length must be at least {MIN_PASSWORD_LENGTH}"
        raise ConfigError(msg)
    keys = _names(item.get("keys"), f"{where}.keys")
    _reject_duplicates(list(keys), f"{where}.keys")
    return GeneratedSecret(path=path, keys=keys, length=length)


def _mapping(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        msg = f"{where} must be a mapping"
        raise ConfigError(msg)
    mapping = cast("dict[object, object]", value)
    if not all(isinstance(key, str) for key in mapping):
        msg = f"{where} must have string keys"
        raise ConfigError(msg)
    return cast("dict[str, object]", mapping)


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        msg = f"{where} must be a list"
        raise ConfigError(msg)
    return cast("list[object]", value)


def _string(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        msg = f"{where} must be a non-empty string"
        raise ConfigError(msg)
    return value


def _name(value: object, where: str) -> str:
    name = _string(value, where)
    if not _NAME.match(name):
        msg = f"{where} may only contain letters, digits, - and _, got {name!r}"
        raise ConfigError(msg)
    return name


def _names(value: object, where: str) -> tuple[str, ...]:
    names = tuple(_name(item, f"{where}[{index}]") for index, item in enumerate(_list(value, where)))
    if not names:
        msg = f"{where} must not be empty"
        raise ConfigError(msg)
    return names


def _positive_int(value: object, where: str) -> int:
    # bool is a subclass of int: `true` must not be read as 1.
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        msg = f"{where} must be a positive integer"
        raise ConfigError(msg)
    return value


def _reject_unknown(mapping: Mapping[str, object], known: set[str], where: str) -> None:
    unknown = sorted(set(mapping) - known)
    if unknown:
        msg = f"{where} has unknown keys: {', '.join(unknown)}"
        raise ConfigError(msg)


def _reject_duplicates(values: list[str], where: str) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            msg = f"{where} declares {value!r} twice"
            raise ConfigError(msg)
        seen.add(value)
