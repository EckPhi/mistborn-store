# Rex

[Rex](https://www.superlogical.com/rex) keeps terminals and coding agents running on your server, and you attach to them from the Rex apps or the `rex` command. This app runs the Rex **login server**. Each project you list gets its own Linux account, with its own sessions, files and settings, so projects stay out of each other's view. Codex and Claude Code are installed for every account.

Rex is free, closed-source software. The app downloads the official release from Superlogical and checks its SHA-256.

## Before you install

- You need a [Tailscale](https://tailscale.com) network with MagicDNS and [HTTPS certificates](https://tailscale.com/kb/1153/enabling-https) turned on. Without HTTPS certificates the app starts, but Rex can't connect.
- Create an auth key in the Tailscale admin console under **Settings → Keys**. It is used once, on first start.

There is no web page and no open port. Rex is only reachable over Tailscale.

## Connect

Put the account name in front of the address:

```sh
rex hosts add work https://work@rex.your-tailnet.ts.net
rex hosts add personal https://personal@rex.your-tailnet.ts.net
rex -S work ls
```

Without an account name you get the first one in the list.

## Sign in to Codex and Claude

Sign in once inside each project account. You can use the same Codex or Claude subscription in all of them, and usage counts against that one subscription.

```sh
codex login --device-auth
claude
```

Each account's shell runs the bundled agent versions. To use a newer one in a single account, run `npm install -g @openai/codex` or `npm install -g @anthropic-ai/claude-code` there.

## Change projects

Edit **Project accounts** in the app settings and restart. A new name creates a new account. Removing a name blocks access but keeps its files, and adding the name again brings them back.

A restart ends running programs. Rex restores the sessions, but you have to start agents again.

## Security

- Rex has no passwords. Anyone signed in to Tailscale as the login you entered can use every account in the list.
- Accounts can't read each other's home directories, and they have no administrator rights. They share one container, so this keeps projects tidy but is not a strong barrier against hostile code.
- The app doesn't use the Docker socket or privileged mode.

## Install extra packages

Accounts have no `sudo`. Git, Node.js, Python and common build tools are included. Packages you add as root with `docker exec` disappear when the app is updated.

## Backups

Home directories are in the `homes` Docker volume, not in the app data folder, because Runtipi makes app data writable by everyone and the homes hold your agent sign-ins. **Runtipi backups may not include them.** Push your work to Git, or back up that volume yourself. Assume that uninstalling the app deletes it.
