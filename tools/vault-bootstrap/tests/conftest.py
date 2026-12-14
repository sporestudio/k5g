"""Shared fixtures: the fakes, the clients wired to them, and a desired state."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx
import pytest

from tests.fakes import FakeKubernetes, FakeVault
from vault_bootstrap.config import DesiredState, load_desired_state
from vault_bootstrap.kube import SecretStore
from vault_bootstrap.reconcile import Reconciler
from vault_bootstrap.vault import VaultClient

if TYPE_CHECKING:
    from collections.abc import Iterator

DESIRED_YAML = """
kv_mount: kv
kubernetes_auth:
  kubernetes_host: https://kubernetes.default.svc
  roles:
    - name: external-secrets
      service_accounts: [external-secrets]
      namespaces: [external-secrets]
      policies: [external-secrets-read]
policies:
  external-secrets-read: |
    path "kv/data/*" { capabilities = ["read"] }
generated:
  - path: mariadb/root
    keys: [password]
  - path: mariadb/pyhss
    keys: [password]
    length: 24
"""


@pytest.fixture
def fake_vault() -> FakeVault:
    """A fresh, uninitialized Vault."""
    return FakeVault()


@pytest.fixture
def fake_kubernetes() -> FakeKubernetes:
    """An API server with no Secrets."""
    return FakeKubernetes()


@pytest.fixture
def desired() -> DesiredState:
    """The desired state used by most tests."""
    return load_desired_state(DESIRED_YAML)


@pytest.fixture
def vault_client(fake_vault: FakeVault) -> Iterator[VaultClient]:
    """A Vault client wired to the fake Vault."""
    with httpx.Client(base_url="http://vault:8200", transport=fake_vault.transport()) as http:
        yield VaultClient(http)


@pytest.fixture
def store(fake_kubernetes: FakeKubernetes) -> Iterator[SecretStore]:
    """A SecretStore wired to the fake API server."""
    with httpx.Client(base_url="https://kubernetes", transport=fake_kubernetes.transport()) as http:
        yield SecretStore(http, "vault", "vault-bootstrap")


@pytest.fixture
def reconciler(vault_client: VaultClient, store: SecretStore, desired: DesiredState) -> Reconciler:
    """A Reconciler wired to both fakes, with a predictable password generator."""
    return Reconciler(vault_client, store, desired, password=lambda length: "x" * length)
