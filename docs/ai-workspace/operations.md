# Operate

`ai-workspace` runs inside the workspace, in `ssh ai`. `ai-workspace --help` lists everything.

| Command | What it does |
|---|---|
| `ai-workspace status` | Services, agents, sign-ins, memory and disk |
| `ai-workspace doctor` | Checks isolation, sandboxing, services and MCP. Hides secrets, so you can share the output |
| `ai-workspace agents list --check` | Installed and latest versions |
| `ai-workspace sessions list` | Running sessions of Herdr, Rex and HAPI |

Logs are in Runtipi. Services restart by themselves; restart the app to apply settings.

## Backup and restore

Once a day, and with `ai-workspace backup`, the workspace writes an archive of the home folder, sign-ins and projects included, to `backups/` in the app's data folder. Runtipi's own backup picks it up from there. It keeps the last two. Folders that can be rebuilt, such as `node_modules` and caches, are left out. So are agents you installed yourself: install them again after a restore on a new server.

The archive is encrypted with [age](https://age-encryption.org) to your SSH public keys. Neither the server nor an agent can open it, and nobody can without one of your private keys.

Copy archives off the server regularly. To write one straight to your computer:

```sh
ssh ai ai-workspace backup --stdout > workspace.tar.gz.age
```

To restore, on your computer:

```sh
age -d -i ~/.ssh/id_ed25519 workspace.tar.gz.age | ssh ai ai-workspace restore
```

Then restart the app. Restoring replaces files that are in the archive and keeps the others. A folder that stands where the archive has a file is renamed to `NAME.before-restore-...`. The SSH host key is not in the archive, so a new server shows a new fingerprint.

**Uninstalling or resetting the app in Runtipi deletes everything**: projects, sign-ins and sessions. Download a backup first. Updating and stopping keep everything.

## Update

Agents, toolchains and services change only with the image, which changes only when you update the app in Runtipi. Your data stays, and running sessions end. Runtipi has no way back to an older version, so take a backup first.

To try another version of an agent before that, set **Agent versions** to *I may install others*:

```sh
ai-workspace agents update codex --version 0.181.0
ai-workspace agents update codex --reset            # back to the app's version
ai-workspace agents install NAME NPM-PACKAGE        # an agent the app does not have
```

It runs no install scripts. An app update that brings the same or a newer version replaces yours.

## MCP servers

All agents share one list, `~/.config/ai-workspace/shared/mcp.json`:

```json
{
  "servers": {
    "docs": {
      "command": ["npx", "-y", "some-mcp-server@1.2.3"],
      "env": { "DOCS_TOKEN": "${DOCS_TOKEN}" },
      "paths": ["~/projects/website"],
      "agents": ["claude", "codex"]
    },
    "issues": {
      "url": "https://mcp.example.com/mcp",
      "headers": { "Authorization": "Bearer ${ISSUES_TOKEN}" },
      "agents": ["claude"]
    }
  }
}
```

Secrets go into `~/.config/ai-workspace/secrets.env` as `DOCS_TOKEN=...`. Then run `ai-workspace mcp sync`.

- A server reaches only the agents it names.
- A local server starts in a sandbox with an empty home folder. It gets only its own variables and the folders in `paths`, read-only unless you add `:rw`. It does have internet access, and it reaches the workspace's own local services ([what that means](security.md#what-this-protects)). `"sandbox": false` turns that off for one server.
- A remote server's token is written into the configuration of the agents it names, because they make the connection.
- Servers you add with an agent's own command stay as they are.

## Share skills and the MCP list with other machines

`ai-workspace sync git@github.com:you/ai-config.git` commits `~/.config/ai-workspace/shared` and merges both ways. Skills in `shared/skills` are visible to Claude Code and the agents that read `~/.agents/skills`. It refuses to commit what looks like a credential. Whoever can write to that repository can run commands in the workspace, so keep it private.

## Troubleshooting

**`doctor` says agents cannot sandbox their commands.** The server restricts user namespaces. On Ubuntu, follow step 1 of the [installation](install.md). On other systems, check `sysctl kernel.unprivileged_userns_clone user.max_user_namespaces`.

**`Permission denied (publickey)`.** The app's logs say when a setting holds no valid key. Security keys and ECDSA keys sign you in, but backups need an Ed25519 or RSA key too.

**Connection refused on port 2222.** Check `tailscale serve status` on the server, and that the app is running.

**An agent reports "command not found".** It is not in the **Agents** setting, or its download failed. Claude Code and Rex need the npm registry and superlogical.com on the first start. The logs name the reason; restart the app to try again.

**An agent cannot reach a service at home or in Docker.** That is intended. Add the one address and port to **Private addresses to allow**.

**The app stops at the start with "not an address".** One of the outbound settings is wrong. The workspace does not start without its rules.

**An agent reports a wrong MCP list, or Git has no name.** Something in the home folder could not be prepared at the start. The logs name it. SSH starts anyway, so you can repair it and restart the app.

**HAPI shows no machine.** Its runner needs some seconds after a start. Then look for `hapi-runner` in the logs.

**Out of memory.** `ai-workspace status` shows the use. Raise the memory limit, or end sessions you no longer need.
