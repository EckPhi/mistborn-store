# ERPNext

ERPNext is an open-source ERP built on the Frappe Framework. It covers accounting with bank reconciliation and cost centres, invoicing, purchasing, sales, stock, projects, assets and manufacturing.

This package runs the official `frappe/erpnext` image with its own MariaDB and Redis.

## Requirements

- Runtipi 4.10.1 or later
- At least 4 GB of memory for this app
- About 10 GB of free disk space, because the ERPNext image alone unpacks to roughly 7.5 GB

## First start

Runtipi shows the app as running before ERPNext is ready. The first start creates the database and installs ERPNext, which takes several minutes. Until then the page answers with **502 Bad Gateway**. The log of the `erpnext-setup` service ends with `ERPNext is ready.` when it is done.

If downloading the image takes longer than Runtipi's events timeout, Runtipi can report the installation as failed. Raise the timeout in the Runtipi settings, then start the app again.

Sign in as **Administrator** with the password you chose during installation. The setup wizard then asks for country, currency, company and fiscal year.

## Updates

After an update to a new ERPNext version, the setup service migrates the database before the application starts. The page answers with 502 during that time.

Take a Runtipi backup before every update. Going back to an older version does not undo a database migration, so restore the matching backup instead.

## Data and backups

Everything is stored in the app-data directory:

- `db`: the MariaDB database
- `sites`: site configuration and uploaded files, including the encryption key for stored credentials
- `redis-queue`: queued background jobs

Always back up and restore `db` and `sites` together. Keep the generated database root password from the app settings with the backup, and do not change it after the first start.

## Access

Open ERPNext at `http://<runtipi-host>:8103`, or expose it on a domain through Runtipi. On a public server, use a domain with HTTPS and do not leave the port open. The links in emails and PDFs use the address configured in Runtipi.

- [ERPNext documentation](https://docs.frappe.io/erpnext)
- [Frappe Docker](https://github.com/frappe/frappe_docker)
