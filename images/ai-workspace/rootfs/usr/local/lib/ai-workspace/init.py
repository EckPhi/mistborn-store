"""Container entrypoint. Runs as root, prepares /run, gives up privileges, and becomes supervisord."""

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import common  # noqa: E402
import confinement  # noqa: E402
import firewall  # noqa: E402

KEY = re.compile(
    r"(?:ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)|sk-ssh-ed25519@openssh\.com|sk-ecdsa-sha2-nistp256@openssh\.com)"
    r"\s+[A-Za-z0-9+/]+={0,3}"
)


def log(message):
    print(f"ai-workspace: {message}", flush=True)


def ssh_keys(text):
    """Public keys from a one-line setting. Options such as command="..." are not accepted."""
    keys = []
    for match in KEY.findall(text):
        key = " ".join(match.split())
        # A key that was cut off or mixed up while pasting must not take the others with it.
        if subprocess.run(["/usr/bin/ssh-keygen", "-lf", "-"], input=key, text=True, capture_output=True).returncode != 0:
            log(f"ignoring a damaged SSH public key: {key[:24]}...{key[-8:]}")
        elif key not in keys:
            keys.append(key)
    return keys


def as_dev(arguments, env, **options):
    # subprocess searches the PATH in env, which starts with folders of dev. As root, only absolute paths.
    return subprocess.run(
        ["/usr/bin/setpriv", f"--reuid={common.USER}", f"--regid={common.USER}", "--init-groups", "--inh-caps=-all", *arguments],
        env=env, **options,
    )


def chosen_agents(text):
    names = [name for name in re.split(r"[\s,]+", text.strip().lower()) if name]
    for name in names:
        if name not in common.AGENTS:
            log(f"unknown agent in the settings: {name!r}")
    return [name for name in names if name in common.AGENTS]


def install_npm(name):
    """Installs a pinned agent that the image may not contain. Integrity hashes come from the lockfile."""
    version = common.pinned_version(name)
    target = common.STATE / "agents" / name / version
    if not (target / ".complete").exists():
        log(f"downloading {common.AGENTS[name]['name']} {version} from the npm registry")
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        for file in ("package.json", "package-lock.json"):
            shutil.copy(common.IMAGE / "agents" / name / file, target / file)
        env = {**os.environ, "HOME": "/tmp/aiw-npm", "NPM_CONFIG_CACHE": "/tmp/aiw-npm"}
        subprocess.run(
            ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error"], cwd=target, env=env, check=True,
            stdout=subprocess.DEVNULL,
        )
        shutil.rmtree("/tmp/aiw-npm", ignore_errors=True)
        for extra in target.glob("node_modules/@*/*-musl"):
            shutil.rmtree(extra)
        (target / ".complete").touch()
    for old in target.parent.iterdir():
        if old != target:
            shutil.rmtree(old, ignore_errors=True)
    return target


def install_rex():
    rex = common.CATALOG["rex"]
    want = rex["sha256"][common.ARCH_NAMES["debarch"]]
    folder = common.STATE / "rex" / f"{rex['version']}-{want[:12]}"
    if not (folder / "rex").exists():
        log(f"downloading Rex {rex['version']} from Superlogical")
        shutil.rmtree(common.STATE / "rex", ignore_errors=True)
        folder.mkdir(parents=True)
        archive = folder / "rex.tar.gz"
        request = urllib.request.Request(rex["url"].format(**common.ARCH_NAMES), headers={"User-Agent": "ai-workspace"})
        with urllib.request.urlopen(request, timeout=60) as response, open(archive, "wb") as file:
            shutil.copyfileobj(response, file)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != want:
            archive.unlink()
            raise RuntimeError("the Rex download does not match its pinned checksum")
        with tarfile.open(archive) as tar, open(folder / "rex.new", "wb") as file:
            shutil.copyfileobj(tar.extractfile("rex"), file)
        archive.unlink()
        os.chmod(folder / "rex.new", 0o755)
        os.replace(folder / "rex.new", folder / "rex")
    return folder / "rex"


def link_agents(names, want_rex, want_hapi):
    """Only enabled agents get a command. Returns the ones that are ready."""
    ready = []
    for name in [*names, *(["hapi"] if want_hapi else [])]:
        try:
            bundled = common.CATALOG["agents"][name]["bundled"]
            directory = common.IMAGE / "agents" / name if bundled else install_npm(name)
            common.write(common.RUN_BIN / name, common.launcher(name, directory), 0o755)
            ready.append(name)
        except Exception as error:  # One agent must not keep the others from starting.
            log(f"{name} is not available: {error}")
    if want_rex:
        try:
            common.write(common.RUN_BIN / "rex", f'#!/bin/sh\nexec {install_rex()} "$@"\n', 0o755)
            ready.append("rex")
        except Exception as error:
            log(f"Rex is not available: {error}")
    return ready


