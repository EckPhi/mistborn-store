# Maintaining the AI Workspace image

Read `docs/ai-workspace/decisions.md` and `security.md` first. The image, the app in `apps/ai-workspace` and the tests in `tests/ai-workspace` belong together.

## Layout

- `Dockerfile`, `VERSION`: the image. Raise `VERSION` for changes users notice.
- `catalog.json`: every agent, its command, sign-in and licence, and the Rex release.
- `agents/<name>`, `tools`: one lockfile each. npm packages for both architectures, never with install scripts.
- `rootfs/usr/local/lib/ai-workspace`: `init.py` is the entrypoint and the only code that runs as root. `firewall.py` and `confinement.py` are its rules. `cli.py` is the `ai-workspace` command, with `mcp.py` and `backup.py`. `common.py` holds paths and the session environment.

## Rules

- Never put credentials into the image, logs, process arguments or the session environment. `session_env` is a fixed list on purpose.
- Never touch subscription sign-ins: no reading, converting or proxying. Agents run unmodified.
- Claude Code and Rex stay out of the image, and out of its name and logo.
- No new root process, capability, host mount or open port without an entry in `security.md`.
- No service of our own where an existing tool does the job.
- A new setting needs the same default in `config.json` and `docker-compose.yml`; a test compares them.

## Change and test

```sh
docker build -t aiw:test images/ai-workspace
docker run --rm -v "$PWD/tests/ai-workspace:/tests:ro" --entrypoint python3 aiw:test -B /tests/test_units.py
python3 tests/ai-workspace/container_test.py aiw:test     # needs age and ssh
bun scripts/erp-images.ts update ai-workspace             # after any change in this folder
bun test && bun run lint:ci
```

The image tag ends with a hash of this folder, Markdown files excepted. CI publishes the image from the pull request, so it exists before the merge.

## Updates

Renovate opens one pull request a week for the npm agents, mise and the base images. Read the changelogs, and check in `validation.md` what the tests do not cover. By hand:

- Vibe: change `agents/vibe/requirements.in`, then run the command at the top of `requirements.txt` in that folder. uv: the same in `tools`.
- Herdr Core: version and both checksums in the `Dockerfile`, from the release manifest.
- Rex: `url`, `version` and `sha256` in `catalog.json`. See the Rex paragraph in the root `AGENTS.md`.
- HAPI follows the agents closely. Update them together and look at its supported versions.

## Traps

- Docker's default seccomp and AppArmor profiles break the agents' sandboxes, and a fresh `/proc` cannot be mounted inside them.
- Root has no `DAC_OVERRIDE` here: it cannot read the home folder of `dev`.
- `hapi runner start-sync --help` starts a runner.
- HAPI prints a token it generated itself, so `cli.py` writes ours before the hub starts.
- Runtipi makes app data world-writable, so keep live data in the named volumes.
