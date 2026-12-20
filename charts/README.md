# Helm charts

Charts for the network functions that have no usable upstream chart.
[`k5g-gitops`](https://github.com/sporestudio/k5g-gitops) decides where they
run and with which values; Flux installs them. Do not `helm install` them in
the lab by hand.

| Chart | Deploys |
| --- | --- |
| [`pyhss`](pyhss/) | [PyHSS](https://github.com/pyhss/pyhss), the HSS, with its Valkey queue |

## Conventions

- **Every change bumps `version`** in `Chart.yaml` (SemVer). Flux compares
  only that field, so a change without a new version never reaches the cluster.
  CI fails without it.
- **`appVersion`** is the version of the deployed software.
- **Images are pinned** to an exact tag, and upstream images also to a digest.
- **No secrets in values.** A chart takes the name of a `Secret` that already
  exists; in the lab, External Secrets creates it from OpenBao.
- **Every value is documented** with a comment in `values.yaml`.

## Validate

```bash
make charts
```

It needs `helm` and [`kubeconform`](https://github.com/yannh/kubeconform) in
`PATH`. [`validate.sh`](validate.sh) runs `helm lint` on each chart and checks
what it renders against the Kubernetes schemas, with the default values and
with each file in the chart's `ci/` folder. Files under `templates/` are Go
templates, not YAML, so the YAML hooks skip them.
