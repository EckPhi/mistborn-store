# Rex

[Rex](https://www.superlogical.com/rex) keeps terminals and coding agents running on your server, and you attach to them from the Rex apps or the `rex` command. Codex and Claude Code are included. Everything runs in one account called `rex`, with one list of sessions.

Rex is free, closed-source software. The app downloads the official release from Superlogical and checks its SHA-256.

## Security: read this first

**There is no sign-in and no encryption.** Anyone who can reach the port can run commands in Rex, read its files, and use its Codex and Claude sign-ins.

- Install it only on a server in a home network where you trust every device, guests' included.
- Don't forward the port on your router or put a public domain in front of it.
- Don't install it on a server with a public IP address. Docker opens the port on every address of the server, and firewalls such as `ufw` often don't block ports opened by Docker.
- Other apps on the same server can reach it too.

The `rex` account has no administrator rights, and the app doesn't use the Docker socket or privileged mode.

## Connect

The port is `8107` unless you change it in Runtipi. In the Rex app for Mac, choose **Add Remote Host…** and enter `http://` followed by your server's address and the port. On the command line:

```sh
rex hosts add home http://192.168.1.20:8107
rex -S home ls
```

A new server shows an empty session list.

## Sign in to Codex and Claude

```sh
codex login --device-auth
claude
```

To use a newer version than the included one, run `npm install -g @openai/codex` or `npm install -g @anthropic-ai/claude-code`.

A restart ends running programs. Rex restores the sessions, but you have to start agents again.

## Install extra packages

The account has no `sudo`. Git, Node.js, Python and common build tools are included. Packages you add as root with `docker exec` disappear when the app is updated.

## Updating from the Tailscale version

Files from the project accounts are kept but no longer shown. They are in the `rex-homes` volume, in one folder per project. To copy a project into the `rex` account, run this on the server, with your project's name in place of `work`:

```sh
docker exec rex_mistborn-store-rex-1 sh -c 'cp -a /home/work /home/rex/work && chown -R rex:rex /home/rex/work'
```

You can also remove the `rex` device in the Tailscale admin console. The `rex-tailscale` volume is no longer used.

## Backups

**Runtipi's backups don't include your Rex data.** It is in Docker volumes instead of the app data folder, because Runtipi makes app data writable by everyone and the home folder holds your agent sign-ins. Assume that uninstalling the app deletes the volumes. A working restore needs both:

| Volume | Holds |
|---|---|
| `rex-homes` | Files, agent sign-ins and Rex's saved sessions |
| `rex-state` | The machine ID that Rex uses to find the saved sessions, plus downloads |

To back up, stop the app in Runtipi, then run this on the server:

```sh
(umask 077; docker run --rm -v rex-homes:/v/homes:ro -v rex-state:/v/state:ro \
  debian:13-slim tar --numeric-owner -czf - -C /v . > rex-backup.tar.gz)
```

The file contains your agent sign-ins, so store it like a password.

To restore, first make sure that Rex isn't installed and that `docker volume ls` shows neither volume. Restore the file, then install the app:

```sh
docker run --rm -i -v rex-homes:/v/homes -v rex-state:/v/state \
  debian:13-slim tar --numeric-owner -xpzf - -C /v < rex-backup.tar.gz
```

Keep `--numeric-owner`: the app recognises the account by the numeric owner of its home.
