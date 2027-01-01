# Install, connect and sign in

## 1. Prepare the server

Runtipi 4.10.1 or later, 8 GB of memory and about 15 GB of free disk space. The image takes about 6 GB.

**Ubuntu 24.04 and later** restrict the kernel feature that Codex, Claude Code and sandboxed MCP servers use to contain their commands. Allow it for the sandbox program only:

```sh
sudo apt install apparmor-profiles
sudo cp /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict
```

Install [Tailscale](https://tailscale.com/download) on the server itself and on your devices.

## 2. Install the app

Add this store to Runtipi and install **AI Workspace**. Two settings matter:

- **SSH public keys**: one Ed25519 key for each device, separated by commas. If you have none, run `ssh-keygen -t ed25519` on the device and paste `~/.ssh/id_ed25519.pub`. Keep a copy of at least one private key somewhere safe: backups open only with it.
- **Public addresses to block**: the server's own public addresses. Otherwise agents can reach other apps on the server the way any stranger can.

The first start downloads Claude Code and Rex, which takes a minute or two.

## 3. Publish it to your tailnet

The app listens on the server's loopback address only. On the server:

```sh
sudo tailscale serve --bg --tcp 2222 tcp://localhost:8110
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8111   # HAPI
```

Use `serve`, never `funnel`, which would open it to the internet.

Then let your devices reach the server and not the other way round. Tag the server `tag:ai-host`, and replace the default rule in the [access controls](https://login.tailscale.com/admin/acls) that allows everything:

```json
{
  "tagOwners": { "tag:ai-host": ["autogroup:admin"] },
  "grants": [
    { "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["*"] },
    { "src": ["autogroup:member"], "dst": ["tag:ai-host"], "ip": ["tcp:22", "tcp:2222", "tcp:8443"] }
  ]
}
```

No rule names `tag:ai-host` as a source, so nothing on the server can open a connection to your devices. Add back the rules your other machines need.

## 4. Connect

Add this to `~/.ssh/config` on your computer, with the server's Tailscale name:

```
Host ai
  HostName server.your-tailnet.ts.net
  Port 2222
  User dev
  ForwardAgent no
```

Run `ssh ai`. The first time, compare the fingerprint with the line `SSH host key` in the app's logs in Runtipi. Then run `ai-workspace doctor`, which checks the isolation and every service.

| Client | How |
|---|---|
| Herdr (`hc`) | `hc machine add ai --name ai`, then `hc run --on ai claude`, and `hc` to pick a terminal |
| Sheprd, Herdr app | Add a machine over SSH with the host `ai`. It uses the Herdr Core that runs in the workspace |
| Rex | `rex -S ssh://ai new work`, then `rex -S ssh://ai ls`; in the app, add a remote host with the address `ssh://ai` |
| HAPI | Open `https://server.your-tailnet.ts.net:8443` and enter the **HAPI access token** from the app's settings. Put the same address into **HAPI address** |
| Anything else | `ssh ai`, and `tmux` to keep a session |

Terminals and agents keep running when you disconnect. They end when the app restarts.

## 5. Sign in to the agents

Nothing signs in by itself. In `ssh ai`:

| Agent | Command | How it works without a browser on the server |
|---|---|---|
| Claude Code | `ai-workspace agents login claude` | Opens a link for your browser; paste the code back |
| Codex | `ai-workspace agents login codex` | Shows a code for your browser. Switch on device code sign-in in ChatGPT's security settings first |
| OpenCode | `ai-workspace agents login opencode` | Choose the provider |
| Mistral Vibe | `ai-workspace agents login vibe` | Press `d` for a device code |
| Pi, Oh My Pi | `pi` or `omp`, then `/login` | Open the link, then paste the address your browser ends at |
| Gemini CLI | `gemini` | Off by default; needs a paid API key or a Code Assist licence |

Use your **Claude subscription only in Claude Code**. Anthropic does not allow it in OpenCode, Pi or Oh My Pi. ChatGPT plans work in Codex, and in Pi through its own sign-in.

Claude Code and Codex refuse API keys unless you switch on **Allow API billing**. The other agents use whichever provider you choose in them.

If Codex's device code is not available to you, run `ssh -L 1455:localhost:1455 ai` and then `codex login`.

`ai-workspace agents list` shows who is signed in.

## 6. Projects and Git

Projects belong in `~/projects`. Give the workspace its own Git access rather than yours:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519
cat ~/.ssh/id_ed25519.pub   # add as a deploy key of the repositories it may use
```

Agents can use every credential in the workspace, so prefer deploy keys and short-lived, fine-grained tokens, and protect your main branches.
