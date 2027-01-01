"""One list of MCP servers for every agent.

Source: ~/.config/ai-workspace/shared/mcp.json (no secrets, may be synchronised with Git) and
~/.config/ai-workspace/secrets.env (NAME=value, referenced as ${NAME}).

Agents start local servers through "ai-workspace mcp run NAME". That command gives a server only
the variables it declares, and hides the home folder and the projects unless they are listed.
"""

import json
import os
import re
import shutil
import sys

import tomlkit

import common

SOURCE = common.SHARED / "mcp.json"
EMPTY = '{\n  "servers": {}\n}\n'
SECRETS = common.CONFIG / "secrets.env"
OWNED = common.CONFIG / "mcp-generated.json"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
KINDS = (
    ("url", str, "a text"), ("command", list, 'a list, such as ["npx", "-y", "package"]'), ("agents", list, "a list of names"),
    ("paths", list, "a list of folders"), ("env", dict, "an object of texts"), ("headers", dict, "an object of texts"),
)
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class Problem(Exception):
    pass


def secrets():
    if not SECRETS.exists():
        return {}
    if SECRETS.stat().st_mode & 0o077:
        raise Problem(f"{SECRETS} is readable by others; run: chmod 600 {SECRETS}")
    lines = [line.strip() for line in SECRETS.read_text().splitlines()]
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def resolve(value, known):
    def replace(match):
        if match[1] not in known:
            raise Problem(f"{match[1]} is not set in {SECRETS}")
        return known[match[1]]

    return VARIABLE.sub(replace, value)


def servers():
    if not SOURCE.exists():
        return {}
    try:
        listed = json.loads(SOURCE.read_text())["servers"]
    except (ValueError, KeyError, TypeError) as error:
        raise Problem(f"{SOURCE} is not valid: {error}") from error
    if not isinstance(listed, dict):
        raise Problem(f"{SOURCE} is not valid: servers must be an object of names and settings")
    for name, server in listed.items():
        if not isinstance(server, dict):
            raise Problem(f"{name}: needs an object with a command or a url")
        for key, kind, text in KINDS:
            value = server.get(key, kind())
            if not isinstance(value, kind) or not all(isinstance(item, str) for item in (value.values() if kind is dict else value)):
                raise Problem(f"{name}: {key} must be {text}")
        if not NAME.fullmatch(name):
            raise Problem(f"not a server name: {name!r}")
        if ("command" in server) == ("url" in server):
            raise Problem(f"{name}: needs either a command (a list) or a url")
        if "command" in server and not server["command"]:
            raise Problem(f"{name}: command is empty")
        unknown = set(server.get("agents", [])) - set(common.AGENTS)
        if unknown:
            raise Problem(f"{name}: unknown agents {sorted(unknown)}")
    return listed


def servers_for(agent, listed):
    """Servers reach an agent only when they are enabled and name that agent."""
    return {name: server for name, server in listed.items() if server.get("enabled", True) and agent in server.get("agents", [])}


def entry(agent, name, server, known):
    """One server in the agent's own configuration format."""
    if "command" in server:
        command, args = "/usr/local/bin/ai-workspace", ["mcp", "run", name]
        if agent == "opencode":
            return {"type": "local", "command": [command, *args], "enabled": True}
        if agent == "vibe":
            return {"name": name, "transport": "stdio", "command": command, "args": args}
        return {**({"type": "stdio"} if agent == "claude" else {}), "command": command, "args": args}
    headers = {key: resolve(value, known) for key, value in server.get("headers", {}).items()}
    url = server["url"]
    if agent == "opencode":
        return {"type": "remote", "url": url, "headers": headers, "enabled": True}
    if agent == "vibe":
        return {"name": name, "transport": "streamable-http", "url": url, "headers": headers}
    if agent == "codex":
        return {"url": url, **({"http_headers": headers} if headers else {})}
    if agent == "gemini":
        return {"httpUrl": url, "headers": headers}
    return {**({"type": "http"} if agent in ("claude", "omp") else {}), "url": url, "headers": headers}


FILES = {
    "claude": (common.HOME / ".claude.json", "mcpServers"),
    "codex": (common.HOME / ".codex/config.toml", "mcp_servers"),
    "opencode": (common.HOME / ".config/opencode/opencode.json", "mcp"),
    "vibe": (common.HOME / ".vibe/config.toml", "mcp_servers"),
    "pi": (common.HOME / ".pi/agent/mcp.json", "mcpServers"),
    "omp": (common.HOME / ".omp/agent/mcp.json", "mcpServers"),
    "gemini": (common.HOME / ".gemini/settings.json", "mcpServers"),
}


