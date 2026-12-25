#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

if [[ $# != 3 ]]; then
    die "Usage: $0 ODOO_CONTAINER POSTGRES_CONTAINER BACKUP_DIRECTORY"
fi

backup=$3
[[ -f "$backup/complete" && -s "$backup/database.dump" && -s "$backup/manifest" ]] ||
    die "The backup is incomplete."
{
    IFS= read -r database
    IFS= read -r base_version
} < "$backup/manifest"
check_database_name "$database"
check_containers "$1" "$2"
[[ $base_version =~ ^[0-9]+\.[0-9]+(\.[0-9]+)*$ ]] ||
    die "The backup manifest has an invalid Odoo base version."

target_version=$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$web" |
    sed -n 's/^ODOO_VERSION=//p')
# Installed base versions contain the Odoo release followed by the module version.
IFS=. read -r source_major source_minor _ <<< "$base_version"
[[ "$target_version" == "$source_major.$source_minor" ]] ||
    die "Backup base version $base_version and target Odoo $target_version require a series-specific migration."
image=$(docker inspect --format '{{.Image}}' "$web")
if [[ -f "$backup/filestore.tar" ]]; then
    files=$backup/filestore.tar
    has_filestore=yes
else
    files=/dev/null
    has_filestore=no
fi

# createdb reserves the name. Never drop or restore over a pre-existing database.
docker exec "$postgres" createdb --username=odoo --template=template0 -- "$database"
rollback_database() {
    local status=$?
    if (( status != 0 )); then
        docker exec "$postgres" dropdb --username=odoo -- "$database" ||
            printf 'Could not remove the new database %s after restore failed.\n' "$database" >&2
    fi
}
trap rollback_database EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker exec -i "$postgres" pg_restore --username=odoo --dbname="$database" \
    --no-owner --no-acl --single-transaction < "$backup/database.dump"

docker run --rm -i --network none --user 0:0 --volumes-from "$web" \
    --entrypoint /bin/sh "$image" -ec '
        destination="/var/lib/odoo/filestore/$1"
        test ! -e "$destination" && test ! -L "$destination" || {
            printf "Filestore already exists at %s\n" "$destination" >&2
            exit 1
        }
        test "$2" = yes || exit 0
        install -d -o odoo -g odoo /var/lib/odoo/filestore
        stage=$(mktemp -d /var/lib/odoo/filestore/.restore.XXXXXXXX)
        trap '\''rm -rf -- "$stage"'\'' EXIT
        tar --extract --no-same-owner --file=- --directory="$stage"
        chown -hR odoo:odoo "$stage"
        mv -nT -- "$stage" "$destination"
        test ! -d "$stage"
    ' -- "$database" "$has_filestore" < "$files"
trap - EXIT INT TERM
printf 'Restored %s. Verify custom addons before starting Odoo.\n' "$database"
