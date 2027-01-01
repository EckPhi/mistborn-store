# AI Workspace

Keeps coding agents off your own computers. They run in one container on your server, sign in with the subscriptions you already pay for, and keep working while you are away.

- **Agents:** Claude Code, Codex, OpenCode, Mistral Vibe, Pi and Oh My Pi. Gemini CLI is included but off, because it needs a paid API key.
- **Ways in:** SSH, the Herdr, Sheprd and Rex clients over SSH, and HAPI in a browser or on a phone.
- **Tools:** Node, Python with uv, Go, Rust, Git, GitHub CLI, Neovim, tmux, and mise for anything else.

## Before you install

1. Install [Tailscale](https://tailscale.com/download) on the server. The app listens on the server itself only, and Tailscale makes it reachable for your devices.
2. Have an Ed25519 SSH public key ready, usually `~/.ssh/id_ed25519.pub`. Backups open only with the matching private key, so keep a copy of it.
3. On Ubuntu 24.04 and later, allow sandboxes as described in the [installation guide](https://github.com/EckPhi/mistborn-store/blob/main/docs/ai-workspace/install.md).

The image takes about 6 GB. The first start also downloads Claude Code and Rex from their vendors.

## Connect

On the server:

```sh
sudo tailscale serve --bg --tcp 2222 tcp://localhost:8110
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8111
```

On your computer:

```sh
ssh -p 2222 dev@server.your-tailnet.ts.net
ai-workspace doctor
ai-workspace agents login claude
ai-workspace agents login codex
```

HAPI opens at `https://server.your-tailnet.ts.net:8443` with the access token from the app's settings.

## Good to know

- Agents cannot reach your home network, other Tailscale devices or your server's other containers, unless you allow an address.
- Agents can read each other's sign-ins and projects, because they share one user. They have internet access, and what they read goes to their provider.
- Claude Code and Codex refuse API keys, so they cannot switch to paid API use. A setting changes that.
- Use a Claude subscription only in Claude Code. Anthropic does not allow it in other agents.
- Updating the app keeps your data and ends running sessions. **Uninstalling or resetting deletes projects and sign-ins.** An encrypted backup is written every day into the app's data folder.

## Guides

- [Install, connect and sign in](https://github.com/EckPhi/mistborn-store/blob/main/docs/ai-workspace/install.md)
- [Backup, update, MCP and troubleshooting](https://github.com/EckPhi/mistborn-store/blob/main/docs/ai-workspace/operations.md)
- [Security and threat model](https://github.com/EckPhi/mistborn-store/blob/main/docs/ai-workspace/security.md)

Claude Code, Rex and the agents belong to their vendors and come under their own terms. This app is not affiliated with them.
