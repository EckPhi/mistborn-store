# Security and threat model

## What this protects

Agents run commands that a model chose, often after reading text that somebody else wrote. So every agent counts as untrusted, and so does its vendor's software.

| Threat | What stops it | What remains |
|---|---|---|
| An agent reads your computer | It is not there. Only the workspace's own files exist for it | What you copy or clone into the workspace |
| An agent takes over the server | Unprivileged user, no capabilities, `no-new-privileges`, read-only system, system call filter, no Docker socket, no host folder except one for encrypted archives | A hole in the Linux kernel. Keep the server updated; use a server without other important apps |
| An agent reaches your home network, other apps or your Tailscale devices | Outbound rules refuse private, Tailscale and cloud metadata addresses. They are set before anything starts, and the right to change them is given up | The server's public addresses, unless you enter them in the settings; your own exceptions |
| A stranger gets in | Ports only on the loopback address, Tailscale in front, SSH with keys only, HAPI with a long random token | A stolen device. Remove its key from the settings and it from your tailnet |
| An agent goes back through your connection | Agent forwarding, X11, remote forwarding and tunnels are refused | |
| An MCP server steals sign-ins | Sandbox with an empty home folder, and only the variables it names | It can send out the folders you give it. It shares the container's network, so it reaches services on the workspace's own loopback address. HAPI's runner listens there without a sign-in and can start an agent: switch HAPI off if you run local servers you do not trust |
| You pay for API use by accident | Claude Code and Codex refuse API keys by a policy file that agents cannot change | Agents other than those two; a base URL you configure yourself |
| A hijacked package | Exact versions and checksums, no install scripts, updates only after review and four days | A release that was bad when we pinned it |
| Backups leak | Encrypted to your SSH keys before they leave the workspace | Losing every private key means losing the backups |

## What it does not protect

- **Agents from each other.** All run as one user, so one agent can read the sign-ins and projects of the others. See the [roadmap](decisions.md#roadmap-isolating-agents-from-each-other).
- **Your code from the providers.** Prompts, files that an agent reads, and some details of the workspace go to the provider. That is how the agents work. Claude Code also sends a device ID with its requests. Here it describes the container, not your computer.
- **Data from being sent out.** Agents have internet access. *Only SSH, HTTP and HTTPS* narrows the ports, not the destinations.
- **Repositories.** An agent can push wherever its credentials allow.

## Telemetry

Switched off through the vendors' own settings: Claude Code (`DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`), Codex (analytics and feedback), Vibe, and update checks. `DO_NOT_TRACK` covers tools that honour it. We rely on the vendors here and did not analyse the traffic.

## Docker settings that look wrong

- **`seccomp=unconfined`.** Docker's filter forbids the sandboxes of Codex and Claude Code, and Runtipi cannot ship a custom profile. The entrypoint installs its own before it starts anything. It allows namespaces and mounts, which matter only inside a sandbox, and refuses kernel modules, BPF, io_uring, keyrings, performance events and the firewall interface. `ai-workspace doctor` checks that it is active. A shell opened with `docker exec` does not have it. The health check and the `ai-workspace` command do: started as root, they install the filter and clear the environment before they become `dev`.
- **`apparmor=unconfined`.** Docker's AppArmor profile forbids mounts, which the sandboxes need as well.
- **`NET_ADMIN` and `SETPCAP`.** The entrypoint uses them for the outbound rules and gives both up for good. The other six belong to sshd and the supervisor, the only processes that run as root.

## Where secrets are

| Secret | Place | In backups |
|---|---|---|
| Agent sign-ins | Volume `ai-workspace-home`, readable by `dev` only | Encrypted |
| Project files | Volume `ai-workspace-projects` | Encrypted |
| MCP secrets | `~/.config/ai-workspace/secrets.env` | Encrypted |
| SSH host key, machine ID | Volume `ai-workspace-system`; the key is readable by root only | No |
| HAPI token | Runtipi's settings, and HAPI's own file in the home volume | With Runtipi's settings |

## If something looks wrong

1. Stop the app in Runtipi. That ends every session and connection.
2. Revoke access at the providers: [claude.ai](https://claude.ai/settings) and ChatGPT's security settings, and the deploy keys and tokens you gave the workspace.
3. Change the HAPI token, and remove the SSH keys of devices you no longer trust.
4. Reset the app, and restore projects from a backup that is older than the problem. Sign in again rather than restoring sign-ins.
