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

If you're moving from the official Runtipi Odoo app, install this package
alongside it and migrate the database and attachments before switching traffic.
See the [migration guide and editable scripts](https://github.com/EckPhi/mistborn-store/tree/main/apps/odoo-community/migrations).
