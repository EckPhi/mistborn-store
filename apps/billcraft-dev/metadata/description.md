# BillCraft Test

This app runs the test builds of [BillCraft](https://github.com/EckPhi/billcraft). Every change merged to BillCraft's `main` branch that passes its checks becomes a [prerelease](https://github.com/EckPhi/billcraft/releases) such as `2.13.0-dev.412`, and this app is updated to the newest one. When a new release is higher than the last test build, the app gets that release. It supports **amd64 only**.

For real invoices, use the **BillCraft** app.

## Separate from the BillCraft app

You can install both apps on the same server. This app has its own port (8301), web password, encryption key and data under `${APP_DATA_DIR}/data`. It never reads or changes the data of the BillCraft app.

- A test build can upgrade its data in a way that an older version cannot open. To go back to an older build, start with empty data.
- Do not copy the data directory of the BillCraft app into this one. Each app has its own encryption key, and two apps with the same connections could send invoices twice.
- Test exports go to real services. Use test accounts, or leave destinations, email and the ERP connection unconfigured, so invoices are not sent twice.

## First start

1. Set a **Web password** in the installation form. BillCraft starts without one, but then refuses to save API keys for text recognition providers.
2. Open the app through Runtipi or at `http://<server-ip>:8301`.
3. Under **Settings → Plugins**, choose **Official** to install website plugins.

The version is shown at the bottom of BillCraft's sidebar. Include it when you report a problem.

For passwords containing dollar signs, storage and backups, see the description of the BillCraft app. It works the same way here.