def update_file(agent, entries, previous):
    """Replaces the servers this tool wrote before, and keeps everything else in the file."""
    path, key = FILES[agent]
    is_toml = path.suffix == ".toml"
    if not path.exists() and not entries:
        return
    text = path.read_text() if path.exists() else ""
    try:
        document = (tomlkit.parse(text) if is_toml else json.loads(text or "{}"))
    except ValueError as error:
        raise Problem(f"{path} cannot be read, so it was left alone: {error}") from error
    if agent == "vibe":  # A list of tables with names.
        kept = [item for item in document.get(key, []) if item.get("name") not in previous]
        clash = {item.get("name") for item in kept} & set(entries)
        combined = tomlkit.aot()
        for item in [*kept, *entries.values()]:
            table = tomlkit.table()
            table.update(item)
            combined.append(table)
        if not clash:
            document.pop(key, None)
            if len(combined):
                document[key] = combined
    else:
        section = document.setdefault(key, tomlkit.table(is_super_table=True) if is_toml else {})
        for name in previous:
            section.pop(name, None)
        clash = set(section) & set(entries)
        if not clash:
            for name, value in entries.items():
                section[name] = value
    if clash:
        raise Problem(f"{path} already has servers named {sorted(clash)}; rename or remove them")
    result = tomlkit.dumps(document) if is_toml else json.dumps(document, indent=2) + "\n"
    if result != text:
        common.write(path, result, 0o600)


def sync():
    """Writes every agent's configuration. Returns {agent: [server names]}. A problem with one agent does not stop the others."""
    listed, known = servers(), secrets()
    owned = json.loads(OWNED.read_text()) if OWNED.exists() else {}
    result, problems = {}, []
    for agent in FILES:
        try:
            entries = {name: entry(agent, name, server, known) for name, server in servers_for(agent, listed).items()}
            update_file(agent, entries, owned.get(agent, []))
        except Problem as problem:
            problems.append(str(problem))
            continue
        except (AttributeError, TypeError):
            problems.append(f"{FILES[agent][0]} has an unexpected structure, so it was left alone")
            continue
        result[agent] = sorted(entries)
        if owned.get(agent) != result[agent]:
            owned[agent] = result[agent]
            common.write(OWNED, json.dumps(owned, indent=2) + "\n", 0o600)
    if problems:
        raise Problem("\n".join(problems))
    return result


def sandbox_arguments(name, server):
    """bubblewrap arguments: a read-only system and an empty home that belongs to this server alone."""
    private = common.HOME / ".local/state/ai-workspace/mcp" / name
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    arguments = ["bwrap", "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid", "--unshare-ipc",
                 "--ro-bind", "/", "/", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run", "--tmpfs", "/backups",
                 "--dir", str(common.RUNTIME),
                 "--bind", str(private), str(common.HOME)]
    # Docker masks parts of /proc, and the kernel then refuses a fresh one in a namespace. Without
    # one the server could read other processes' environments, so it gets an empty folder.
    arguments += ["--tmpfs", "/proc"]
    for item in server.get("paths", []):
        path, _, mode = item.partition(":")
        real = os.path.realpath(os.path.expanduser(path))
        if not os.path.exists(real):
            raise Problem(f"{name}: {path} does not exist")
        arguments += ["--bind" if mode == "rw" else "--ro-bind", real, real]
    return [*arguments, "--chdir", str(common.HOME), "--"]


def run(name):
    """Becomes the server. Agents call this."""
    server = servers().get(name)
    if not server or "command" not in server or not server.get("enabled", True):
        raise Problem(f"no enabled local MCP server is called {name}")
    known = secrets()
    env = {key: os.environ[key] for key in ("LANG", "TZ") if key in os.environ}
    env |= {"HOME": str(common.HOME), "USER": common.USER, "PATH": common.PATH, "RUSTUP_HOME": "/usr/local/rustup"}
    env |= {key: resolve(value, known) for key, value in server.get("env", {}).items()}
    command = [resolve(part, known) for part in server["command"]]
    if server.get("sandbox", True):
        command = sandbox_arguments(name, server) + command
    executable = shutil.which(command[0], path=env["PATH"])
    if not executable:
        raise Problem(f"{command[0]} is not installed")
    sys.stdout.flush()
    os.execve(executable, command, env)
