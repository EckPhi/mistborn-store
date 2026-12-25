# shellcheck shell=bash
# Shared checks for the stock Runtipi Odoo Compose service names.

die() {
    printf '%s\n' "$*" >&2
    exit 1
}

check_containers() {
    web=$(docker inspect --type container --format '{{.Id}}' "$1")
    postgres=$(docker inspect --type container --format '{{.Id}}' "$2")
    local web_project pg_project
    local project_label='{{index .Config.Labels "com.docker.compose.project"}}'
    local service_label='{{index .Config.Labels "com.docker.compose.service"}}'
    web_project=$(docker inspect --format "$project_label" "$web")
    pg_project=$(docker inspect --format "$project_label" "$postgres")
    [[ -n "$web_project" && "$web_project" == "$pg_project" ]] ||
        die "Select containers from the same Compose project."
    [[ $(docker inspect --format "$service_label" "$web") == odoo &&
       $(docker inspect --format "$service_label" "$postgres") == odoodb ]] ||
        die "Expected Compose services odoo and odoodb."
    [[ $(docker inspect --format '{{.State.Status}}' "$web") == exited ]] ||
        die "Stop only the Odoo web container first. Leave PostgreSQL running."
    [[ $(docker inspect --format '{{.State.Status}}' "$postgres") == running ]] ||
        die "The PostgreSQL container must be running."
}

check_database_name() {
    local LC_ALL=C
    [[ $1 =~ ^[[:alnum:]][[:alnum:]_.-]{0,62}$ ]] ||
        die "Use an Odoo database name of 1–63 letters, digits, underscores, dots or hyphens."
    case "$1" in
        postgres|template0|template1) die "Choose an Odoo application database." ;;
    esac
}
