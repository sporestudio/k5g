#!/bin/sh
# Lint every chart and validate what it renders against the Kubernetes
# schemas, without a cluster.
#
# Usage: charts/validate.sh
#
# Each chart is rendered with its default values and once more with each file
# in its ci/ folder, which turn on what the defaults leave off.
# Needs helm and kubeconform in PATH.
set -eu

kubernetes_version=1.37.0

cd "$(dirname "$0")"
# Render to a file first: in a pipeline, a failed `helm template` would feed
# kubeconform nothing and pass (POSIX sh has no pipefail).
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

check() {
  chart=$1
  shift
  helm lint --strict --quiet "$chart" "$@" \
    && helm template test "$chart" --namespace test --kube-version "$kubernetes_version" "$@" > "$tmp/rendered.yaml" \
    && kubeconform -strict -summary -kubernetes-version "$kubernetes_version" "$tmp/rendered.yaml"
}

status=0
for file in */Chart.yaml; do
  chart=$(dirname "$file")
  echo "==> $chart"
  check "$chart" || status=1
  for values in "$chart"/ci/*.yaml; do
    [ -e "$values" ] || continue
    echo "==> $chart with $values"
    check "$chart" --values "$values" || status=1
  done
done
exit "$status"
