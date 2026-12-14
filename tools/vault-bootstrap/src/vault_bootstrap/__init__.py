"""vault-bootstrap: a lab-only reconcile loop for Vault.

On every pass it initializes Vault if needed, unseals it, and makes its
configuration match a declared desired state. The unseal key lives in a
Kubernetes Secret next to Vault, which is acceptable only in a disposable lab.
"""
