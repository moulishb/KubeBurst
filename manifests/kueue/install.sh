
#!/usr/bin/env bash

set -euo pipefail

KUEUE_VERSION="v0.17.7"

if [[ "$(kubectl config current-context)" != "kind-kubeburst" ]]; then
    echo "Incorrect Kubernetes context"
    exit 1
fi

echo "Installing Kueue ${KUEUE_VERSION}"

kubectl apply --server-side \
    -f "https://github.com/kubernetes-sigs/kueue/releases/download/${KUEUE_VERSION}/manifests.yaml"

kubectl wait \
    deployment/kueue-controller-manager \
    -n kueue-system \
    --for=condition=available \
    --timeout=300s

echo "Kueue installation completed"
