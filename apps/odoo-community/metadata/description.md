# Odoo Community

Odoo Community includes CRM, sales, invoicing, inventory, and other apps you can
enable as needed. This package runs Odoo 20 with PostgreSQL 16. The optional
direct access port is 8169.

Set **Database manager master password** in the Runtipi app settings, then
restart Odoo. Use that password at `/web/database/manager` to create or restore
a database. Leave the field blank to use the generated password. You can view
the generated value on the Docker host with the name of the Odoo web container.

```sh
docker exec ODOO_WEB_CONTAINER printenv ODOO_COMMUNITY_MASTER_PASSWORD
```

The Odoo administrator account you create there is your application login.

PostgreSQL, the filestore, and custom addons live in the app's data directory.
Put each custom module directly under `data/addons` and restart Odoo after
adding it. Back up the app settings with the data. The two PostgreSQL passwords
are used at first initialization. Rotate them in PostgreSQL before changing
their Runtipi settings.

## Bank feeds and reconciliation

Odoo Community imports no bank data and has no reconciliation screen. On its
first start this package downloads community addons for both from GitHub (about
280 MB of traffic, 6 MB kept in `data/store-addons`). Odoo answers once the
download is done. If GitHub cannot be reached, Odoo starts without the missing
addons, or with their earlier version, and tries again at the next start. Nothing changes in your database until you install an addon:
open **Apps**, choose **Update Apps List**, and search for its name.

- `om_account_reconcile`: reconciliation screen by Odoo Mates
- `account_statement_import_online_enable_banking`: bank feed through
  [Enable Banking](https://enablebanking.com), by Molnkontakt. It is written
  for Odoo 19 and adjusted for Odoo 20 by this package.
- `account_statement_import_sheet_file`: CSV and TXT statement import by OCA.
  Export Excel statements as CSV first.

For the bank feed, register a **Production** application at Enable Banking with
the redirect URL `https://<your Odoo domain>/enable_banking/callback`. You can
restrict it to your own accounts, which needs no contract. In Odoo, set the
bank account and the online source on the bank journal, then enter the
application ID and private key in the provider and set the bank country. Banks
usually allow only a few automatic requests a day, and one request is made per
statement, so choose monthly statements before importing a longer period.

## Invoices from BillCraft

The package also downloads `billcraft_connector`, which lets
[BillCraft](https://github.com/EckPhi/billcraft) create draft vendor bills.
Install it under **Apps** like the addons above. The
[connector's page](https://github.com/EckPhi/billcraft-plugins/tree/main/server/odoo-community)
describes the account that BillCraft needs.

A copy of a module in `data/addons` takes precedence over the downloaded one.

## Moving from the official app

If you're moving from the official Runtipi Odoo app, install this package
alongside it and migrate the database and attachments before switching traffic.
See the [migration guide and editable scripts](https://github.com/EckPhi/mistborn-store/tree/main/apps/odoo-community/migrations).
