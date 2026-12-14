---
paths:
  - "operator/**/*.go"
  - "operator/go.mod"
  - "operator/PROJECT"
---

# Go rules (Phase 3 operator)

The operator lives in `operator/` and is scaffolded with Kubebuilder (`go/v4` layout). The author is learning Go
and comes from Python: when you introduce an idiom (interfaces, error wrapping, goroutines, contexts, pointers in
API types), explain it in one or two sentences. Prefer plain, explicit code over clever code.

Code must pass `make fmt vet lint test` from `operator/` (gofmt, `go vet`, golangci-lint with the scaffolded
`.golangci.yml`, envtest suite) with no new findings.

## Generated code and scaffolding

- Never hand-edit generated files: `zz_generated.deepcopy.go`, `config/crd/bases/`, `config/rbac/role.yaml`,
  `config/webhook/manifests.yaml`. Change the Go types or markers, then run `make generate manifests`.
- Add APIs, controllers and webhooks with the `kubebuilder create ...` commands, not by hand. `PROJECT` is owned by
  the Kubebuilder CLI.
- Commit generated files together with the change that produced them.

## Style

- Formatting is `gofmt`/`goimports`. Imports in three groups: standard library, third-party, this module.
- Names: `MixedCaps`, short receivers (`r *IMSCoreReconciler`), acronyms in one case (`SIPPort`, `HSSURL`,
  `apiURL`). No `Get` prefix on getters. Package names short, lowercase, no underscores.
- Every exported identifier has a doc comment starting with its name.
- Errors: return them, never `panic` in operator code. Wrap with context: `fmt.Errorf("create P-CSCF service: %w",
  err)`. Check with `errors.Is`/`errors.As` and `apierrors.IsNotFound`, never by comparing strings.
- Pass `context.Context` as the first parameter and never store it in a struct.
- Logging: `log.FromContext(ctx)` (logr) with key/value pairs, `log.Info("Reconciled", "service", name)`. No
  `fmt.Print*`. Never log secrets.
- No package-level mutable state. Define small interfaces where they are consumed, not where they are implemented.
- No generics, goroutines or channels unless the problem needs them; controller-runtime already handles concurrency.

## API types (`api/<version>/`)

- Start at `v1alpha1`. The API group and kinds are decided in the Phase 3 design before scaffolding; don't invent them.
- `Spec` is the desired state written by users; `Status` is the observed state written only by the controller.
  Enable the status subresource (`+kubebuilder:subresource:status`).
- Validate in the schema with markers (`+kubebuilder:validation:Minimum`, `Enum`, `Pattern`, `+kubebuilder:default`)
  instead of in the reconciler. Add `+kubebuilder:printcolumn` for the fields people check with `kubectl get`.
- JSON tags in camelCase. Optional fields get `omitempty` and `+optional`, and are pointers when "unset" must differ
  from the zero value.
- Report state with `[]metav1.Condition` (`Ready`, `Progressing`, `Degraded`) set through `meta.SetStatusCondition`,
  plus `status.observedGeneration`.

## Reconciler

- Level-triggered and idempotent: read the current state, compare it with the desired state, converge. Never rely
  on which event triggered the call, and never assume a previous reconcile finished.
- Fetch the object first; `client.IgnoreNotFound(err)` when it was deleted.
- Set an owner reference on every child (`controllerutil.SetControllerReference`) and watch children with `Owns()`,
  so they are garbage-collected and changes to them trigger a reconcile.
- Create or update children with `controllerutil.CreateOrUpdate` or server-side apply. Don't blindly overwrite
  fields set by other controllers.
- Update status with `r.Status().Update/Patch`, separately from spec changes. Expect conflicts: return the error and
  let the work queue retry.
- On error, return it (rate-limited requeue). Use `RequeueAfter` only to poll something that can't be watched.
- Add finalizers only for cleanup outside the cluster; owner references cover in-cluster children.
- Keep RBAC markers (`+kubebuilder:rbac:...`) next to the reconciler with the minimum verbs, then `make manifests`.
- Telco workloads: `hostNetwork`, `NET_ADMIN` and similar privileges only when the network function needs them,
  with a comment saying why.

## Dependencies and versions

- `k8s.io/api`, `k8s.io/apimachinery` and `k8s.io/client-go` at `v0.<minor>.x` matching the lab cluster's minor
  (`kubernetes_version` in `infra/group_vars/all.yml`), with the controller-runtime release built for it. The envtest
  binaries (`ENVTEST_K8S_VERSION`) use the same minor.
- Add a dependency only when the standard library or controller-runtime don't cover it. Run `go mod tidy`.

## Tests

- envtest suite (Ginkgo/Gomega, as scaffolded) for the reconcilers: every reconcile branch (create, update, child
  drift, deletion, error) gets a test.
- Plain table-driven `testing` tests for pure functions (rendering children, computing conditions).
- Tests never depend on the lab cluster. Manual end-to-end runs use `make install run` from the host, with the
  kubeconfig described in `docs/getting-started.md`.
- The lab has no image registry: to deploy the operator in-cluster, import the image on the node
  (`sudo ctr -n k8s.io images import`) or push it to a registry the node can reach, and set `imagePullPolicy` to match.
