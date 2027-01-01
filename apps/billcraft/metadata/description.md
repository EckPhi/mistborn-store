# BillCraft

BillCraft automatically collects invoices from websites and email inboxes and accepts uploaded PDFs. Keep invoices separate for multiple organizations, organize them with tags and rules, and export them to a folder, webhook, Paperless-ngx, sevdesk, Lexware Office, or email.

The image includes Chromium for website integrations, a live browser for interactive sign-in, and Poppler/Tesseract for PDF text extraction and OCR. This release supports **amd64 only**.

## First start

1. Set a strong **Web password** in the installation form. BillCraft starts without one, but then refuses to save API keys for text recognition providers.
2. Open BillCraft through Runtipi or at `http://<server-ip>:8300` and sign in if a password is configured. Enable HTTPS in Runtipi before exposing it to the internet.
3. Under **Settings → Plugins**, choose **Official** to install website plugins, or configure email collection.
4. Add an integration using **+** in the sidebar. Use **Start** and the live browser in **Collect** to sign in, then choose **I'm signed in**. Browser interaction uses the same password-protected web address; no separate VNC port is published.
5. Add destinations under **Settings → Export** and configure the schedule under **Settings → Server**. The default collection interval is 24 hours.

An optional **Upload API token** enables bearer-token authentication for automated PDF uploads. Leave it empty if you do not need token-based uploads. OCR defaults to German and English (`deu+eng`); `eng` selects English only. These languages are included in the image.

## Signing in from BillCraft 2.16.0

The **Web password** only creates the first administrator. Open BillCraft, enter it, choose your own name and password, and set up a passkey or codes from an authenticator app. From then on you sign in with your name. An installation that used only the web password asks for this once, after the update.

If no administrator can sign in any more, turn on **Rescue: let the web password add an administrator** in the app settings and restart the app. Leave the name empty, enter the web password and create another administrator. Under **Settings → People**, choose **Lost device** for the others, then turn the setting off again.

## Storage and backups

Invoices, the SQLite database, settings, plugins, and browser sessions persist under `${APP_DATA_DIR}/data`, mounted at `/data`. The permissions helper prepares this directory for BillCraft's UID/GID 1000 on every start. No external database is required.

Use a folder under `/data` for folder exports so exported copies also persist. Back up the entire data directory with BillCraft stopped, together with the Runtipi app configuration containing the web password, credential encryption key, and optional upload token. Treat backups as sensitive: they may contain supplier credentials, browser sessions, and invoices.

**Settings → Backup & Restore** also provides ZIP backups. The default ZIP excludes saved credentials; credential-inclusive ZIPs are not encrypted. Browser sessions, exported copies, and environment variables are outside these ZIP backups.

From BillCraft 2.15.0, the same page can write these ZIPs on a schedule. Enter `/backups` as the folder, which is `${APP_DATA_DIR}/backups` on the Runtipi host. It is usually on the same disk as the data, so also copy it to another disk or computer.

## Saved credentials and API keys

BillCraft encrypts the credentials it saves with the **Credential encryption key**, which Runtipi generates once. The first start with a key encrypts credentials saved by earlier versions of this app; this cannot be undone. Keep a copy of the key in a safe place, separate from backups of the data directory. If the key is lost or changed, BillCraft still starts, but credentials must be entered again.

If BillCraft says **To manage keys here, protect the server with BC_PASSWORD or BC_PASSWORD_FILE first**, set the **Web password** in the app settings in Runtipi and restart the app. `BC_PASSWORD` is that field, and `BC_PASSWORD_FILE` is the password file described below.

## Passwords containing dollar signs

Docker Compose interpolation can alter `$` characters in form values. For a reliable web password, write the desired password into `${APP_DATA_DIR}/data/password.txt` on the Runtipi host, make it readable by UID 1000, and restart the app. A nonempty file takes precedence over the optional installation-form password. Remove the file and restart to return to the form password.

See the [upstream setup guide](https://github.com/EckPhi/billcraft/blob/main/docs/setup.md) and [automation guide](https://github.com/EckPhi/billcraft/blob/main/docs/automation.md) for more details.
