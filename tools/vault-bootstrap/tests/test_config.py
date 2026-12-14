"""Settings from the environment and the desired-state schema."""

from __future__ import annotations

from pathlib import Path

import pytest

from vault_bootstrap.config import ConfigError, Settings, load_desired_state

ENV = {
    "VAULT_ADDR": "http://vault.vault.svc:8200/",
    "VAULT_BOOTSTRAP_CONFIG": "/etc/vault-bootstrap/desired.yaml",
    "VAULT_BOOTSTRAP_NAMESPACE": "vault",
    "VAULT_BOOTSTRAP_SECRET": "vault-bootstrap",
}


def test_settings_from_env() -> None:
    """Required variables are read, defaults fill the rest, the trailing slash goes."""
    settings = Settings.from_env(ENV)

    assert settings == Settings(
        vault_addr="http://vault.vault.svc:8200",
        config_path=Path("/etc/vault-bootstrap/desired.yaml"),
        namespace="vault",
        secret_name="vault-bootstrap",  # noqa: S106 - the name of a Secret, not a password.
    )


def test_settings_optional_values() -> None:
    """Interval and health port can be overridden."""
    settings = Settings.from_env(ENV | {"VAULT_BOOTSTRAP_INTERVAL": "2.5", "VAULT_BOOTSTRAP_HEALTH_PORT": "9000"})

    assert (settings.interval, settings.health_port) == (2.5, 9000)


@pytest.mark.parametrize("missing", sorted(ENV))
def test_settings_require_each_variable(missing: str) -> None:
    """Every required variable is reported by name when it is missing."""
    env = {key: value for key, value in ENV.items() if key != missing}

    with pytest.raises(ConfigError, match=missing):
        Settings.from_env(env)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"VAULT_BOOTSTRAP_INTERVAL": "soon"}, "invalid number"),
        ({"VAULT_BOOTSTRAP_HEALTH_PORT": "http"}, "invalid number"),
        ({"VAULT_BOOTSTRAP_INTERVAL": "0"}, "greater than 0"),
    ],
)
def test_settings_reject_bad_numbers(extra: dict[str, str], message: str) -> None:
    """Numbers that do not parse, or a zero interval, fail at startup."""
    with pytest.raises(ConfigError, match=message):
        Settings.from_env(ENV | extra)


def test_desired_state_defaults() -> None:
    """An empty document means: KV at kv/, the in-cluster API server, nothing else."""
    desired = load_desired_state("{}")

    assert desired.kv_mount == "kv"
    assert desired.kubernetes_host == "https://kubernetes.default.svc"
    assert desired.policies == {}
    assert desired.kubernetes_roles == ()
    assert desired.generated == ()


def test_desired_state_full_document() -> None:
    """Every field is parsed into the dataclasses."""
    desired = load_desired_state(
        """
kv_mount: secrets
kubernetes_auth:
  kubernetes_host: https://10.96.0.1
  roles:
    - name: reader
      service_accounts: [a, b]
      namespaces: [ns]
      policies: [read]
      token_ttl: 600
policies:
  read: 'path "secrets/data/*" { capabilities = ["read"] }'
generated:
  - path: db/admin
    keys: [user, password]
    length: 40
""",
    )

    role = desired.kubernetes_roles[0]
    assert (role.name, role.service_accounts, role.namespaces, role.token_ttl) == ("reader", ("a", "b"), ("ns",), 600)
    assert desired.generated[0].keys == ("user", "password")
    assert desired.generated[0].length == 40


POLICY_P = "policies: {p: x}\n"


def role(extra: str = "") -> str:
    """A valid role in flow style, with an optional field added or overridden."""
    fields = {"name": "r", "service_accounts": "[a]", "namespaces": "[n]", "policies": "[p]"}
    if extra:
        key, _, value = extra.partition(": ")
        fields[key] = value
    return "{" + ", ".join(f"{key}: {value}" for key, value in fields.items()) + "}"


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ("kv_mount: [", "not valid YAML"),
        ("- a list", "must be a mapping"),
        ("{1: a}", "string keys"),
        ("colour: blue", "unknown keys: colour"),
        ("kv_mount: a/b", "may only contain"),
        ("kv_mount: ''", "non-empty string"),
        ("policies: {p: 1}", "policies.p must be a non-empty string"),
        ("kubernetes_auth: {roles: {}}", "must be a list"),
        (
            "kubernetes_auth: {roles: [{name: r, service_accounts: [a], namespaces: [n], policies: [missing]}]}",
            "undeclared policies: missing",
        ),
        (POLICY_P + "kubernetes_auth: {roles: [" + role("service_accounts: []") + "]}", "must not be empty"),
        (POLICY_P + "kubernetes_auth: {roles: [" + role("token_ttl: true") + "]}", "positive integer"),
        (POLICY_P + "kubernetes_auth: {roles: [" + role() + ", " + role() + "]}", "declares 'r' twice"),
        ("generated: [{path: /abs, keys: [k]}]", "must look like a/b/c"),
        ("generated: [{path: a, keys: [k], length: 8}]", "at least 16"),
        ("generated: [{path: a, keys: [k, k]}]", "declares 'k' twice"),
        ("generated: [{path: a, keys: [k]}, {path: a, keys: [k]}]", "declares 'a' twice"),
        ("generated: [{path: a, keys: [k], size: 3}]", "unknown keys: size"),
    ],
)
def test_desired_state_errors(document: str, message: str) -> None:
    """Schema errors name the field at fault."""
    with pytest.raises(ConfigError, match=message):
        load_desired_state(document)