def write_policy(api_billing):
    """Vendor policy files: no telemetry, and subscription sign-in only unless API billing is allowed."""
    claude = {"env": {"DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1", "DISABLE_AUTOUPDATER": "1"}}
    codex = [
        'cli_auth_credentials_store = "file"',
        "check_for_update_on_startup = false",
    ]
    if not api_billing:
        claude["forceLoginMethod"] = "claudeai"
        codex.append('forced_login_method = "chatgpt"')
    codex += ["", "[analytics]", "enabled = false", "", "[feedback]", "enabled = false", ""]
    common.write(common.RUN / "etc/claude-managed-settings.json", json.dumps(claude, indent=2) + "\n")
    common.write(common.RUN / "etc/codex.toml", "\n".join(codex))


def write_ssh(keys, env):
    keydir = common.STATE / "ssh"
    keydir.mkdir(mode=0o700, parents=True, exist_ok=True)
    host_key = keydir / "ssh_host_ed25519_key"
    if not host_key.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "ai-workspace", "-f", host_key], check=True)
    fingerprint = subprocess.run(["ssh-keygen", "-lf", f"{host_key}.pub"], capture_output=True, text=True, check=True).stdout
    log(f"SSH host key: {fingerprint.strip()}")
    common.write(common.RUN / "ssh/authorized_keys", "".join(f"{key}\n" for key in keys))
    set_env = " ".join(f'"{name}={value}"' for name, value in env.items() if name not in ("HOME", "USER", "LOGNAME", "SHELL"))
    common.write(
        common.RUN / "ssh/sshd_config",
        f"""Port 2222
HostKey {host_key}
AuthorizedKeysFile {common.RUN}/ssh/authorized_keys
AllowUsers {common.USER}
AuthenticationMethods publickey
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PermitUserEnvironment no
PermitUserRC no
UsePAM no
AllowAgentForwarding no
X11Forwarding no
PermitTunnel no
GatewayPorts no
AllowTcpForwarding local
AllowStreamLocalForwarding local
MaxAuthTries 4
MaxStartups 10:30:60
LoginGraceTime 30
ClientAliveInterval 30
ClientAliveCountMax 6
PrintMotd no
PidFile none
Subsystem sftp internal-sftp
SetEnv {set_env}
""",
        0o600,
    )


def write_shell_profile(env):
    """Login shells reset PATH, so they read the session environment again."""
    names = [name for name in env if name not in ("HOME", "USER", "LOGNAME", "SHELL")]
    text = "".join(f"export {name}='{env[name]}'\n" for name in names)
    common.write(common.RUN / "environment.sh", text)


def program(name, command, env, *, user=common.USER, stop_seconds=15, **options):
    settings = {
        "command": command,
        "user": user,
        "directory": str(common.HOME) if user == common.USER else "/",
        "autorestart": "true",
        "startsecs": 3,
        "startretries": 1000000,
        "stopwaitsecs": stop_seconds,
        "stdout_logfile": "/dev/fd/1",
        "stdout_logfile_maxbytes": 0,
        "redirect_stderr": "true",
        **options,
    }
    if env:
        settings["environment"] = ",".join(f'{key}="{value}"' for key, value in env.items()).replace("%", "%%")
    return f"[program:{name}]\n" + "".join(f"{key}={value}\n" for key, value in settings.items()) + "\n"


def write_supervisor(services, env, hapi_url):
    text = f"""[supervisord]
nodaemon=true
user=root
logfile=/dev/null
logfile_maxbytes=0
pidfile={common.RUN}/supervisord.pid
childlogdir=/tmp

[unix_http_server]
file={common.RUN}/supervisor.sock
chmod=0600

[rpcinterface:supervisor]
supervisor.rpcinterface_factory = supervisor.rpcinterface:make_main_rpcinterface

[supervisorctl]
serverurl=unix://{common.RUN}/supervisor.sock

"""
    bin = common.RUN_BIN
    if "ssh" in services:
        text += program("ssh", f"/usr/sbin/sshd -D -e -f {common.RUN}/ssh/sshd_config", None, user="root")
    if "herdr" in services:
        text += program("herdr", "/usr/local/bin/herdr-core serve", env)
    if "rex" in services:
        text += program("rex", f"{bin}/rex server run", env)
    if "hapi" in services:
        hub = {**env, "HAPI_LISTEN_HOST": "0.0.0.0", "HAPI_LISTEN_PORT": "3006"}
        if hapi_url:
            hub["HAPI_PUBLIC_URL"] = hapi_url
        text += program("hapi-hub", f"{bin}/hapi hub --no-relay", hub, priority=100)
        runner = {**env, "HAPI_RUNNER_SUPERVISED": "1"}
        text += program("hapi-runner", f"{bin}/hapi runner start-sync --workspace-root {common.PROJECTS}", runner, priority=200)
    for name in ("backup", "tools"):
        if name in services:
            extra = {"autorestart": "unexpected", "startsecs": 0} if name == "tools" else {}
            text += program(name, f"/usr/local/bin/ai-workspace internal {name}", env, **extra)
    common.write(common.RUN / "supervisord.conf", text, 0o600)


