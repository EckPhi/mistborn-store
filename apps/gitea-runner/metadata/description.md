# Gitea Runner

A separate, headless Gitea Actions runner for an existing Gitea instance. Install,
update, restart and inspect logs independently of the Gitea app. Requires Runtipi
4.10.1 or later and a Linux Docker host supporting privileged Docker-in-Docker.

## Architecture and storage

- Official `gitea/runner:6.2.0` runs the worker. Official `docker:28.5.2-dind`
  supplies its own Docker daemon, gated by `docker info` health checks.
- The daemon listens **only** on a Unix socket shared between these two services.
  The host Docker socket is never mounted. No host ports, internal UI port,
  Traefik route or Docker TCP listener is configured. The required metadata port
  is unused. Runtipi joins the main worker to its main network; the sidecar and
  worker also share the app's private network. Nested jobs have their own DinD
  networks and do not inherit Runtipi service-name DNS.
- `${APP_DATA_DIR}/runner/.runner` stores the persistent runner identity and its
  authentication credential. Startup registers only if this file is absent or
  empty, then starts the daemon. Restarts and image upgrades reuse it.
- `${APP_DATA_DIR}/runner/config.yaml` is regenerated on startup. It disables the
  Actions cache server, permits one job at a time, and prevents automatically
  mounting the DinD socket into jobs (`container.docker_host: "-"`). Job containers
  are unprivileged and arbitrary workflow volume mounts are disabled.
- `${APP_DATA_DIR}/docker` persists `/var/lib/docker`: downloaded images, layers,
  volumes and Docker state survive restarts and upgrades. The socket directory
  `${APP_DATA_DIR}/docker-socket` contains transient runtime files, not credentials.
  Stop the whole runner app before making a consistent backup. Back up `runner/`
  securely; Docker storage can instead be rebuilt by pulling images again.
  Uninstalling with data deletion removes registration and Docker storage.

## Security

The **DinD sidecar requires `privileged: true`** for its nested daemon. This is
rootful DinD: it removes routine access to the host's Docker API but is not a VM
or a security boundary against hostile workflows. Privileged containers have
broad kernel/device access; a compromise can affect the host, Gitea and other
Runtipi apps. Only run trusted repositories and reviewed workflows. Do not give
untrusted contributors unrestricted workflow execution. For stronger isolation,
put runners on a dedicated host or VM. This app does not enable Docker builds
inside jobs by exposing a daemon socket to them.

The registration field is masked in the UI, but Runtipi stores installation
settings and Docker retains container environment metadata. Limit access to
Runtipi, the host, Docker and backups. Registration stdout/stderr is discarded
rather than logged (including failure output); the token is read from the
environment rather than a command argument and unset before the worker daemon
starts. Never enable shell tracing, print environment variables, publish Docker
inspect output, or commit a filled-in environment file. `.runner` contains a
separate, equally sensitive runner credential; never print or commit it either.
Workflow secrets belong in Gitea Actions secrets, not these installation fields.

## Install with a repository-scoped token

1. In Gitea, enable Actions globally if needed and enable **Repository Actions**
   under the target repository's **Settings**. Use an account with repository
   administration rights.
2. Open **Settings → Actions → Runners → Create new Runner** (wording varies by
   Gitea version), at `https://git.example.com/OWNER/REPO/settings/actions/runners`.
   Copy the **registration token** shown there. Use this repository page, not
   organization or instance administration, to restrict registration to the repo.
   This is not a personal access token or a workflow secret.
3. Install **Gitea Runner** in Runtipi. Enter the Gitea **instance root URL**,
   not the repository URL, and paste the token into the masked field. Choose a
   unique runner name. Keep the default labels for the smoke workflow below.
4. Use a URL reachable from **both the worker and nested job containers**:
   usually the existing Gitea HTTPS domain or the server's LAN address and Gitea's
   published port. Do not use `localhost`, `127.0.0.1`, or a Compose service name
   such as `gitea`. The existing Gitea `ROOT_URL`/clone URL must also be reachable
   from jobs. No changes to the Gitea Compose app or shared socket are needed.
5. Wait for `Runner registered successfully.` in the worker's Runtipi logs and
   an **Idle/Online** runner with label `ubuntu-latest` on the repository page.
6. Clear the registration-token installation field and save/recreate the app.
   Reset the repository registration token in Gitea to invalidate the old value.
   This does not revoke the already registered runner's credential. Subsequent
   restarts need no registration token. The optional field supports this cleanup;
   a valid token is required when no registration file exists.

Use a trusted HTTPS certificate. For a private CA, configure trust in the worker
and job image on the server; do not disable certificate checks. DNS must resolve
inside Docker and permit access back to the host's Gitea endpoint (including
hairpin routing where applicable). Outbound access is needed to GHCR, GitHub,
Node.js downloads and Python release downloads, or equivalent configured mirrors.

## Ubuntu labels and Python workflow

The default label is `ubuntu-latest:docker://ghcr.io/catthehacker/ubuntu:act-22.04`
**pinned to the multi-architecture digest in the installation field**. It maps
`runs-on: ubuntu-latest` to Ubuntu 22.04, rather than following GitHub's changing
Ubuntu version. This third-party job image supplies Git, CA certificates, Node.js,
archive tools, Python tooling and a writable `/opt/hostedtoolcache` for
`actions/checkout@v4` and `actions/setup-python@v5`. The official Gitea worker image
is separate from this job image. `setup-python` downloads the requested Python
version if it is absent; the job image is not the full GitHub-hosted tool suite.
A plain `ubuntu` image lacks the required tools, and a Node-only image is not a
substitute for the Ubuntu environment expected by Python distributions.

