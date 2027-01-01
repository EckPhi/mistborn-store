"""Paths, the agent catalog and the environment that every service and SSH session gets."""

import json
import os
import platform
import shlex
import subprocess
from pathlib import Path

USER = "dev"
UID = 1000
HOME = Path("/home/dev")
PROJECTS = HOME / "projects"
RUN = Path("/run/ai-workspace")
RUN_BIN = RUN / "bin"
RUNTIME = Path(f"/run/user/{UID}")
STATE = Path("/var/lib/ai-workspace")
IMAGE = Path("/opt/ai-workspace")
CONFIG = HOME / ".config/ai-workspace"
SHARED = CONFIG / "shared"
USER_AGENTS = HOME / ".local/share/ai-workspace/agents"
USER_BIN = HOME / ".local/share/ai-workspace/bin"
BACKUPS = Path("/backups")

ARCH = {"x86_64": "x64", "aarch64": "arm64"}[platform.machine()]
ARCH_NAMES = {
    "arch": ARCH,
    "debarch": {"x64": "amd64", "arm64": "arm64"}[ARCH],
    "bunarch": {"x64": "x64", "arm64": "aarch64"}[ARCH],
}

CATALOG = json.loads((IMAGE / "catalog.json").read_text())
AGENTS = {name: agent for name, agent in CATALOG["agents"].items() if not agent.get("service")}

PATH = ":".join(
    [
        f"{HOME}/.local/bin",
        str(USER_BIN),
        str(RUN_BIN),
        f"{HOME}/.cargo/bin",
        f"{HOME}/go/bin",
        f"{HOME}/.local/share/mise/shims",
        "/usr/local/cargo/bin",
        "/usr/local/go/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ]
)


def flag(name, default=True):
    value = os.environ.get(name, "").strip().lower()
    return default if not value else value in ("1", "true", "yes", "on")


def session_env(tz, shell):
    """Everything a session needs. Container settings and secrets are deliberately not passed on."""
    env = {
        "HOME": str(HOME),
        "USER": USER,
        "LOGNAME": USER,
        "SHELL": shell,
        "PATH": PATH,
        "TZ": tz,
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "XDG_RUNTIME_DIR": str(RUNTIME),
        "RUSTUP_HOME": "/usr/local/rustup",
        "NPM_CONFIG_PREFIX": f"{HOME}/.local",
        "HAPI_HOME": f"{HOME}/.hapi",
        # Telemetry and self-updates, off through each vendor's own switch.
        "DO_NOT_TRACK": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "VIBE_ENABLE_TELEMETRY": "false",
        "VIBE_ENABLE_UPDATE_CHECKS": "false",
        "PI_SKIP_VERSION_CHECK": "1",
        "HAPI_IOS_PUSH": "off",
        "HAPI_ANDROID_PUSH": "off",
    }
    return env


def lockfile_version(directory, package):
    """The version of a package in an npm lockfile, or None."""
    try:
        lock = json.loads((Path(directory) / "package-lock.json").read_text())
        return lock["packages"][f"node_modules/{package}"]["version"]
    except (OSError, KeyError, ValueError):
        return None


def pinned_version(name):
    agent = CATALOG["agents"][name]
    directory = IMAGE / "agents" / name
    if "npm" in agent:
        return lockfile_version(directory, agent["npm"])
    line = (directory / "requirements.in").read_text().strip()
    return line.split("==")[1]


def version_key(version):
    return [int(part) if part.isdigit() else -1 for part in version.replace("-", ".").split(".")]


def executables(name, directory):
    """The files that start an agent: itself, or a runtime and its script."""
    return [Path(part.format(dir=directory, **ARCH_NAMES)) for part in CATALOG["agents"][name]["exec"]]


def launcher(name, directory):
    command = " ".join(shlex.quote(str(part)) for part in executables(name, directory))
    return f'#!/bin/sh\nexec {command} "$@"\n'


def write(path, text, mode=0o644):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(descriptor, "w") as file:
        file.write(text)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def output(command, timeout=20):
    """Runs a command without a terminal and returns (exit code, combined output)."""
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout
        )
        return result.returncode, result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, type(error).__name__
