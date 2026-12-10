#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
for tool in docker kubectl kind openssl; do
    command -v "$tool" >/dev/null || { echo "Ошибка: требуется $tool." >&2; exit 1; }
done
mkdir -p "$root/.local"
export KUBECONFIG="$root/.local/kubeconfig"

if [[ ! -f $root/.env ]]; then
    (umask 077; printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > "$root/.env")
fi
if ! awk -F= '/^POSTGRES_PASSWORD=./ { found=1 } END { exit !found }' "$root/.env"; then
    echo "Ошибка: заполните POSTGRES_PASSWORD в $root/.env" >&2
    exit 1
fi

if ! kind get clusters | awk '$0 == "hw4" { found=1 } END { exit !found }'; then
    kind create cluster --name hw4 --config "$root/kind.yaml" --kubeconfig "$KUBECONFIG" --wait 180s
else
    kind export kubeconfig --name hw4 --kubeconfig "$KUBECONFIG"
fi

docker update --cpus 2 --memory 2g --memory-swap 2g hw4-control-plane >/dev/null
docker build --tag design-hw4-app:1.0 "$root/app"
kind load docker-image design-hw4-app:1.0 --name hw4
kubectl --context kind-hw4 apply -k "$root"
kubectl --context kind-hw4 -n hw4 rollout status statefulset/db --timeout=300s
kubectl --context kind-hw4 -n hw4 rollout status deployment/app --timeout=300s
kubectl --context kind-hw4 -n hw4 rollout status deployment/nginx --timeout=180s
kubectl --context kind-hw4 -n hw4 get pods,services,pvc
printf '\nСтек готов. Для доступа выполните:\n'
printf 'KUBECONFIG="%s" kubectl -n hw4 port-forward service/nginx 8080:80\n' "$KUBECONFIG"
