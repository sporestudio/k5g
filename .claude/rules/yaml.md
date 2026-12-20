---
paths:
  - "**/*.yml"
  - "**/*.yaml"
---

# YAML rules

Every YAML file must pass `yamllint -c .yamllint.yml` with no errors. Ansible files must also pass `ansible-lint`
(`moderate` profile); their conventions (FQCN, prefixes, key order, idempotence) are in `AGENTS.md`. Run
`make lint` before committing; never bypass the hooks.

## Formatting

- Start every file with `---`. End it with exactly one newline; no trailing spaces; LF line endings.
- 2-space indentation. Sequences are indented under their parent key (`indent-sequences: true`):

  ```yaml
  roles:
    - common
  ```

- Lines up to 160 characters. Break long Jinja or shell lines with a folded scalar (`>-`) instead of going over.
- Comments: one space after `#`, at least one space before an inline comment. Comment the *why*, not the obvious.
- Booleans are only `true` / `false`. Never `yes`, `no`, `on`, `off`, `True`.

## Typing pitfalls

YAML guesses types. Quote any value whose type matters:

- Versions: `kubernetes_version: "1.37"`. Unquoted, `1.30` becomes the float `1.3`.
- File modes: `mode: '0644'`. Unquoted, it is read as an octal or decimal integer.
- Strings that look like booleans, numbers, times or nulls: `"yes"`, `"no"`, `"on"`, `"22:22"`, `"~"`, `"null"`,
  country code `"NO"`, phone or ID numbers with leading zeros.
- Values starting with `{`, `[`, `*`, `&`, `!`, `%`, `@`, `` ` `` or containing a colon followed by a space, or a space followed by `#`, and every value that
  is a single Jinja expression (`"{{ var }}"`).
- Block scalars: `|` keeps newlines (file contents, scripts), `>-` folds lines and drops the final newline (long
  commands or Jinja expressions on one logical line).

## Structure

- Multi-document files separate documents with `---` (kubeadm config, Kubernetes manifests).
- Avoid anchors and aliases (`&`, `*`, `<<:`): they hurt readability and Ansible/Kubernetes don't need them.
- Keep keys in a stable, meaningful order. Don't reorder existing files only for style.

## Kubernetes manifests (`charts/`, `../k5g-gitops/`, `operator/config/`)

- Top-level order: `apiVersion`, `kind`, `metadata`, then `spec`/`data`.
- Set `metadata.namespace` explicitly for namespaced objects, and the recommended labels
  (`app.kubernetes.io/name`, `instance`, `component`, `part-of: k5g`, `managed-by`).
- Pin images to a version tag, never `latest`; prefer a digest for third-party images.
- Containers declare resource requests and limits, probes, and a `securityContext` (`runAsNonRoot`,
  `allowPrivilegeEscalation: false`, dropped capabilities). Telco exceptions (`hostNetwork`, `NET_ADMIN`, SCTP,
  fixed UDP ports for SIP/RTP) need a comment explaining why.
- Validate before committing: `kubectl apply --dry-run=server -f <file>` against the lab cluster.
- Nothing in the cluster is applied by hand: it goes through Flux from `k5g-gitops` (manual `kubectl apply` only to debug).
- Never hand-edit generated manifests (`operator/config/crd/bases/`, `config/rbac/role.yaml`): regenerate them.

## Helm charts (`charts/`)

- Files under `charts/*/templates/` are Go templates, not YAML: yamllint, `check-yaml` and ansible-lint skip them.
  Validate with `make charts` (`helm lint` and `kubeconform`). Add a values file in the chart's `ci/` for each option
  that the defaults leave off.
- `values.yaml` is real YAML and is linted normally. Document every value with a comment above it.
- Every change to a chart bumps `version` in `Chart.yaml` (SemVer); `appVersion` is the deployed software's version.
- Quote templated strings that could be retyped (`{{ .Values.port | quote }}` for env vars, annotations, labels).

## GitOps (`k5g-gitops`)

- Flux objects pin exact versions: `HelmRelease` chart versions, `GitRepository` tags or commits. No branches, except
  `flux-system` itself (`main` of `k5g-gitops`) and stage 1 charts from `k5g` `dev` with
  `reconcileStrategy: ChartVersion`.
- `k5g-gitops` has its own `AGENTS.md` and `.claude/rules/manifests.md`: they win for files in that repository.
- Order dependencies with `dependsOn` (Flux `Kustomization` and `HelmRelease`), not with retries.
- Lab-specific values go under `clusters/lab/` or `*/lab/` overlays; `base/` stays cluster-agnostic.
- The repo is public: no `Secret` objects, only `ExternalSecret`s that reference OpenBao paths.

## Secrets

- Never commit credentials: no `Secret` manifests with real data, no kubeconfigs, tokens or keys in vars files.
- Placeholders must be obviously fake (`changeme`) and documented as such.
