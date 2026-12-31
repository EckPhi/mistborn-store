# ERPNext

ERPNext is an open-source ERP built on the Frappe Framework. It covers accounting with bank reconciliation and cost centres, invoicing, purchasing, sales, stock, projects, assets and manufacturing.

This package runs ERPNext with its own MariaDB and Redis, plus connectors for importing bank transactions and for receiving invoices from BillCraft. Its image is built in [Mistborn Store](https://github.com/EckPhi/mistborn-store/tree/main/images/erpnext) from the official `frappe/erpnext` image and both connectors.

## Requirements

- Runtipi 4.10.1 or later
- At least 4 GB of memory for this app
- About 10 GB of free disk space, because the ERPNext image alone unpacks to roughly 7.5 GB

## First start

Runtipi shows the app as running before ERPNext is ready. The first start creates the database and installs ERPNext, which takes several minutes. Until then the page answers with **502 Bad Gateway**. The log of the `erpnext-setup` service ends with `ERPNext is ready.` when it is done.

If downloading the image takes longer than Runtipi's events timeout, Runtipi can report the installation as failed. Raise the timeout in the Runtipi settings, then start the app again.

Sign in as **Administrator** with the password you chose during installation. The setup wizard then asks for country, currency, company and fiscal year.

## Bank accounts

The setup service also installs the community [Enable Banking connector](https://github.com/david-loe/enable_banking). It does nothing until you configure it. The connector is not made or supported by Frappe or Enable Banking.

1. In the [Enable Banking control panel](https://enablebanking.com/cp/applications), register a **Production** application with the redirect URL `https://<your ERPNext domain>/api/method/enable_banking.onboarding.callback`. To use only your own accounts, choose **Activate by linking accounts**; this needs no contract.
2. In ERPNext, open **Enable Banking Settings** and enter the application ID and the redirect URL. Paste the private key with **Private Key > Paste Private Key**, then enable the integration.
3. Choose **Connect Bank**. Then create or select the ERPNext bank account for each account found.

Only booked transactions are imported. They arrive as unreconciled bank transactions and post nothing to the ledger. Access to a bank expires after a time set by the bank, and has to be renewed with **Reauthorize**.

## Invoices from BillCraft

The setup service also installs the [BillCraft connector](https://github.com/EckPhi/billcraft-plugins/tree/main/server/erpnext). It lets BillCraft create draft purchase invoices and credit notes, with the service period in the fields **Service From** and **Service Through**, and does nothing until you create an account for BillCraft. The connector's page describes the permissions that the account needs. From BillCraft 2.14.0 on, its role also needs **Read** and **Write** for **BillCraft Connection**, so that changes in ERPNext reach BillCraft right away. The page **BillCraft** below **Purchase Invoice** in the sidebar of **Accounts** then uploads PDFs, shows what is open in BillCraft, matches outgoing bank bookings with purchase invoices, assigns supplier credit notes, links invoices that both sides already have, and keeps suppliers the same on both sides if you turn on the vendor sync in BillCraft.

## Updates

After every update of this app, the setup service migrates the database before the application starts. The page answers with 502 during that time.

Take a Runtipi backup before every update. Going back to an older version does not undo a database migration, so restore the matching backup instead.

## Data and backups

Everything is stored in the app-data directory:

- `db`: the MariaDB database
- `sites`: site configuration and uploaded files, including the encryption key for stored credentials such as the bank connector's private key
- `redis-queue`: queued background jobs

The `apps` folder of older versions of this app is no longer used and can be deleted.

Always back up and restore `db` and `sites` together. Keep the generated database root password from the app settings with the backup, and do not change it after the first start.

## Access

Open ERPNext at `http://<runtipi-host>:8103`, or expose it on a domain through Runtipi. On a public server, use a domain with HTTPS and do not leave the port open. The links in emails and PDFs use the address configured in Runtipi.

- [ERPNext documentation](https://docs.frappe.io/erpnext)
- [Frappe Docker](https://github.com/frappe/frappe_docker)
