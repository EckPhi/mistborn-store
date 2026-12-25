#!/usr/bin/env python3
"""Rehearse a supported OpenUpgrade migration on a disposable database."""

import argparse
import csv
import io
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time


OPENUPGRADE_COMMIT = "a40ddc1acbad232054a40433907d199a4f9e0e7d"
COVERAGE_FILE = "docsource/modules180-190.rst"
POSTGRES_IMAGE = "postgres:16.16"
MODULE_QUERY = """
SELECT name, latest_version FROM ir_module_module
WHERE state IN ('installed', 'to upgrade', 'to remove', 'to install')
ORDER BY name
"""


def command(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def modules_from_csv(text):
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    if next(reader, None) != ["name", "latest_version"]:
        raise ValueError("Expected modules.csv with name and latest_version columns.")
    modules = {}
    for row in reader:
        if len(row) != 2 or not re.fullmatch(r"[a-zA-Z0-9_]+", row[0]):
            raise ValueError("Invalid row in the module inventory.")
        name, version = row
        if name in modules or not version.strip():
            raise ValueError(f"Missing version or duplicate inventory entry for {name}.")
        modules[name] = version
    return modules


def check_backup(backup, checkout, target):
    required = ("complete", "database.dump", "addons.tar", "manifest", "modules.csv")
    if not all((backup / filename).is_file() for filename in required):
        raise ValueError("Use a complete backup directory from backup.sh.")
    database, version = (backup / "manifest").read_text().splitlines()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", database) or database in {
        "postgres", "template0", "template1"
    }:
        raise ValueError("The backup manifest contains an invalid application database name.")
    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)+", version):
        raise ValueError("The backup manifest contains an invalid Odoo base version.")
    source = ".".join(version.split(".")[:2])
    if (source, target) != ("18.0", "19.0"):
        raise ValueError(f"Unsupported migration {source} → {target}. The runner supports 18.0 → 19.0.")

    modules = modules_from_csv((backup / "modules.csv").read_text())
    if modules.get("base") != version:
        raise ValueError("The backup manifest and modules.csv disagree about the base version.")
    coverage_text = command(
        "git", "-C", str(checkout), "show", f"{OPENUPGRADE_COMMIT}:{COVERAGE_FILE}",
        capture_output=True, text=True,
    ).stdout
    statuses = {}
    for kind, name, status in re.findall(
        r"^\|\s*(?:\|(del|new)\|\s*)?([a-zA-Z0-9_]+)\s*\|\s*([^|\n]*)\|",
        coverage_text, re.MULTILINE,
    ):
        if kind != "new":
            statuses[name] = status.strip()
    unsupported = [
        f"{name} ({statuses.get(name) or 'no confirmed coverage'})"
        for name in sorted(modules)
        if statuses.get(name) not in {"Done", "Nothing to do"}
    ]
    if unsupported:
        raise ValueError("Unsupported modules for this OpenUpgrade revision: " + ", ".join(unsupported))
    return database, modules


def db_csv(container, database, query):
    return command(
        "docker", "exec", container, "psql", "-X", "--csv", "-v", "ON_ERROR_STOP=1",
        "-U", "odoo", "--dbname", database, "-c", query, text=True, capture_output=True,
    ).stdout


