# What was tested, and what was not

State of 2027-01-01, image 0.1.0. No real account was used in any test.

## Automated, in CI on every change

`tests/ai-workspace/container_test.py` starts the image with the app's own Compose file on amd64 and arm64, and checks from the outside:

- no privileges, host folders or Docker socket; limits apply; ports on the loopback address only
- host key, service settings and container environment unreadable for agents; no way to root, the firewall or io_uring
- a service on the host is reachable from another container and not from the workspace; the internet is
- a stranger's key, passwords, root and remote forwarding are refused; HAPI refuses requests without its token
- every enabled agent and toolchain starts; Codex's sandbox contains commands; Claude Code and Codex refuse API keys
- the Herdr and Rex command-line clients start sessions over SSH, and a terminal keeps running without a client; HAPI starts a Codex session
- an MCP list reaches Claude Code, Codex and OpenCode, and a local server sees neither sign-ins nor other secrets
- configuration sync, encrypted backup, and restore
- damaged files and planted programs in the home folder neither stop the start nor run outside the filter
- replacing the container keeps (made-up) sign-ins, projects, Git settings and host key; settings take effect; agents can be added and removed
- no secret in the logs

`tests/ai-workspace/test_units.py` covers settings, outbound rules, MCP files, archives and redaction. `__tests__/ai-workspace.test.ts` covers the store files. CI also scans the image for secrets and known vulnerabilities.

## Checked by reading, not by running

- **Runtipi**: its source of December 2026 shows that it accepts this Compose file, adds no route, keeps named volumes on update, and deletes them on uninstall.
- **Providers' terms** and sign-in steps: their documentation.

## Not verified

- Installing, updating and backing up through a real Runtipi.
- Every real sign-in, and that a subscription is charged as expected.
- The Herdr and Rex desktop apps, Sheprd, HAPI on a phone, and Tailscale with the access rules in the guide.
- The MCP files of Vibe, Pi, Oh My Pi and Gemini: written in the documented format, not loaded by the agent in a test.
- Sessions that stay open for days, and large projects.
- Servers other than Docker on Ubuntu 24.04; rootless Docker.
- That the telemetry switches stop all telemetry.

To finish the list, install the app, run `ai-workspace doctor`, sign in to Claude Code and Codex, start an agent from each client, disconnect, and look again an hour later.
