# Odoo Community migrations

Run these scripts from a Mistborn Store checkout on the Runtipi Docker host.
They use Bash and Docker, and use the database tools in the existing containers.
Keep backup directories in secure storage outside the checkout and app-data
directories. Run one backup or restore per database.

## Move from the official Runtipi Odoo app

These steps cover moving Odoo 20 from the official app's PostgreSQL 15 cluster
to the custom app's PostgreSQL 16 cluster. Keep the official installation until
you've verified the new one. Use the same Odoo series at both ends.

1. Install **Odoo Community** from Mistborn Store beside the official app.
   Leave the destination database manager empty. Identify the container names
   and which project each belongs to.

   ```bash
   docker ps -a --filter label=com.docker.compose.service=odoo \
     --format '{{.Names}} {{.Label "com.docker.compose.project"}}'
   docker ps -a --filter label=com.docker.compose.service=odoodb \
     --format '{{.Names}} {{.Label "com.docker.compose.project"}}'
   docker exec SOURCE_DB psql -U odoo -d postgres -l
   ```

   If the source only has `postgres`, `template0`, and `template1`, create
   your first database in the target app's database manager.

2. Stop only the Odoo web container in each project. Keep the two PostgreSQL
   containers running and prevent other clients or automation from writing
   during the migration. Don't use the Runtipi stop button for this step
   because it also stops PostgreSQL.

   ```bash
   docker stop SOURCE_WEB TARGET_WEB
   bash apps/odoo-community/migrations/backup.sh \
     SOURCE_WEB SOURCE_DB DATABASE /secure-backups/odoo-before-cutover
   ```

   Replace the uppercase arguments with the names from step 1 and your Odoo
   database name. The backup includes a logical database dump, the attachments
   for that database, the custom addons directory, and a `modules.csv`
   inventory of installed modules and versions. If you changed
   `data_dir` in the old `odoo.conf`, set `ODOO_BACKUP_DATA_DIR` to that path
   inside the source container. The standard image uses `/var/lib/odoo`.
   Save any custom configuration separately and reapply the relevant settings
   through your Runtipi override. The target uses its own database credentials
   and database-manager password.

3. If you use custom addons, inspect `addons.tar` and copy compatible modules
   to the target app's `data/addons` directory. Extract into an empty staging
   directory first so you can review the files before copying them.

   ```bash
   mkdir -m 700 /secure-backups/odoo-addons-staging
   tar -xf /secure-backups/odoo-before-cutover/addons.tar \
     -C /secure-backups/odoo-addons-staging
   ```

4. Restore the backup to the new app. The script keeps the original database
   name so Odoo can find its attachments. It refuses to overwrite an existing
   database or filestore. The application role owns the restored objects.
   Custom PostgreSQL roles, grants, or extensions that require administrator
   privileges need to be handled separately.

   ```bash
   bash apps/odoo-community/migrations/restore.sh \
     TARGET_WEB TARGET_DB /secure-backups/odoo-before-cutover
   docker start TARGET_WEB
   ```

5. Test login, installed modules, an existing attachment, and any integrations
   before switching traffic. Keep only one copy running with production mail,
   scheduled jobs, or webhooks enabled. If you need to roll back before
   accepting writes, stop the target web container and start the source web
   container. After accepting writes, reconcile new transactions before
   switching back.

If backup fails, resolve the reported error and choose a new output directory.
Only directories with a `complete` marker can be restored. If restore is
interrupted, inspect the target database and filestore before retrying. Use a
fresh staging instance if the target contains data you need to keep.

## Prepare an Odoo version upgrade

1. Record both current image tags and save the Runtipi settings. Stop the web
   container and use `backup.sh` before applying the upgrade.
2. Restore to a private staging instance on the **source** Odoo series. Block
   staging access to production integrations, mail, and webhooks before starting
   Odoo on the copied database.
3. For an Odoo series change, use a Community-compatible database migration for
   the exact source and target releases. Check
   [OCA OpenUpgrade](https://github.com/OCA/OpenUpgrade) for supported paths and
   compare its module coverage with the backup's `modules.csv`. Keep
   module-specific transformations in the relevant
   addon's `migrations/<new-module-version>/pre-*.py`, `post-*.py`, or
   `end-*.py` files. Odoo runs these when the module is updated. See the
   [Odoo upgrade script reference](https://www.odoo.com/documentation/20.0/developer/reference/upgrades/upgrade_scripts.html).
   The restore script checks the installed base module's series so a plain
   restore can't be mistaken for an Odoo schema migration.
   To test a same-series custom module upgrade, stop the staging web container
   and run the following against the generated staging Compose project with
   its Runtipi env file, Compose files, and project name. This runs the
   module's migration scripts and exits before serving web traffic.

   ```bash
   docker compose --env-file APP_ENV -f COMPOSE_FILE -p STAGING_PROJECT \
     run --rm --no-deps odoo --database=DATABASE --update=MODULE --stop-after-init --no-http
   ```

4. Verify the upgraded staging copy before changing production. Repeat the
   tested process from a fresh backup during the cutover. When publishing a
   store update, change both Odoo image references in `docker-compose.yml`
   and run the store's `scripts/update-config.ts` helper to sync the app
   version and bump `tipi_version`. PostgreSQL major upgrades also require
   a separate data directory and migration.

## Rehearse a major upgrade with OpenUpgrade

The optional runner currently supports **18.0 → 19.0** for modules with
confirmed coverage in the pinned [OpenUpgrade revision](https://github.com/OCA/OpenUpgrade/commit/a40ddc1acbad232054a40433907d199a4f9e0e7d).
It refuses 19.0 → 20.0 and other series changes. Modules with empty or
unknown coverage, including custom addons absent from OCA's table, also block
the run. Check the [19.0 → 20.0 migration tracker](https://github.com/OCA/OpenUpgrade/issues/6044)
for progress on that path.

On the staging Docker host, use Python 3, Git, Docker with BuildKit, and a
local OpenUpgrade checkout containing the pinned commit. Use a private
directory for the backup, migration log, and result.

```bash
git clone --branch 19.0 https://github.com/OCA/OpenUpgrade.git /path/to/OpenUpgrade
python3 apps/odoo-community/migrations/openupgrade.py \
  /secure-backups/odoo18 /path/to/OpenUpgrade --target 19.0
```

Without `--output` the runner checks `modules.csv` against OCA's coverage
table and exits before starting Docker. Specify a new output directory to run
the migration on a copy.

```bash
python3 apps/odoo-community/migrations/openupgrade.py \
  /secure-backups/odoo18 /path/to/OpenUpgrade --target 19.0 \
  --output /secure-backups/odoo19-rehearsal
```

The runner starts a disposable PostgreSQL container with no external network,
restores the dump, and compares its installed modules with `modules.csv`
before running OpenUpgrade. Odoo runs without an HTTP listener or cron. The
runner removes the temporary containers and volume when it exits. A successful
result includes the migrated dump and attachments in the format expected by
`restore.sh`. Restore it to a private target-series staging instance and test
your workflows there. An incomplete output directory may contain
`openupgrade.log` for diagnosis. Use a fresh output directory for a retry.

Runtipi continues to run the standard Odoo image during normal starts
and updates. Run OpenUpgrade explicitly when rehearsing a major upgrade.