Create `.gitea/workflows/runner-smoke.yml` in the registered repository:

```yaml
name: Runner smoke test
on: [push, workflow_dispatch]
jobs:
  python:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Check tools and checkout
        run: |
          git rev-parse --is-inside-work-tree
          node --version
          python --version
          python -m pip --version
          python -c "import ssl, sqlite3; print('Python ready')"
```

Ensure Gitea's `DEFAULT_ACTIONS_URL` resolves unqualified `actions/*` to GitHub,
or use fully qualified action URLs for a configured mirror. Prefer reviewed
commit SHA action pins in production. Successful checkout and Python setup in
this workflow are the end-to-end deployment acceptance check, on either amd64 or
arm64. Monitor disk usage: downloaded job images and Docker volumes persist;
Python installations in temporary job containers are not a persistent tool cache.
`actions/cache` and `setup-python`'s optional dependency `cache:` feature are not
configured by this app.

Runner name, instance URL and labels are saved at registration. Editing their
installation fields alone does not replace an existing identity. To change these settings, use deliberate re-registration: stop the app,
remove the old runner from the repository's runner list, securely move/delete
`runner/.runner`, set the new fields and a current registration token, then start
and perform token cleanup again. Keep Docker storage. Do not delete `.runner`
as a routine restart or connectivity fix.

## Connectivity, restart checks and troubleshooting

Use Runtipi's per-service logs: `docker` for daemon/health problems and
`gitea-runner` for registration and polling. No UI/Open button is expected.
For server diagnostics, identify the two containers with `docker ps` and their
Compose service labels. Set `RUNNER_CONTAINER` and `DIND_CONTAINER` to those
container names. These commands do not display credentials:

```sh
# Confirm the worker can reach the same URL supplied at installation:
docker exec "$RUNNER_CONTAINER" sh -c 'wget -qO- "$GITEA_INSTANCE_URL/api/v1/version"'
# Confirm the nested daemon is healthy and inspect its retained image storage:
docker exec "$DIND_CONTAINER" docker info
docker exec "$DIND_CONTAINER" docker image ls
docker exec "$DIND_CONTAINER" docker system df
```

- **Registration fails:** output is intentionally suppressed to protect tokens.
  Check the instance root URL, DNS/TLS, HTTP connectivity, repository Actions
  setting, repository-admin permissions, token scope/validity and label syntax.
  A blank token works only after registration. Fix settings and restart; Runtipi
  also retries failed startup via its restart policy. Never run registration with
  shell tracing or publish its raw output.
- **Runner online, checkout fails:** test the Gitea clone URL from a nested job,
  not just the worker. A Runtipi network service name cannot resolve in DinD.
  Check the server's `ROOT_URL`, DNS, firewall/hairpin routing and trusted CA.
- **Job queued:** confirm the runner is registered to this repository and its
  label list contains `ubuntu-latest`; review workflow `runs-on` spelling.
- **Node missing / Python setup fails:** restore the supplied job-image mapping,
  confirm registry/download connectivity and a supported Python version for the
  host architecture. Check disk space and tool-cache write permissions.
- **DinD unhealthy / socket unavailable:** check privileged containers are allowed,
  kernel/cgroup and iptables support, available disk space and filesystem support
  for nested Docker. Never solve this by mounting the host socket. The worker
  waits for DinD health before starting. Docker API errors after a manual sidecar
  restart may require restarting the worker too.
- **Verify restart/upgrade persistence:** record the runner ID from Gitea's runner
  page and a job-image ID from `docker image ls`. Restart the entire app in
  Runtipi, rerun the smoke workflow, and verify the same runner ID, no duplicate
  runner and the same retained image ID. Repeat after an app image update.
- **Storage maintenance:** stop accepting jobs before pruning unused Docker
  images via `docker exec "$DIND_CONTAINER" docker image prune`. Do not delete
  the data directory or prune volumes blindly. Drain active jobs before upgrades;
  the worker gets 30 seconds to finish on shutdown, not an unlimited drain window.

## References and version verification

- [Official Gitea Actions quick start](https://docs.gitea.com/usage/actions/quickstart/):
  repository token scope, instance URL reachability, repository Actions and workflows.
- [Official runner documentation](https://docs.gitea.com/runner/1/): persistent
  registration, Docker execution and label-to-image mapping.
- [Pinned runner startup source](https://gitea.com/gitea/runner/src/tag/v6.2.0/scripts/run.sh),
  [registration source](https://gitea.com/gitea/runner/src/tag/v6.2.0/internal/app/cmd/register.go)
  and [configuration reference](https://gitea.com/gitea/runner/src/tag/v6.2.0/internal/pkg/config/config.example.yaml):
  checked for environment token input, registration reuse and `docker_host: "-"`.
- [Job image source and supported images](https://github.com/catthehacker/docker_images),
  [Python action requirements](https://github.com/actions/setup-python/tree/v5),
  [Docker privileged mode](https://docs.docker.com/engine/containers/run/#runtime-privilege-and-linux-capabilities).

Runner `6.2.0` and Docker `28.5.2-dind` were verified in Docker Hub's registry,
including amd64 and arm64 manifests. The job image's GHCR manifest index was
resolved to digest `sha256:210160412b02da0487974bac136ee66d2d31ab93d7cb0d50be2d476a45b7f67c`
for the same architectures. Docker 28 is pinned deliberately; test daemon
upgrades against existing Docker data before changing its major version. Job
image digest changes require updating the labels/default and the store update
counter; existing registered runners also need their labels updated as above.
