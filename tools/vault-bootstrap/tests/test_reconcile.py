"""Reconcile passes against the fake Vault and API server."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from tests.fakes import ROOT_TOKEN, UNSEAL_KEY
from vault_bootstrap.config import load_desired_state
from vault_bootstrap.kube import ROOT_TOKEN as ROOT_TOKEN_KEY
from vault_bootstrap.kube import UNSEAL_KEY as UNSEAL_KEY_KEY
from vault_bootstrap.reconcile import PASSWORD_ALPHABET, BootstrapError, Reconciler, generate_password

if TYPE_CHECKING:
    from tests.fakes import FakeKubernetes, FakeVault
    from vault_bootstrap.config import DesiredState
    from vault_bootstrap.kube import SecretStore
    from vault_bootstrap.vault import VaultClient

CREDENTIALS = "vault-bootstrap"  # name of the Secret with the keys


def test_first_pass_initializes_unseals_and_configures(
    reconciler: Reconciler,
    fake_vault: FakeVault,
    fake_kubernetes: FakeKubernetes,
) -> None:
    """A fresh Vault ends initialized, unsealed and configured, with the keys saved."""
    result = reconciler.reconcile()

    assert result.changes == [
        "initialized Vault",
        "unsealed Vault",
        "enabled KV v2 at kv/",
        "enabled the Kubernetes auth method",
        "configured Kubernetes auth for https://kubernetes.default.svc",
        "wrote policy external-secrets-read",
        "wrote Kubernetes auth role external-secrets",
        "generated kv/mariadb/root",
        "generated kv/mariadb/pyhss",
    ]
    assert fake_kubernetes.secrets[CREDENTIALS] == {UNSEAL_KEY_KEY: UNSEAL_KEY, ROOT_TOKEN_KEY: ROOT_TOKEN}
    assert not fake_vault.sealed
    assert fake_vault.mounts["kv"] == {"type": "kv", "options": {"version": "2"}}
    assert fake_vault.roles["external-secrets"]["token_policies"] == ["external-secrets-read"]
    assert fake_vault.kv["kv/mariadb/root"] == {"password": "x" * 32}
    assert fake_vault.kv["kv/mariadb/pyhss"] == {"password": "x" * 24}


def test_second_pass_changes_nothing(
    reconciler: Reconciler,
    fake_vault: FakeVault,
    fake_kubernetes: FakeKubernetes,
) -> None:
    """Idempotence: once Vault is in shape, a pass only reads (generated secrets excepted)."""
    reconciler.reconcile()
    fake_vault.writes.clear()
    fake_kubernetes.writes.clear()

    result = reconciler.reconcile()

    assert result.changes == []
    assert fake_kubernetes.writes == []
    # The only writes are the check-and-set attempts, which Vault refuses.
    assert fake_vault.writes == ["POST kv/data/mariadb/root", "POST kv/data/mariadb/pyhss"]


def test_after_a_reboot_only_unseals(reconciler: Reconciler, fake_vault: FakeVault) -> None:
    """A sealed, initialized Vault is unsealed with the stored key and nothing else changes."""
    reconciler.reconcile()
    fake_vault.reboot()

    assert reconciler.reconcile().changes == ["unsealed Vault"]
    assert not fake_vault.sealed


def test_a_new_reconciler_reads_the_stored_credentials(
    reconciler: Reconciler,
    vault_client: VaultClient,
    store: SecretStore,
    desired: DesiredState,
    fake_vault: FakeVault,
) -> None:
    """After a pod restart (new process), the keys come from the Secret."""
    reconciler.reconcile()
    fake_vault.reboot()

    fresh = Reconciler(vault_client, store, desired)

    assert fresh.reconcile().changes == ["unsealed Vault"]


def test_existing_secrets_are_never_overwritten(reconciler: Reconciler, fake_vault: FakeVault) -> None:
    """A password that already exists keeps its value."""
    fake_vault.kv["kv/mariadb/root"] = {"password": "chosen-by-a-person"}

    result = reconciler.reconcile()

    assert "generated kv/mariadb/root" not in result.changes
    assert fake_vault.kv["kv/mariadb/root"] == {"password": "chosen-by-a-person"}


def test_drift_is_corrected(reconciler: Reconciler, fake_vault: FakeVault) -> None:
    """Policies, roles and the auth configuration converge back to the desired state."""
    reconciler.reconcile()
    fake_vault.policies["external-secrets-read"] = 'path "*" { capabilities = ["sudo"] }'
    fake_vault.roles["external-secrets"]["token_ttl"] = 99
    fake_vault.kubernetes_config = {"kubernetes_host": "https://elsewhere"}

    result = reconciler.reconcile()

    assert result.changes == [
        "configured Kubernetes auth for https://kubernetes.default.svc",
        "wrote policy external-secrets-read",
        "wrote Kubernetes auth role external-secrets",
    ]


def test_a_trailing_newline_in_a_policy_is_not_drift(reconciler: Reconciler, fake_vault: FakeVault) -> None:
    """Vault may store the text without the YAML block's final newline."""
    reconciler.reconcile()
    fake_vault.policies["external-secrets-read"] += "\n\n"

    assert reconciler.reconcile().changes == []


