# Hermes Agent

[Hermes Agent](https://github.com/NousResearch/hermes-agent) is a self-hosted AI assistant with browser chat, persistent memory, reusable skills, scheduled tasks, and optional messaging integrations.

## First use

1. Set a Web app password in Runtipi. The default username is `admin`.
2. Enable **Open Port** in Runtipi and open the app from your trusted LAN or VPN. The default port is `9120`.
3. Sign in, then choose a model provider and enter its credentials in the Webapp settings. You can also run `hermes setup` from the container console.

Runtipi derives the Webapp URL from the app's local address. The package uses Hermes username and password sign-in over the local connection.

Runtipi stores the Hermes configuration, provider credentials, sessions, skills, and memory under `app-data/<store-id>/hermes-agent/data/`. Back up that directory together with the app's `app.env`, which holds the Web app credentials and session signing key.

See the [Hermes Docker guide](https://hermesagent.com/docs/user-guide/docker) for container setup and messaging integrations.
