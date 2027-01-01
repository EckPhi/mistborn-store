#!/usr/bin/env bash
# Installs an ERP app with one image, then updates it to another one, with the app's real Compose file.
# Usage: tests/images/test.sh erpnext|odoo-community NEW_IMAGE [OLD_IMAGE]
set -euo pipefail

app=$1 new=$2 old=${3:-$2}
folder="$(cd "$(dirname "$0")/../.." && pwd)/apps/$app"
work=$(mktemp -d)
export APP_DATA_DIR="$work/data" APP_PROTOCOL=http APP_DOMAIN=localhost TZ=Europe/Vienna
export ERPNEXT_ADMIN_PASSWORD=test-admin ERPNEXT_DB_ROOT_PASSWORD=test-root
export ODOO_COMMUNITY_MASTER_PASSWORD=test-master ODOO_COMMUNITY_MASTER_PASSWORD_OVERRIDE=
export ODOO_COMMUNITY_DB_PASSWORD=test-odoo ODOO_COMMUNITY_POSTGRES_PASSWORD=test-postgres

compose() { docker compose -p "image-test-$app" -f "$work/docker-compose.yml" "$@"; }
finish() {
  status=$?
  if [ "$status" != 0 ]; then compose logs --tail 60 || true; fi
  compose down --timeout 5 >/dev/null 2>&1 || true
  # The containers wrote these files as other users.
  docker run --rm -v "$work:/work" busybox:1.38.0 rm -rf /work/data || true
  rm -rf "$work"
  exit "$status"
}
trap finish EXIT
fail() { echo "FAILED: $*" >&2; exit 1; }
start() {
  echo "== $app with $1"
  sed -E "s#^( +image: )ghcr\.io/eckphi/$app:.*#\1$1#" "$folder/docker-compose.yml" > "$work/docker-compose.yml"
  grep -qF "image: $1" "$work/docker-compose.yml" || fail "the app does not use the image"
  # Recreate once, also when both images are the same. A second time could interrupt the upgrade,
  # or hide its log if it was quick.
  compose up -d --quiet-pull --remove-orphans --force-recreate
}
# wait_for SECONDS SERVICE URL
wait_for() {
  local end=$((SECONDS + $1))
  until compose exec -T "$2" curl -sf -o /dev/null "$3"; do
    [ "$SECONDS" -lt "$end" ] || fail "$3 does not answer"
    sleep 3
  done
}

test_odoo_community() {
  local modules=billcraft_connector,om_account_reconcile,account_statement_import_online_enable_banking,account_statement_import_sheet_file
  sql() { compose exec -T odoodb psql -U postgres -d books -Atc "$1"; }
  start "$old"
  wait_for 120 odoo localhost:8069/web/health
  compose exec -T -u odoo -e ODOO_RC=/tmp/runtipi-odoo.conf odoo \
    odoo -d books -i "$modules" --stop-after-init --no-http --log-level=warn
  sql "INSERT INTO res_partner (name, active, autopost_bills) VALUES ('Kept vendor', true, 'ask')" ||
    fail "could not add a vendor"
  # Upgrade at least one addon, also when both images contain the same version.
  sql "UPDATE ir_module_module SET latest_version = '20.0.0.0.1' WHERE name = 'billcraft_connector'"
  start "$new"
  wait_for 300 odoo localhost:8069/web/health
  compose logs odoo | grep -E "\[store\] Upgraded .*billcraft_connector" || fail "the addon was not upgraded at start"
  compose logs odoo | grep -q "UPGRADE FAILED" && fail "an addon was not upgraded"
  [ "$(sql "SELECT count(*) FROM res_partner WHERE name = 'Kept vendor'")" = 1 ] || fail "the vendor is gone"
  [ "$(sql "SELECT count(*) FROM ir_module_module WHERE state LIKE 'to %'")" = 0 ] || fail "an addon is half upgraded"
  installed=$(sql "SELECT latest_version FROM ir_module_module WHERE name = 'billcraft_connector' AND state = 'installed'")
  compose exec -T odoo grep -F "\"version\": \"$installed\"" /opt/store-addons/billcraft_connector/__manifest__.py ||
    fail "the BillCraft connector is still at $installed"
  wait_for 60 odoo "localhost:8069/web/login?db=books"
}

test_erpnext() {
  # Prints what a signed-in administrator gets from the API.
  api() {
    compose exec -T erpnext bash -ec '
      cd /tmp
      curl -sf -c jar -o /dev/null -d "usr=Administrator&pwd=test-admin" localhost:8080/api/method/login
      curl -sfg -b jar "localhost:8080/$1"' _ "$1"
  }
  start "$old"
  wait_for 900 erpnext localhost:8080/login
  compose exec -T erpnext-backend bench --site frontend execute frappe.client.insert \
    --kwargs '{"doc": {"doctype": "ToDo", "description": "Kept task"}}' >/dev/null
  compose exec -T erpnext-backend bench --site frontend execute frappe.db.commit >/dev/null
  # Migrate, also when both images contain the same versions.
  compose exec -T erpnext-setup rm sites/.runtipi-ready
  start "$new"
  # The marker is gone, so nothing answers before the migration is done.
  wait_for 600 erpnext localhost:8080/login
  compose logs erpnext-setup | grep -F "Migrating the ERPNext site" || fail "the site was not migrated"
  api 'api/resource/ToDo?fields=["description"]' | grep -F "Kept task" || fail "the task is gone"
  versions=$(api api/method/frappe.utils.change_log.get_versions)
  for name in erpnext enable_banking billcraft_connector; do
    grep -qF "\"$name\"" <<< "$versions" || fail "$name is not installed"
  done
  for service in erpnext-websocket erpnext-queue-short erpnext-queue-long erpnext-scheduler; do
    [ -n "$(compose ps -q --status running "$service")" ] || fail "$service does not run"
  done
}

"test_${app//-/_}"
echo "== $app works"