def main():
    setting = lambda name, default="": os.environ.get(name, "").strip() or default  # noqa: E731
    firewall.apply(setting("AIW_OUTBOUND", "internet"), setting("AIW_ALLOW_PRIVATE"), setting("AIW_BLOCK"))

    os.umask(0o022)
    common.RUN_BIN.mkdir(parents=True, exist_ok=True)
    Path("/run/sshd").mkdir(exist_ok=True)
    common.RUNTIME.mkdir(parents=True, exist_ok=True)
    os.chmod(common.RUNTIME, 0o700)
    os.chown(common.RUNTIME, common.UID, common.UID)
    machine_id = common.STATE / "machine-id"
    if not machine_id.exists():  # Rex finds its saved sessions by this ID.
        common.write(machine_id, secrets.token_hex(16) + "\n")
    shutil.copy(machine_id, common.RUN / "machine-id")
    if common.BACKUPS.stat().st_uid != common.UID:  # A bind mount, which Docker creates as root.
        os.chown(common.BACKUPS, common.UID, common.UID)

    shell = "/usr/bin/zsh" if setting("AIW_SHELL") == "zsh" else "/bin/bash"
    env = common.session_env(setting("TZ", "Europe/Vienna"), shell)
    updates = setting("AIW_UPDATES", "pinned")
    wanted = {name for name in ("ssh", "herdr", "rex", "hapi") if common.flag(f"AIW_{name.upper()}")}

    keys = ssh_keys(setting("AIW_SSH_KEYS"))
    if "ssh" in wanted and not keys:
        log("no valid SSH public key in the settings, so SSH, Herdr and Rex cannot be reached")
        wanted.discard("ssh")
    token = setting("AIW_HAPI_TOKEN")
    if "hapi" in wanted and (len(token) < 24 or ":" in token):
        log("HAPI needs an access token of at least 24 characters without a colon; not starting it")
        wanted.discard("hapi")

    agents = chosen_agents(setting("AIW_AGENTS", "claude,codex,opencode,vibe,pi,omp"))
    ready = link_agents(agents, "rex" in wanted, "hapi" in wanted)
    services = {name for name in wanted if name in ("ssh", "herdr") or name in ready}
    if common.flag("AIW_BACKUP") and keys:
        services.add("backup")
    tools = setting("AIW_TOOLS")
    if tools:
        services.add("tools")

    write_policy(common.flag("AIW_API_BILLING", False))
    write_ssh(keys, env)
    write_shell_profile(env)

    def write_settings():
        common.write(
            common.RUN / "settings.json",
            json.dumps({
                "agents": [name for name in agents if name in ready], "services": sorted(services), "updates": updates, "shell": Path(shell).name,
                "tools": tools.replace(",", " ").split(),
            }),
        )

    write_settings()
    # From here on, programs run as dev, so the privileges go first.
    confinement.confine()
    personal = {"git_name": setting("AIW_GIT_NAME"), "git_email": setting("AIW_GIT_EMAIL"), "hapi_token": token}
    # Whatever is wrong in the home folder, SSH must start: it is the way in to repair it.
    prepared = as_dev(["/usr/local/bin/ai-workspace", "internal", "prepare"], env, input=json.dumps(personal), text=True)
    if prepared.returncode != 0 and "hapi" in services:
        log("the HAPI token could not be saved; not starting HAPI")  # It would print a token of its own into the logs.
        services.discard("hapi")
        write_settings()
    write_supervisor(services, env, setting("AIW_HAPI_URL").rstrip("/"))

    log(f"starting {', '.join(sorted(services)) or 'nothing'}; agents: {', '.join(name for name in agents if name in ready) or 'none'}")
    sys.stdout.flush()
    os.chdir("/")
    os.execve("/usr/bin/supervisord", ["supervisord", "-c", str(common.RUN / "supervisord.conf")],
              {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "TZ": env["TZ"]})


if __name__ == "__main__":
    main()
