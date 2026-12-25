#!/usr/bin/env bash
set -euo pipefail
umask 077

# shellcheck source=common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

if [[ $# != 4 ]]; then
    die "Usage: $0 ODOO_CONTAINER POSTGRES_CONTAINER DATABASE NEW_BACKUP_DIRECTORY"
fi

database=$3
backup=$4
data_dir=${ODOO_BACKUP_DATA_DIR:-/var/lib/odoo}
check_database_name "$database"
check_containers "$1" "$2"

base_version=$(docker exec "$postgres" psql --no-psqlrc --tuples-only --no-align \
    --set=ON_ERROR_STOP=1 --username=odoo --dbname="$database" \
    --command="SELECT latest_version FROM ir_module_module WHERE name = 'base' AND state = 'installed'")
[[ $base_version =~ ^[0-9]+\.[0-9]+(\.[0-9]+)*$ ]] ||
    die "Could not determine the installed Odoo version from the base module."

attachment_count=$(docker exec "$postgres" psql --no-psqlrc --tuples-only --no-align \
    --set=ON_ERROR_STOP=1 --username=odoo --dbname="$database" \
    --command="SELECT count(*) FROM ir_attachment WHERE store_fname IS NOT NULL AND store_fname <> ''")
[[ $attachment_count =~ ^[0-9]+$ ]] || die "Could not count file-backed attachments."

mkdir -- "$backup"
docker exec "$postgres" pg_dump --username=odoo --format=custom --dbname="$database" > "$backup/database.dump"
docker exec "$postgres" psql --no-psqlrc --csv --set=ON_ERROR_STOP=1 --username=odoo --dbname="$database" \
    --command="SELECT name, latest_version FROM ir_module_module WHERE state IN ('installed', 'to upgrade', 'to remove') ORDER BY name" \
    > "$backup/modules.csv"
if [[ "$attachment_count" != 0 ]]; then
    docker cp "$web:$data_dir/filestore/$database/." - > "$backup/filestore.tar"
fi
docker cp "$web:/mnt/extra-addons/." - > "$backup/addons.tar"
printf '%s\n%s\n' "$database" "$base_version" > "$backup/manifest"
touch "$backup/complete"
printf 'Backed up %s (Odoo base %s) to %s\n' "$database" "$base_version" "$backup"
