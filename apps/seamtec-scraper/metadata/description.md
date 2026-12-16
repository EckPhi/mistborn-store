# Seamtec Scraper

Read-only scraper for the Seamtec SCADA web UI (`scc.seamtec.net`). The site is a Blazor Server app, so content only exists after a real browser renders it — the scraper drives a headless Chromium (Playwright), logs in, walks the configured entity pages plus the active-errors and event-history pages on individual schedules, and emits datapoints to one or more sinks.

Open the app on port `8099` to view its dashboard and edit, validate, save, or apply the configuration. Scraper output is also available in the container logs.

## Configuration

- **Username / password** — Seamtec credentials, passed via environment.
- **Config file** — defaults to `/config/seamtec.toml`, backed by the editable copy at `app-data/data/config/seamtec.toml`. It defines entities, schedules, errors and events pages, and sinks.
- **Sinks** — configure targets in the dashboard or in the TOML file. The scraper supports stdout, QuestDB or InfluxDB line protocol, MQTT, and Telegraf HTTP.
- **Failure notification URLs** — optional [apprise](https://github.com/caronc/apprise) URLs for scrape-failure notifications.

The Playwright session (login state) persists in `app-data/data/storage/`, so restarts reuse the login instead of re-authenticating.

## Pairing with the QuestDB app

Install the QuestDB app from this store, then point the QuestDB sink at port `9009` on the Runtipi host. Add the scraped tables to QuestDB's **Retention: managed tables** setting to get multi-stage downsampling, archiving and backups of the scraped data.