def migrate(backup, checkout, database, modules, target, output):
    output.mkdir(mode=0o700)
    prefix = f"odoo-openupgrade-{secrets.token_hex(8)}"
    postgres = f"{prefix}-db"
    worker = f"{prefix}-worker"
    volume = f"{prefix}-data"
    volume_mount = f"type=volume,source={volume},target=/var/lib/odoo"
    password = secrets.token_hex(24)

    with tempfile.TemporaryDirectory(prefix="odoo-openupgrade-") as directory:
        work = Path(directory)
        addons = work / "addons"
        addons.mkdir()
        addons.chmod(0o755)
        # The exported sources and the coverage table come from the same commit.
        with (work / "source.tar").open("wb") as archive:
            command(
                "git", "-C", str(checkout), "archive", OPENUPGRADE_COMMIT,
                "openupgrade_framework", "openupgrade_scripts", stdout=archive,
            )
        command("tar", "-xpf", str(work / "source.tar"), "-C", str(addons))
        with Path(__file__).with_name("OpenUpgrade.Dockerfile").open("rb") as dockerfile:
            command("docker", "build", "--iidfile", str(work / "image"), "-", stdin=dockerfile)
        image = (work / "image").read_text().strip()

        try:
            command("docker", "volume", "create", volume)
            command(
                "docker", "run", "-d", "--rm", "--name", postgres, "--network", "none",
                "--env", "POSTGRES_USER=odoo", "--env", "POSTGRES_DB=postgres",
                "--env", "POSTGRES_PASSWORD", POSTGRES_IMAGE,
                env={**os.environ, "POSTGRES_PASSWORD": password},
            )
            for _ in range(60):
                if subprocess.run(
                    ("docker", "exec", postgres, "pg_isready", "-h", "127.0.0.1", "-d", "postgres", "-U", "odoo"),
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ).returncode == 0:
                    break
                time.sleep(1)
            else:
                raise ValueError("The disposable PostgreSQL container did not become ready.")

            command("docker", "exec", postgres, "createdb", "-U", "odoo", "--template=template0", database)
            with (backup / "database.dump").open("rb") as dump:
                command(
                    "docker", "exec", "-i", postgres, "pg_restore", "-U", "odoo", "--dbname", database,
                    "--no-owner", "--no-acl", "--single-transaction", stdin=dump,
                )
            if modules_from_csv(db_csv(postgres, database, MODULE_QUERY)) != modules:
                raise ValueError("The restored database inventory differs from modules.csv.")

            # The worker shares only the isolated database container's loopback interface.
            filestore = backup / "filestore.tar"
            has_filestore = filestore.is_file()
            with (filestore if has_filestore else Path(os.devnull)).open("rb") as files:
                command(
                    "docker", "run", "--rm", "-i", "--network", "none", "--user", "0:0",
                    "--mount", volume_mount, "--entrypoint", "/bin/sh", image, "-ec",
                    'path="/var/lib/odoo/filestore/$1"; mkdir -p "$path"; '
                    'if [ "$2" = yes ]; then tar -xf - --no-same-owner -C "$path"; fi; '
                    'chown -hR odoo:odoo /var/lib/odoo',
                    "--", database, "yes" if has_filestore else "no", stdin=files,
                )
            log_path = output / "openupgrade.log"
            with log_path.open("wb") as log:
                command(
                    "docker", "run", "--rm", "--name", worker, "--network", f"container:{postgres}",
                    "--mount", volume_mount, "--env", "PGPASSWORD",
                    "--mount", f"type=bind,source={addons},target=/upgrade,readonly",
                    "--entrypoint", "odoo", image,
                    "--database", database, "--db_host", "127.0.0.1", "--db_user", "odoo",
                    "--data-dir", "/var/lib/odoo", "--addons-path", "/upgrade",
                    "--load", "base,web,openupgrade_framework", "--update", "all",
                    "--stop-after-init", "--no-http", "--max-cron-threads", "0",
                    env={**os.environ, "PGPASSWORD": password}, stdout=log, stderr=subprocess.STDOUT,
                )
            base_migration_ran = False
            with log_path.open(errors="replace") as log:
                for line in log:
                    if re.match(r"^\d{4}-\d{2}-\d{2} \S+ \d+ (ERROR|CRITICAL) ", line):
                        raise ValueError(f"Odoo reported migration errors. See {log_path}.")
                    if "OpenUpgrade: base: pre-migration script called" in line:
                        base_migration_ran = True
            if not base_migration_ran:
                raise ValueError(f"OpenUpgrade did not report running the base migration. See {log_path}.")
            inventory = db_csv(postgres, database, MODULE_QUERY)
            version = modules_from_csv(inventory).get("base", "")
            if not version.startswith(f"{target}."):
                raise ValueError(f"The migrated base module did not reach Odoo {target}.")
            pending = db_csv(postgres, database, "SELECT name FROM ir_module_module WHERE state LIKE 'to %'")
            if list(csv.reader(io.StringIO(pending))) != [["name"]]:
                raise ValueError("The migrated database still has pending module changes.")

            with (output / "database.dump").open("wb") as dump:
                command("docker", "exec", postgres, "pg_dump", "-U", "odoo", "-Fc", database, stdout=dump)
            with (output / "filestore.tar").open("wb") as files:
                command(
                    "docker", "run", "--rm", "--network", "none", "--mount", volume_mount,
                    "--entrypoint", "tar", image, "-cf", "-", "-C", f"/var/lib/odoo/filestore/{database}", ".",
                    stdout=files,
                )
            shutil.copyfile(backup / "addons.tar", output / "addons.tar")
            (output / "modules.csv").write_text(inventory)
            (output / "manifest").write_text(f"{database}\n{version}\n")
            (output / "complete").touch()
        finally:
            for args in (("rm", "-f", worker), ("rm", "-f", postgres), ("volume", "rm", volume)):
                subprocess.run(("docker", *args), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("checkout", type=Path, help="Local checkout containing the pinned OCA/OpenUpgrade commit")
    parser.add_argument("--target", required=True, help="Target Odoo series, for example 19.0")
    parser.add_argument("--output", type=Path, help="New directory for the migrated backup. Omit for a coverage check.")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        database, modules = check_backup(args.backup, args.checkout, args.target)
        print(f"Coverage confirmed for {len(modules)} modules at {OPENUPGRADE_COMMIT}.", flush=True)
        if args.output is not None:
            migrate(args.backup, args.checkout, database, modules, args.target, args.output)
            print(f"Migrated backup saved to {args.output}. Restore it to a private Odoo {args.target} instance for review.")
    except (ValueError, OSError, csv.Error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"OpenUpgrade: {error}\n")


if __name__ == "__main__":
    main()
