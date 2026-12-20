INFRA_DIR := infra
PLAYBOOK  := poetry run ansible-playbook -i inventory.yml site.yml
# Each tool under tools/ has its own pyproject.toml and .venv. `env -u
# VIRTUAL_ENV` stops Poetry from installing into an activated interpreter
# instead (see .claude/rules/python.md).
TOOLS     := $(patsubst %/pyproject.toml,%,$(wildcard tools/*/pyproject.toml))
TOOL_POETRY = env -u VIRTUAL_ENV poetry -C $(tool)

.PHONY: help setup lint test charts syntax up provision verify ssh destroy

help: ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-10s %s\n", $$1, $$2}'

setup: ## Install Python dev deps, Ansible collections and Git hooks
	poetry install
	poetry run ansible-galaxy collection install -r $(INFRA_DIR)/requirements.yml
	poetry run pre-commit install
	$(foreach tool,$(TOOLS),$(TOOL_POETRY) install --no-interaction &&) true

lint: ## Run all pre-commit hooks on every file
	pre-commit run --all-files

test: ## Type-check and test every tool under tools/ (Pyright strict, pytest with coverage)
	$(foreach tool,$(TOOLS),$(TOOL_POETRY) run pyright && $(TOOL_POETRY) run pytest &&) true

charts: ## Lint and validate every Helm chart under charts/ (needs helm and kubeconform)
	charts/validate.sh

syntax: ## Check playbook syntax
	cd $(INFRA_DIR) && $(PLAYBOOK) --syntax-check

# `poetry run` puts the venv's ansible-playbook first in PATH, so Vagrant's
# Ansible provisioner uses the project's pinned ansible-core.
up: ## Create the VM and provision it (Vagrant runs the playbook)
	cd $(INFRA_DIR) && poetry run vagrant up

provision: ## Re-run the full playbook against the running VM
	cd $(INFRA_DIR) && $(PLAYBOOK)

verify: ## Run only the verification tasks of every role
	cd $(INFRA_DIR) && $(PLAYBOOK) --tags verify

ssh: ## Open a shell in the VM
	cd $(INFRA_DIR) && vagrant ssh

destroy: ## Destroy the VM
	cd $(INFRA_DIR) && vagrant destroy -f
