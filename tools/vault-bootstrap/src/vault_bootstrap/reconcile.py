"""One reconcile pass: initialize, unseal, then converge the configuration.

Every step reads first and writes only when the real state differs from the
desired one, so a pass against a Vault that is already in shape changes
nothing. That is the idempotence contract, and the tests check it.
"""

from __future__ import annotations

import logging
import secrets
import string
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from vault_bootstrap.kube import ROOT_TOKEN, UNSEAL_KEY
from vault_bootstrap.vault import InitResult, RoleState

if TYPE_CHECKING:
    from collections.abc import Callable

    from vault_bootstrap.config import DesiredState
    from vault_bootstrap.kube import SecretStore
    from vault_bootstrap.vault import AuthenticatedVault, VaultClient

logger = logging.getLogger(__name__)

# Letters and digits only: some clients build connection URLs by plain string
# concatenation (PyHSS does), where characters like @ : / # would break them.
PASSWORD_ALPHABET = string.ascii_letters + string.digits


def generate_password(length: int) -> str:
    """Return a random password from a cryptographically secure source.

    Args:
        length: Number of characters.

    Returns:
        The password.
    """
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(length))


def _no_changes() -> list[str]:
    return []


class BootstrapError(Exception):
    """Vault is in a state the tool must not try to repair on its own."""


@dataclass
class PassResult:
    """What a reconcile pass changed.

    Attributes:
        changes: One human-readable line per change, empty when nothing changed.
    """

    changes: list[str] = field(default_factory=_no_changes)


class Reconciler:
    """Make Vault match the desired state.

    Args:
        vault: Client for the unauthenticated Vault API.
        store: The Secret that holds the unseal key and root token.
        desired: The desired state.
        password: Password generator, replaceable in tests.
    """

    def __init__(
        self,
        vault: VaultClient,
        store: SecretStore,
        desired: DesiredState,
        password: Callable[[int], str] = generate_password,
    ) -> None:
        """Keep the clients, the desired state and the password generator."""
        self._vault = vault
        self._store = store
        self._desired = desired
        self._password = password
        # Credentials from sys/init that could not be saved yet. Kept in
        # memory across passes: Vault never returns them again.
        self._unsaved: InitResult | None = None

    def reconcile(self) -> PassResult:
        """Run one pass.

        Returns:
            The changes made.

        Raises:
            BootstrapError: The state needs a person (for example, lost keys).
        """
        result = PassResult()
        credentials = self._credentials(result)
        status = self._vault.seal_status()
        if status.sealed:
            if self._vault.unseal(credentials.unseal_key):
                msg = "Vault is still sealed after the unseal key was accepted: wrong key?"
                raise BootstrapError(msg)
            result.changes.append("unsealed Vault")
        vault = self._vault.with_token(credentials.root_token)
        self._ensure_kv(vault, result)
        self._ensure_kubernetes_auth(vault, result)
        self._ensure_policies(vault, result)
        self._ensure_roles(vault, result)
        self._ensure_generated(vault, result)
        return result

    def _credentials(self, result: PassResult) -> InitResult:
        """Return the unseal key and root token, initializing Vault if needed."""
        if self._unsaved is not None:
            self._save(self._unsaved)
            result.changes.append("saved the credentials from an earlier init")
            credentials, self._unsaved = self._unsaved, None
            return credentials

        stored = self._store.read()
        if not self._vault.seal_status().initialized:
            if stored and (UNSEAL_KEY in stored or ROOT_TOKEN in stored):
                logger.warning("Vault is not initialized: the stored credentials belong to an earlier Vault")
            # Prove the Secret is writable before Vault hands over keys it
            # will never show again.
            self._store.ensure_exists()
            credentials = self._vault.initialize()
            result.changes.append("initialized Vault")
            self._unsaved = credentials
            self._save(credentials)
            self._unsaved = None
            return credentials

        if not stored or UNSEAL_KEY not in stored or ROOT_TOKEN not in stored:
            msg = (
                "Vault is initialized but the Secret has no credentials. The keys are lost: "
                "delete Vault's volume to start again (lab only)."
            )
            raise BootstrapError(msg)
        return InitResult(unseal_key=stored[UNSEAL_KEY], root_token=stored[ROOT_TOKEN])

    def _save(self, credentials: InitResult) -> None:
        self._store.write({UNSEAL_KEY: credentials.unseal_key, ROOT_TOKEN: credentials.root_token})

    def _ensure_kv(self, vault: AuthenticatedVault, result: PassResult) -> None:
        mount = self._desired.kv_mount
        engine = vault.secret_engines().get(mount)
        if engine is None:
            vault.enable_kv2(mount)
            result.changes.append(f"enabled KV v2 at {mount}/")
            return
        options = engine.get("options")
        version = cast("dict[str, object]", options).get("version") if isinstance(options, dict) else None
        if engine.get("type") != "kv" or version != "2":
            # Remounting would destroy data: leave it to a person.
            msg = f"{mount}/ is mounted but is not a KV version 2 engine"
            raise BootstrapError(msg)

    def _ensure_kubernetes_auth(self, vault: AuthenticatedVault, result: PassResult) -> None:
        method = vault.auth_methods().get("kubernetes")
        if method is None:
            vault.enable_kubernetes_auth()
            result.changes.append("enabled the Kubernetes auth method")
        elif method.get("type") != "kubernetes":
            msg = "kubernetes/ is an auth method of another type"
            raise BootstrapError(msg)
        if vault.kubernetes_host() != self._desired.kubernetes_host:
            vault.configure_kubernetes_auth(self._desired.kubernetes_host)
            result.changes.append(f"configured Kubernetes auth for {self._desired.kubernetes_host}")

    def _ensure_policies(self, vault: AuthenticatedVault, result: PassResult) -> None:
        for name, body in sorted(self._desired.policies.items()):
            # Vault stores the policy text as sent; compare it trimmed, so a
            # trailing newline in YAML does not cause a rewrite on every pass.
            current = vault.policy(name)
            if current is None or current.strip() != body.strip():
                vault.write_policy(name, body.strip())
                result.changes.append(f"wrote policy {name}")

    def _ensure_roles(self, vault: AuthenticatedVault, result: PassResult) -> None:
        for role in self._desired.kubernetes_roles:
            wanted = RoleState(
                service_accounts=tuple(sorted(role.service_accounts)),
                namespaces=tuple(sorted(role.namespaces)),
                policies=tuple(sorted(role.policies)),
                token_ttl=role.token_ttl,
            )
            if vault.kubernetes_role(role.name) != wanted:
                vault.write_kubernetes_role(role.name, wanted)
                result.changes.append(f"wrote Kubernetes auth role {role.name}")

    def _ensure_generated(self, vault: AuthenticatedVault, result: PassResult) -> None:
        mount = self._desired.kv_mount
        for secret in self._desired.generated:
            data = {key: self._password(secret.length) for key in secret.keys}
            try:
                created = vault.create_kv_secret(mount, secret.path, data)
            finally:
                # The generated values are never kept or logged.
                data.clear()
            if created:
                result.changes.append(f"generated {mount}/{secret.path}")
