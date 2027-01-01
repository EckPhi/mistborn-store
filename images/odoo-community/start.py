#!/usr/bin/env python3
"""Starts Odoo for the Runtipi app, after upgrading installed store addons that changed."""

import ast
import configparser
import os
import pwd
import signal
import subprocess
import sys
import time
from pathlib import Path


def stop(*_):
    """This is the container's first process, which gets no default handling of signals."""
    raise SystemExit("Stopped")


# The imports below take a moment.
signal.signal(signal.SIGTERM, stop)

import psycopg2
from odoo import release
from odoo.modules.module import adapt_version
from odoo.tools import parse_version
from passlib.hash import pbkdf2_sha512

STORE_ADDONS = Path("/opt/store-addons")
OWN_ADDONS = Path("/mnt/extra-addons")
DATA = Path("/var/lib/odoo")
CONFIG = "/tmp/runtipi-odoo.conf"


def log(message):
    print(f"[store] {message}", flush=True)


def become_odoo():
    """Runtipi creates the data folder as root."""
    if os.getuid() != 0:
        return
    user = pwd.getpwnam("odoo")
    if DATA.stat().st_uid != user.pw_uid:
        os.chown(DATA, user.pw_uid, user.pw_gid)
    os.initgroups(user.pw_name, user.pw_gid)
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.environ["HOME"] = user.pw_dir


def write_config():
    master_password = (
        os.getenv("ODOO_COMMUNITY_MASTER_PASSWORD_OVERRIDE") or os.environ["ODOO_COMMUNITY_MASTER_PASSWORD"]
    )
    if not master_password:
        raise ValueError("Database manager master password must be set")
    if not os.environ["ODOO_COMMUNITY_DB_PASSWORD"]:
        raise ValueError("Database user password must be set")
    # Your own copy of a module in data/addons wins over the store's.
    own = [OWN_ADDONS] if any(OWN_ADDONS.glob("*/__manifest__.py")) else []
    config = configparser.ConfigParser(interpolation=None)
    config["options"] = {
        "admin_passwd": pbkdf2_sha512.hash(master_password),
        "addons_path": ",".join(map(str, [*own, STORE_ADDONS])),
        "db_host": "odoodb",
        "db_user": "odoo",
        "db_password": os.environ["ODOO_COMMUNITY_DB_PASSWORD"],
        "data_dir": str(DATA),
        "http_interface": "0.0.0.0",
        "proxy_mode": "True",
    }
    Path(CONFIG).unlink(missing_ok=True)
    with open(CONFIG, "w", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
        config.write(file)
    os.environ["ODOO_RC"] = CONFIG


def query(database, sql, *parameters):
    connection = psycopg2.connect(
        host="odoodb", user="odoo", password=os.environ["ODOO_COMMUNITY_DB_PASSWORD"], dbname=database
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, parameters)
            return cursor.fetchall()
    finally:
        connection.close()


def store_versions():
    """The versions of the addons in this image, without those replaced in data/addons."""
    versions = {}
    for manifest in STORE_ADDONS.glob("*/__manifest__.py"):
        name = manifest.parent.name
        if not (OWN_ADDONS / name / "__manifest__.py").is_file():
            versions[name] = adapt_version(ast.literal_eval(manifest.read_text())["version"])
    return versions


def outdated(database, versions):
    """Installed store addons whose database part is older than the code in this image."""
    if not query(database, "SELECT to_regclass('public.ir_module_module')")[0][0]:
        return []
    base = query(database, "SELECT latest_version FROM ir_module_module WHERE name = 'base'")
    if not base or not (base[0][0] or "").startswith(f"{release.major_version}."):
        log(f"Skipping {database}, which does not belong to Odoo {release.major_version}")
        return []
    installed = query(
        database,
        "SELECT name, latest_version FROM ir_module_module"
        " WHERE state IN ('installed', 'to upgrade') AND name = ANY(%s) ORDER BY name",
        list(versions),
    )
    return [name for name, version in installed if parse_version(version or "0") < parse_version(versions[name])]


def wait_for_database():
    """After a reboot, Docker starts the containers without the order in the Compose file."""
    for attempt in range(60):
        try:
            return query("postgres", "SELECT 1")
        except psycopg2.OperationalError:
            if attempt == 0:
                log("Waiting for PostgreSQL")
            time.sleep(2)
    raise SystemExit("PostgreSQL does not answer")


def run_upgrade(database, modules):
    """Returns whether Odoo finished without an error."""
    process = subprocess.Popen(
        ["odoo", f"--database={database}", f"--update={','.join(modules)}",
         "--stop-after-init", "--no-http", "--max-cron-threads=0", "--workers=0"]
    )
    try:
        return process.wait() == 0
    except SystemExit:
        # PostgreSQL rolls back what the upgrade did not finish.
        process.kill()
        process.wait()
        raise


def upgrade_addons():
    wait_for_database()
    versions = store_versions()
    databases = query(
        "postgres",
        "SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate"
        " AND pg_get_userbyid(datdba) = 'odoo' ORDER BY datname",
    )
    for (database,) in databases:
        try:
            modules = outdated(database, versions)
            if not modules:
                continue
            log(f"Upgrading {', '.join(modules)} in {database}")
            succeeded = run_upgrade(database, modules)
            left = outdated(database, versions)
        except psycopg2.Error as error:
            log(f"Could not check the addons in {database}: {error}")
            continue
        if left:
            log(f"UPGRADE FAILED for {', '.join(left)} in {database}. Odoo starts anyway and tries again at the"
                " next start. Until then, saving vendor bills and bank transactions can fail.")
        elif not succeeded:
            # For example a module in data/addons that depends on one of them.
            log(f"UPGRADE FAILED for a module that depends on {', '.join(modules)} in {database}."
                " Upgrade that module under Apps.")
        else:
            log(f"Upgraded {', '.join(modules)} in {database}")


if __name__ == "__main__":
    become_odoo()
    write_config()
    # With arguments, this is a manual command such as --update.
    if len(sys.argv) == 1:
        upgrade_addons()
    # Odoo sets its own handlers.
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    os.execvp("odoo", ["odoo", *sys.argv[1:]])
