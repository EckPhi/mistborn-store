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

The image of this app is built in
[Mistborn Store](https://github.com/EckPhi/mistborn-store/tree/main/images/odoo-community)
from the official Odoo image and optional addons for bank feeds and reconciliation.
Nothing changes in Odoo until you install one of them.

Enable developer mode in **Settings**. Open **Apps**, choose **Update Apps
List**, clear the default **Apps** search filter, and search for the addon by
its technical name. Install the addons you want to use.

- `om_account_reconcile`: reconciliation screen by Odoo Mates
- `account_statement_import_online_enable_banking`: bank feed through
  [Enable Banking](https://enablebanking.com), by Molnkontakt. It is written
  for Odoo 19 and adjusted for Odoo 20 by this package.
- `account_statement_import_sheet_file`: TXT and CSV statement import by OCA

For the bank feed, register a **Production** application at Enable Banking with
the redirect URL `https://<your Odoo domain>/enable_banking/callback`. You can
restrict it to your own accounts, which needs no contract. In Odoo, set the
bank account and the online source on the bank journal, then enter the
application ID and private key in the provider and set the bank country. Banks
usually allow only a few automatic requests a day, and one request is made per
statement, so choose monthly statements before importing a longer period.

## Invoices from BillCraft

The image also contains `billcraft_connector`, which lets
[BillCraft](https://github.com/EckPhi/billcraft) create draft vendor bills and credit notes.
Install it under **Apps** like the addons above. The
[connector's page](https://github.com/EckPhi/billcraft-plugins/tree/main/server/odoo-community)
describes the account that BillCraft needs.

**Vendors → BillCraft** uploads PDFs to BillCraft and shows what is open there, from
BillCraft 2.14.0 on. It also suggests vendor bills for outgoing bank bookings,
assigns vendor credit notes, links bills that both sides already have, and keeps
vendors the same on both sides if you turn on the vendor sync in BillCraft.

## Updates

When an update of this app contains a newer version of an addon that you installed, the app
upgrades the addon in your database before Odoo starts. You don't need to restart Odoo or
select **Upgrade** under **Apps**. The page is unavailable during that time, usually for less than
a minute. If an upgrade fails, Odoo starts with the old state of the addon, the log of the `odoo`
service says `UPGRADE FAILED`, and the app tries again at the next start.

Take a Runtipi backup before every update. The folder `data/store-addons` of older versions of
this app is no longer used and can be deleted.

A copy of a module in `data/addons` takes precedence over the one in the image. Upgrade
such a module yourself under **Apps**.

## Moving from the official app

If you're moving from the official Runtipi Odoo app, install this package
alongside it and migrate the database and attachments before switching traffic.
See the [migration guide and editable scripts](https://github.com/EckPhi/mistborn-store/tree/main/apps/odoo-community/migrations).
