#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."
strategy=${1:-bm25}
platform=${2:-linux/amd64}
case "$strategy" in
  bm25) install=false; embeddings=bm25 ;;
  hybrid) install=true; embeddings=onnx ;;
  *) echo "Usage: $0 [bm25|hybrid] [platform]" >&2; exit 2 ;;
esac

key=$(openssl rand -hex 32)
image="contextrelay-render-memory:$strategy"
container="contextrelay-render-memory-$strategy-$$"
docker build --provenance=false --platform "$platform" --build-arg INSTALL_ONNX="$install" -f backend/Dockerfile.render -t "$image" .
docker run -d --name "$container" --platform "$platform" --memory 512m --memory-swap 512m --cpus 1 \
  -p 127.0.0.1::10000 -e RELAY_WEB_ORIGIN=https://demo.vercel.app -e RELAY_PROXY_KEY="$key" \
  -e RELAY_RENDER_EMBEDDINGS="$embeddings" -e RELAY_GROQ_KEY=unused-test-value \
  -e RELAY_GROQ_MODEL=test-model -e RELAY_DEMO_PROVIDER_REQUESTS=0 "$image"
cleanup() {
  status=$?
  if [ "$status" != 0 ]; then docker logs --tail=30 "$container" >&2 || true; fi
  docker rm -f "$container" >/dev/null
}
trap cleanup EXIT

# The cgroup tracks peak process memory plus file cache and treats swap as disabled.
limit=$(docker exec "$container" cat /sys/fs/cgroup/memory.max)
swap=$(docker exec "$container" cat /sys/fs/cgroup/memory.swap.max)
test "$limit" = 536870912 && test "$swap" = 0
address=$(docker port "$container" 10000/tcp)
RELAY_SMOKE_URL="http://$address" RELAY_SMOKE_KEY="$key" RELAY_SMOKE_STRATEGY="$strategy" python3 deploy/render/smoke.py
peak=$(docker exec "$container" cat /sys/fs/cgroup/memory.peak)
docker exec "$container" cat /sys/fs/cgroup/memory.events
test "$(docker inspect -f '{{.State.OOMKilled}}' "$container")" = false
awk -v peak="$peak" -v limit="$limit" 'BEGIN { printf "Peak %.1f MiB of %.0f MiB\n", peak/1048576, limit/1048576; exit(peak > limit * 0.85) }'
