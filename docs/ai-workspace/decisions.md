# Decisions, plan and roadmap

Written on 2027-01-01. Versions and terms were checked on that day.

## Why this exists

In December 2026, the Claude Desktop app was found to scan devices for some accounts. Claude Code in the terminal was not part of it, and the code is gone from newer desktop versions ([MacRumors](https://www.macrumors.com/2026/12/29/anthropic-removes-claude-spyware/)). The lesson is wider than one vendor: an agent on your computer can read what you can read. Moving agents to a container on a server limits them to what you put there, and keeps the subscriptions.

## Architecture

```
your devices ── Tailscale ──► server (127.0.0.1) ──► container
  ssh, hc, Sheprd, rex ─────── port 8110 ───────────► sshd ─► Herdr Core, Rex Server, shells
  browser, phone ───────────── port 8111 ───────────► HAPI hub ─► HAPI runner
                                                        │
                                          agents, toolchains, ~/projects (user "dev")
                                                        │
                                          outbound rules ─► internet only
```

| Decision | Reason | Alternative not taken |
|---|---|---|
| One container, one user for all agents | It was asked for, and the interfaces need the same projects and sign-ins | A container per agent: see the roadmap |
| Agents use their own sign-in, in their own binary | Anthropic allows subscriptions only in its unmodified Claude Code, and not in other agents ([terms](https://code.claude.com/docs/en/legal-and-compliance)) | LiteLLM and other proxies: need API keys, or break the terms |
| Herdr Core is the recommended interface; Rex and HAPI can be switched off | Herdr Core is open source, needs no port, and works over SSH | A terminal service of our own |
| Herdr and Rex through SSH | One encrypted, key-only entrance. Rex's own network listener has no sign-in, so it stays off | Separate ports for each |
| HAPI as the only web interface | It has a token sign-in and supports Claude Code, Codex, OpenCode and Pi | A web terminal |
| Tailscale on the host, ports on 127.0.0.1 | The container needs no tunnel device and no Tailscale identity that an agent could use | Tailscale in the container |
| Claude Code and Rex are downloaded on the first start, with a pinned checksum | Both are proprietary, and we found no permission to redistribute them | Including them in the image |
| Named volumes, with encrypted archives in the app's data folder | Runtipi makes that folder writable by everyone; sshd and agents refuse such files, and plain sign-ins would end up in Runtipi's backups | Bind mounts |
| Own system call filter in place of Docker's | Docker's blocks the sandboxes that Codex and Claude Code put around commands. Ours allows those, and refuses nearly everything else that Docker's does | Turning the agents' sandboxes off |
| supervisord | Small, packaged by Debian, needs no systemd | s6, systemd |

## Where this differs from the proposal

- **Gemini CLI is included but off.** Google ended personal subscriptions in it on 2026-06-18, so it needs a paid API key. Its successor, Antigravity CLI, is proprietary and not included.
- **Sessions are not shared between interfaces.** A session started in Herdr does not appear in Rex or HAPI, and the other way round. None of them offers that. Projects, sign-ins and agents are shared.
- **HAPI does not run Gemini, Vibe or Oh My Pi.** Use those over SSH, Herdr or Rex.
- **Rootless Docker is untested**, because Runtipi does not document it.

## Plan

1. Research and decisions: done.
2. Image with SSH, Herdr Core and the agents; Runtipi app: done.
3. Rex, HAPI, MCP, backup and the management command: done.
4. Tests in CI on amd64 and arm64, scan, publication: done.
5. Installation on the real server, real sign-ins, real devices: open, see [validation](validation.md).

## Roadmap: isolating agents from each other

Today every agent runs as `dev`, so each can read the others' sign-ins. In order of effort:

1. **One install per trust level.** Docker needs other volume names and ports for that, so the app would need a second ID in the store.
2. **One Linux user per agent** in the same container, with a shared group for projects. Keeps one entrance, and separates sign-ins. Herdr, Rex and HAPI would each need an instance per user.
3. **One container per agent**, each with its own sign-in volume, outbound list and only the projects it needs, behind one SSH entrance. The strongest, and the most to maintain.

Also open: an outbound list by host name for each agent, which needs a filtering proxy.
