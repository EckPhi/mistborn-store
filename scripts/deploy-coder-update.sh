#!/usr/bin/env bash
# Run from a timer on the RunTipi host, using its local CLI and Docker daemon.
set -euo pipefail

root=${RUNTIPI_ROOT:?Set the RunTipi installation directory}
store=${RUNTIPI_CODER_STORE:?Set the installed store name}
catalog=${RUNTIPI_CODER_CATALOG:?Set the Coder app directory in the synced RunTipi store}
[[ "$store" =~ ^[a-zA-Z0-9_-]+$ && "$catalog" == /* ]]
urn="coder-dev:$store"
cd "$root"
command -v flock >/dev/null
exec 9>.coder-platform-update.lock
flock -n 9 || exit 0

installed="apps/$store/coder-dev/config.json"
test -f "$installed"
./runtipi-cli appstore update
test -f "$catalog/release.json" || exit 0
version=$(jq -er '.version' "$catalog/config.json")
revision=$(jq -er '.tipi_version | select(type == "number")' "$catalog/config.json")
current=$(jq -er '.tipi_version | select(type == "number")' "$installed")
(( revision > current )) || exit 0
image=$(jq -er --arg version "$version" --argjson revision "$revision" '
  select(.version == $version and .store_revision == $revision and
    .checks.ci == true and .checks.disposable_pilot == true) | .image
' "$catalog/release.json")
[[ "$image" =~ ^ghcr\.io/eckphi/coder-platform/workspace:v[0-9]+\.[0-9]+\.[0-9]+-platform\.[0-9]+@sha256:[a-f0-9]{64}$ ]]
grep -Fxq "    image: $image" "$catalog/docker-compose.yml"
layout=$(jq -er '.layout // ""' "$catalog/release.json")

matches_release() {
  local role=$1 expected=$2 id
  id=$(docker ps -q --filter "label=runtipi.appurn=$urn" --filter "label=com.docker.compose.service=$role")
  [[ -n "$id" ]] &&
    [[ "$(docker inspect --format '{{.Config.Image}} {{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$id")" == "$image $expected" ]]
}

./runtipi-cli app update "$urn"
for _attempt in {1..120}; do
  if matches_release coder-dev healthy &&
     { [[ "$layout" == embedded-bootstrap ]] || matches_release coder-dev-bootstrap healthy; } &&
     matches_release coder-dev-offload running; then
    echo "Coder $version is healthy"
    exit 0
  fi
  sleep 5
done
echo "Coder $version did not become healthy on the approved digest" >&2
exit 1
