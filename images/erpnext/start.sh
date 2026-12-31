#!/bin/bash
# Runs one of the services of the Runtipi app: start-erpnext <service>
set -eo pipefail

ready=sites/.runtipi-ready
# Identifies ERPNext and the connectors in this image.
revisions() {
  cat app-revisions.json
  echo "$CONNECTOR_REVISIONS"
}
# Drops the progress bar, which otherwise floods the log with thousands of updates.
quiet() { stdbuf -oL tr '\r' '\n' | sed -u '/^Updating DocTypes/d'; }

# Creates the site on first start and migrates it after an image change. The .installing marker
# makes an interrupted first install start over; it is never present once a site has been created,
# so --force cannot hit a finished site.
setup() {
  [ -s sites/common_site_config.json ] || echo '{}' > sites/common_site_config.json
  ls -1 apps > sites/apps.txt
  bench set-config -g db_host erpnext-db
  bench set-config -gp db_port 3306
  bench set-config -g redis_cache redis://erpnext-redis-cache:6379
  bench set-config -g redis_queue redis://erpnext-redis-queue:6379
  bench set-config -g redis_socketio redis://erpnext-redis-queue:6379
  bench set-config -gp socketio_port 9000
  bench set-config -g webserver_host erpnext-backend
  bench set-config -gp webserver_port 8000
  bench set-config -g chromium_path /usr/lib/chromium/chromium-headless-shell
  if [ ! -d sites/frontend ] || [ -f sites/.installing ]; then
    echo "Creating the ERPNext site. This takes several minutes."
    touch sites/.installing
    bench new-site frontend --force --set-default --install-app erpnext --install-app enable_banking \
      --install-app billcraft_connector \
      --mariadb-user-host-login-scope='%' --db-root-username=root \
      --db-root-password="$ERPNEXT_DB_ROOT_PASSWORD" --admin-password="$ERPNEXT_ADMIN_PASSWORD" 2>&1 | quiet
    rm sites/.installing
  elif ! revisions | cmp -s - "$ready"; then
    echo "Migrating the ERPNext site to this version."
    for app in enable_banking billcraft_connector; do
      bench --site frontend list-apps | grep "^$app" >/dev/null ||
        bench --site frontend install-app "$app" 2>&1 | quiet
    done
    bench --site frontend migrate 2>&1 | quiet
  fi
  bench --site frontend set-config host_name "$ERPNEXT_URL"
  revisions > "$ready"
  echo "ERPNext is ready."
}

if [ "$1" = setup ]; then
  setup
  exec sleep infinity
fi

# The site must match this image before anything uses it.
until revisions | cmp -s - "$ready"; do sleep 3; done
case "$1" in
  backend) exec start.sh ;;
  websocket) exec node apps/frappe/socketio.js ;;
  queue-short) exec bench worker --queue short,default ;;
  queue-long) exec bench worker --queue long,default,short ;;
  scheduler) exec bench schedule ;;
  *) echo "Unknown service: $1" >&2; exit 1 ;;
esac
