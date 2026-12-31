# Rex

[Rex](https://www.superlogical.com/rex) keeps terminals and coding agents running on your server, and you attach to them from the Rex apps or the `rex` command. Codex and Claude Code are included.

Rex is free, closed-source software. The app downloads the official release from Superlogical and checks its SHA-256.

## Choose a server mode

- **Login** (default): each project you list gets its own Linux account, with its own sessions, files and settings, so projects stay out of each other's view.
- **Shared**: everything runs in one account called `rex`, with one list of sessions. **Project accounts** is ignored.

You can switch at any time in the app settings. Restarting ends running programs, and nothing is moved between accounts. The accounts of the other mode keep their files and come back when you switch back. To reach the shared files in login mode, add `rex` to **Project accounts**.

Shared mode uses the login server with a single account, not Rex's separate shared server. That way the Tailscale login you entered controls access in both modes.

## Before you install

- You need a [Tailscale](https://tailscale.com) network with MagicDNS and [HTTPS certificates](https://tailscale.com/kb/1153/enabling-https) turned on. Without HTTPS certificates the app starts, but Rex can't connect.
- In the Tailscale admin console, open **Settings → Keys** and choose **Generate auth key**. It starts with `tskey-auth-` and is used once, on first start. An API access token (`tskey-api-`) can't add a device, so the app won't start with one.

There is no web page and no open port. Rex is only reachable over Tailscale.

## Connect

In shared mode, use `https://rex.your-tailnet.ts.net`. In login mode, put the account name in front of the address:

```sh
rex hosts add work https://work@rex.your-tailnet.ts.net
rex hosts add personal https://personal@rex.your-tailnet.ts.net
rex -S work ls
```

Without an account name you get the first one in the list.

## Sign in to Codex and Claude

Sign in once inside each account. You can use the same Codex or Claude subscription in all of them, and usage counts against that one subscription.

```sh
codex login --device-auth
claude
```

Each account's shell runs the bundled agent versions. To use a newer one in a single account, run `npm install -g @openai/codex` or `npm install -g @anthropic-ai/claude-code` there.

## Change projects in login mode

Edit **Project accounts** in the app settings and restart. A new name creates a new account. Removing a name blocks access but keeps its files, and adding the name again brings them back.

A restart ends running programs. Rex restores the sessions, but you have to start agents again.

## Security

- Rex has no passwords. Anyone signed in to Tailscale as the login you entered can use every account.
- Accounts can't read each other's home directories, and they have no administrator rights. They share one container, so this keeps projects tidy but is not a strong barrier against hostile code.
- The app doesn't use the Docker socket or privileged mode.

## Install extra packages

Accounts have no `sudo`. Git, Node.js, Python and common build tools are included. Packages you add as root with `docker exec` disappear when the app is updated.

## Backups

**Runtipi's backups don't include your Rex data.** It is in Docker volumes instead of the app data folder, because Runtipi makes app data writable by everyone and the homes hold your agent sign-ins. Assume that uninstalling the app deletes the volumes. A working restore needs all three:

| Volume | Holds |
|---|---|
| `rex-homes` | Project files, agent sign-ins and Rex's saved sessions |
| `rex-state` | The machine ID that Rex uses to find the saved sessions, plus downloads |
| `rex-tailscale` | The server's identity in your tailnet |

To back up, stop the app in Runtipi, then run this on the server:

```sh
(umask 077; docker run --rm -v rex-homes:/v/homes:ro -v rex-state:/v/state:ro -v rex-tailscale:/v/tailscale:ro \
  debian:13-slim tar --numeric-owner -czf - -C /v . > rex-backup.tar.gz)
```

The file contains your agent sign-ins and the Tailscale identity, so store it like a password.

To restore, first make sure that Rex isn't installed and that `docker volume ls` shows none of the three volumes. Restore the file, then install the app with the same settings:

```sh
docker run --rm -i -v rex-homes:/v/homes -v rex-state:/v/state -v rex-tailscale:/v/tailscale \
  debian:13-slim tar --numeric-owner -xpzf - -C /v < rex-backup.tar.gz
```

Keep `--numeric-owner`: the app recognises each account by the numeric owner of its home. Don't run the original and a restored copy at the same time, because both would use the same Tailscale identity.