def test_lost_credentials_need_a_person(
    reconciler: Reconciler,
    fake_vault: FakeVault,
    fake_kubernetes: FakeKubernetes,
) -> None:
    """An initialized Vault without stored keys cannot be unsealed: stop and say why."""
    reconciler.reconcile()
    fake_vault.reboot()
    del fake_kubernetes.secrets[CREDENTIALS]

    with pytest.raises(BootstrapError, match="keys are lost"):
        reconciler.reconcile()


def test_credentials_are_kept_in_memory_until_saved(
    reconciler: Reconciler,
    fake_vault: FakeVault,
    fake_kubernetes: FakeKubernetes,
) -> None:
    """If the Secret cannot be written after init, the keys survive until the next pass saves them."""
    fake_kubernetes.fail_methods = {"PATCH"}

    with pytest.raises(Exception, match="HTTP 500"):
        reconciler.reconcile()
    assert fake_vault.initialized
    assert fake_kubernetes.secrets[CREDENTIALS] == {}

    fake_kubernetes.fail_methods = set()
    result = reconciler.reconcile()

    assert result.changes[:2] == ["saved the credentials from an earlier init", "unsealed Vault"]
    assert fake_kubernetes.secrets[CREDENTIALS][UNSEAL_KEY_KEY] == UNSEAL_KEY


def test_no_init_when_the_secret_cannot_be_created(
    reconciler: Reconciler,
    fake_vault: FakeVault,
    fake_kubernetes: FakeKubernetes,
) -> None:
    """Vault is not initialized unless the Secret is writable first."""
    fake_kubernetes.fail_methods = {"POST"}

    with pytest.raises(Exception, match="HTTP 500"):
        reconciler.reconcile()

    assert not fake_vault.initialized


def test_stale_credentials_are_replaced(
    reconciler: Reconciler,
    fake_kubernetes: FakeKubernetes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Keys of an earlier Vault (its volume was wiped) are replaced, with a warning."""
    fake_kubernetes.secrets[CREDENTIALS] = {UNSEAL_KEY_KEY: "old", ROOT_TOKEN_KEY: "old"}

    with caplog.at_level(logging.WARNING):
        result = reconciler.reconcile()

    assert "initialized Vault" in result.changes
    assert "belong to an earlier Vault" in caplog.text
    assert fake_kubernetes.secrets[CREDENTIALS][UNSEAL_KEY_KEY] == UNSEAL_KEY


def test_a_wrong_key_is_reported(reconciler: Reconciler, fake_vault: FakeVault) -> None:
    """Vault still sealed after an unseal call means the stored key is wrong."""
    fake_vault.stay_sealed = True

    with pytest.raises(BootstrapError, match="still sealed"):
        reconciler.reconcile()


@pytest.mark.parametrize(
    "engine",
    [{"type": "kv", "options": {"version": "1"}}, {"type": "transit"}, {"type": "kv", "options": None}],
)
def test_a_foreign_engine_at_the_kv_path_is_left_alone(
    reconciler: Reconciler,
    fake_vault: FakeVault,
    engine: dict[str, object],
) -> None:
    """Remounting would destroy data, so the tool refuses."""
    fake_vault.mounts["kv"] = engine

    with pytest.raises(BootstrapError, match="not a KV version 2 engine"):
        reconciler.reconcile()


def test_a_foreign_auth_method_is_left_alone(reconciler: Reconciler, fake_vault: FakeVault) -> None:
    """Something else mounted at kubernetes/ is not replaced."""
    fake_vault.auth["kubernetes"] = {"type": "userpass"}

    with pytest.raises(BootstrapError, match="another type"):
        reconciler.reconcile()


def test_an_empty_desired_state_only_bootstraps(
    vault_client: VaultClient,
    store: SecretStore,
    fake_vault: FakeVault,
) -> None:
    """With nothing declared, the tool still initializes, unseals and mounts KV."""
    reconciler = Reconciler(vault_client, store, load_desired_state("{}"))

    result = reconciler.reconcile()

    assert "enabled KV v2 at kv/" in result.changes
    assert fake_vault.roles == {}


def test_generated_passwords_use_the_safe_alphabet() -> None:
    """Passwords have the requested length and only letters and digits."""
    password = generate_password(64)

    assert len(password) == 64
    assert set(password) <= set(PASSWORD_ALPHABET)
    assert generate_password(64) != password
