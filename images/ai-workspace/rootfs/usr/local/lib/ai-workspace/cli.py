"""The ai-workspace command."""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import backup  # noqa: E402
import common  # noqa: E402
import mcp  # noqa: E402

SECRET = re.compile(
    r"((?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}|gh[opsu]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|AKIA[A-Z0-9]{16}|AIza[\w-]{30,}"
    r"|eyJ[\w-]{10,}\.[\w-]{10,}[\w.-]*|xox[abpr]-[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:bearer)\s+[\w.~+/=-]{16,})"
)


# In the folder of an agent that the user installed: the app's version at that time.
REPLACED = ".replaced-version"


class Problem(Exception):
    pass


def redact(text):
    return SECRET.sub("[redacted]", text)


def settings():
    try:
        return json.loads((common.RUN / "settings.json").read_text())
    except (OSError, ValueError):
        return {"agents": [], "services": [], "updates": "pinned", "tools": []}


def table(rows):
    widths = [max(len(str(row[index])) for row in rows) for index in range(len(rows[0]))]
    for row in rows:
        print("  ".join(str(cell).ljust(width) for cell, width in zip(row, widths)).rstrip())


# Agents


def own_version(name):
    """The version the user installed over the one in the image, or None."""
    agent = common.AGENTS[name]
    return common.lockfile_version(common.USER_AGENTS / name, agent["npm"]) if "npm" in agent else None


def custom_agents():
    file = common.CONFIG / "custom-agents.json"
    return json.loads(file.read_text()) if file.exists() else {}


def agent_version(name):
    return own_version(name) or common.pinned_version(name)


def sign_in_state(name):
    """Reports whether credentials exist. Never prints them."""
    agent = common.AGENTS[name]
    if agent.get("status") == "claude":
        code, text = common.output(["claude", "auth", "status"])
        try:
            state = json.loads(text)
        except ValueError:
            return "unknown"
        if not state.get("loggedIn"):
            return "signed out"
        return {"claude.ai": "signed in (subscription)"}.get(state.get("authMethod"), f"signed in ({state.get('authMethod')})")
    if agent.get("status") == "codex":
        code, text = common.output(["codex", "login", "status"])
        if code != 0:
            return "signed out"
        return "signed in (subscription)" if "ChatGPT" in text else "signed in (API key)"
    if "credentials" not in agent:
        return f"see inside {name}"
    file = Path(agent["credentials"].replace("~", str(common.HOME)))
    try:
        text = file.read_text()
    except OSError:
        return "signed out"
    if file.suffix == ".json":
        try:
            providers = sorted(json.loads(text))
        except (ValueError, TypeError):
            return "unknown"
        return f"signed in ({', '.join(providers)})" if providers else "signed out"
    return "signed in" if "=" in text else "signed out"


def latest_version(name):
    agent = common.AGENTS[name]
    url = f"https://registry.npmjs.org/{agent['npm']}/latest" if "npm" in agent else f"https://pypi.org/pypi/{agent['pypi']}/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ai-workspace"}), timeout=10) as response:
            data = json.load(response)
        return data["version"] if "npm" in agent else data["info"]["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


def agents_list(args):
    enabled = settings()["agents"]
    with ThreadPoolExecutor() as pool:
        states = dict(zip(enabled, pool.map(sign_in_state, enabled)))
        latest = dict(zip(enabled, pool.map(latest_version, enabled))) if args.check else {}
    header = ["AGENT", "NAME", "VERSION", "SIGN-IN"] + (["LATEST"] if args.check else [])
    rows = [header]
    for name, agent in common.AGENTS.items():
        on = name in enabled
        version = agent_version(name) + (" (yours)" if own_version(name) else "")
        rows.append([name, agent["name"], version, states[name] if on else "off"] + ([latest.get(name, "-")] if args.check else []))
    rows += [[name, item["package"], item.get("version", "?") if (common.USER_AGENTS / name).exists() else "install it again", "-"] + (["-"] if args.check else []) for name, item in custom_agents().items()]
    table(rows)
    for name in enabled:
        if "note" in common.AGENTS[name]:
            print(f"\n{name}: {common.AGENTS[name]['note']}")


def npm_install(name, packages, needed):
    """Installs into a new folder, and replaces the old one only if the files in needed(folder) exist."""
    if settings()["updates"] != "allowed":
        raise Problem('agents stay on the tested versions. To change that, set "Agent versions" to "I may install others" in Runtipi.')
    target = common.USER_AGENTS / name
    fresh = target.with_name(f"{name}.new")
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    common.write(fresh / "package.json", '{"private": true}\n')
    print(f"Installing {packages[0]}. Install scripts are not run.")
    subprocess.run(["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", "--save-exact", "--prefix", fresh, *packages], check=True)
    missing = [str(file.relative_to(fresh)) for file in needed(fresh) if not file.exists()]
    if missing:
        shutil.rmtree(fresh)
        raise Problem(f"{packages[0]} does not contain {', '.join(missing)}; nothing was changed")
    shutil.rmtree(target, ignore_errors=True)
    fresh.rename(target)
    return target


def agents_update(args):
    agent = common.AGENTS[args.agent]
    if args.reset:
        shutil.rmtree(common.USER_AGENTS / args.agent, ignore_errors=True)
        (common.USER_BIN / args.agent).unlink(missing_ok=True)
        print(f"{args.agent} is back on {common.pinned_version(args.agent)}.")
        return
    if "npm" not in agent:
        raise Problem(f"{args.agent} is updated together with the app")
    # Some agents need more than their own package, such as the Bun that runs Oh My Pi.
    pinned = json.loads((common.IMAGE / "agents" / args.agent / "package.json").read_text())["dependencies"]
    others = [f"{package}@{version}" for package, version in pinned.items() if package != agent["npm"]]
    target = npm_install(args.agent, [f"{agent['npm']}@{args.version}", *others], lambda folder: common.executables(args.agent, folder))
    common.write(target / REPLACED, common.pinned_version(args.agent))
    common.write(common.USER_BIN / args.agent, common.launcher(args.agent, target), 0o755)
    print(f"{args.agent} is now {own_version(args.agent)}. Running sessions keep the old version until you restart them.")


def agents_install(args):
    if args.command in common.CATALOG["agents"] or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.command):
        raise Problem(f"{args.command} cannot be used as a name here")
    binary = Path("node_modules/.bin") / (args.bin or args.command)
    try:
        target = npm_install(args.command, [f"{args.package}@{args.version}"], lambda folder: [folder / binary])
    except Problem as problem:
        raise Problem(f"{problem}. If its command has another name, add --bin") from None
    common.write(common.USER_BIN / args.command, f'#!/bin/sh\nexec "{target / binary}" "$@"\n', 0o755)
    known = custom_agents()
    known[args.command] = {"package": args.package, "version": common.lockfile_version(target, args.package)}
    common.write(common.CONFIG / "custom-agents.json", json.dumps(known, indent=2) + "\n")
    print(f"Installed {args.command}. Sign in with its own command.")


def agents_remove(args):
    known = custom_agents()
    if args.command not in known:
        raise Problem(f"{args.command} was not installed with this command")
    shutil.rmtree(common.USER_AGENTS / args.command, ignore_errors=True)
    (common.USER_BIN / args.command).unlink(missing_ok=True)
    del known[args.command]
    common.write(common.CONFIG / "custom-agents.json", json.dumps(known, indent=2) + "\n")


def agent_command(args, action):
    if args.agent not in settings()["agents"]:
        raise Problem(f"{args.agent} is switched off in the app's settings")
    agent = common.AGENTS[args.agent]
    if action not in agent:
        raise Problem(f"start {args.agent} and use its /{action} command")
    if "note" in agent:
        print(agent["note"])
    if agent[action] == [args.agent]:
        print(f"Starting {args.agent}. Use its /login command.")
    os.execvp(agent[action][0], agent[action])


# Services and sessions


def listening(port):
    for file in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = Path(file).read_text().splitlines()[1:]
        except OSError:
            continue
        if any(line.split()[1].endswith(f":{port:04X}") and line.split()[3] == "0A" for line in lines):
            return True
    return False


def process(pattern):
    return common.output(["pgrep", "-u", common.USER, "-f", pattern])[0] == 0


def answers(path):
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(3)
            connection.connect(str(path))
        return True
    except OSError:
        return False


def hub_healthy():
    try:
        with urllib.request.urlopen("http://127.0.0.1:3006/health", timeout=5) as response:
            return response.status == 200
    except OSError:
        return False


CHECKS = {
    "ssh": ("port 2222", lambda: listening(2222)),
    "herdr": ("over SSH", lambda: answers(common.RUNTIME / "herdr-core/default.sock")),
    "rex": ("over SSH", lambda: process("rex server run") and any(answers(path) for path in rex_sockets())),
    "hapi": ("port 3006", lambda: hub_healthy() and process("hapi runner start-sync")),
    "backup": ("daily", lambda: process("internal backup")),
}


def rex_sockets():
    return [path for path in common.RUNTIME.rglob("*") if path.is_socket() and "rex" in str(path)]


def service_states():
    enabled = settings()["services"]
    return {name: (CHECKS[name][1]() if name in enabled else None) for name in CHECKS}


def services_status(_args=None):
    table([["SERVICE", "REACHED", "STATE"]] + [
        [name, CHECKS[name][0], "off" if state is None else "running" if state else "NOT RUNNING"]
        for name, state in service_states().items()
    ])


def health(_args):
    if not (common.RUN / "settings.json").exists():  # The entrypoint is still downloading or preparing.
        raise Problem("still starting")
    broken = [name for name, state in service_states().items() if state is False]
    if broken:
        raise Problem(f"not running: {', '.join(broken)}")
    print("healthy")


def sessions_list(_args):
    print("Each interface owns its sessions. A session started in one does not appear in the others.\n")
    for name, command in (("herdr", ["hc", "ls"]), ("rex", ["rex", "ls"]), ("hapi", ["hapi", "runner", "list"])):
        if name in settings()["services"]:
            print(f"== {name}")
            print(redact(common.output(command)[1]) or "no sessions")
            print()


# Overview and diagnostics


def read_number(*files):
    for file in files:
        try:
            return int(Path(file).read_text())
        except (OSError, ValueError):
            pass
    return None


def resources():
    used = read_number("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes")
    limit = read_number("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes")
    tasks = read_number("/sys/fs/cgroup/pids.current", "/sys/fs/cgroup/pids/pids.current")
    most = read_number("/sys/fs/cgroup/pids.max", "/sys/fs/cgroup/pids/pids.max")
    disk = shutil.disk_usage(common.HOME)
    unlimited = limit is None or limit > 1 << 50
    return [
        ["Memory", f"{(used or 0) / 2**30:.1f} GiB" + ("" if unlimited else f" of {limit / 2**30:.1f} GiB")],
        ["Processes", f"{tasks}" + (f" of {most}" if most else "")],
        ["Load", " ".join(f"{value:.2f}" for value in os.getloadavg())],
        ["Disk", f"{disk.free / 2**30:.0f} GiB free of {disk.total / 2**30:.0f} GiB"],
    ]


def status(args):
    services_status()
    print()
    agents_list(argparse.Namespace(check=False))
    print()
    table(resources())


def refused_by_rules(address):
    """A UDP connect sends nothing, but sending does, and the outbound rules answer that at once."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.settimeout(1)
        try:
            probe.connect((address, 9))
            probe.send(b"x")
            probe.recv(1)
        except TimeoutError:
            return False
        except OSError:
            return True
    return False


def doctor(_args):
    own = Path("/proc/self/status").read_text()
    field = lambda name: re.search(rf"^{name}:\s*(\S+)", own, re.M)[1]  # noqa: E731
    bounding = int(field("CapBnd"), 16)
    results = []

    def check(title, good, advice=""):
        results.append(good)
        print(f"{'ok  ' if good else 'FAIL'}  {title}" + ("" if good or not advice else f"\n      {advice}"))

    check("runs as an unprivileged user", os.getuid() == common.UID)
    check("no capabilities in use", int(field("CapEff"), 16) == 0)
    check("cannot gain privileges", field("NoNewPrivs") == "1")
    check("system call filter is active", field("Seccomp") == "2", 'Run this in a session, not through "docker exec".')
    check("cannot change the outbound rules", not bounding >> 12 & 1, 'Run this in a session, not through "docker exec".')
    check("no Docker socket", not any(Path(path).exists() for path in ("/var/run/docker.sock", "/run/docker.sock")))
    check("system files are read-only", not os.access("/usr/local/bin", os.W_OK) and os.statvfs("/").f_flag & os.ST_RDONLY != 0)
    for title, address in (("private networks", "192.168.0.1"), ("Tailscale devices", "100.100.100.100"), ("cloud metadata", "169.254.169.254")):
        check(f"{title} are blocked ({address})", refused_by_rules(address))
    code, text = common.output(["bwrap", "--ro-bind", "/", "/", "--unshare-user", "--unshare-net", "--dev", "/dev", "true"])
    check("agents can sandbox their commands", code == 0,
          f"{text.splitlines()[0] if text else ''}\n      Codex and sandboxed MCP servers need this. See the troubleshooting guide about user namespaces.")
    for name, state in service_states().items():
        if state is not None:
            check(f"{name} is running", state, "Look at the app's logs in Runtipi.")
    try:
        mcp.servers(), mcp.secrets()
        check("MCP configuration is valid", True)
    except mcp.Problem as error:
        check("MCP configuration is valid", False, str(error))
    agents_list(argparse.Namespace(check=False))
    print()
    table(resources())
    if not all(results):
        raise Problem(f"{results.count(False)} checks failed")


# MCP, sync, backup


def mcp_list(_args):
    listed = mcp.servers()
    if not listed:
        print(f"No MCP servers. Add them to {mcp.SOURCE}.")
        return
    table([["SERVER", "TYPE", "STATE", "AGENTS"]] + [
        [name, "local" if "command" in server else "remote", "on" if server.get("enabled", True) else "off", " ".join(server.get("agents", [])) or "none"]
        for name, server in listed.items()
    ])


def mcp_sync(_args):
    for agent, names in mcp.sync().items():
        if names:
            print(f"{agent}: {', '.join(names)}")
    print("Agents read the change when they start.")


def mcp_switch(args, enabled):
    listed = mcp.servers()
    if args.server not in listed:
        raise Problem(f"no MCP server is called {args.server}")
    listed[args.server]["enabled"] = enabled
    common.write(mcp.SOURCE, json.dumps({"servers": listed}, indent=2) + "\n")
    mcp_sync(args)


def git(*arguments, **options):
    return subprocess.run(["git", "-C", str(common.SHARED), *arguments], check=True, **options)


def credentials(diff):
    """The files in which a diff adds something that looks like a credential."""
    found, file = [], ""
    for line in diff.splitlines():
        if line.startswith(("+++ b/", '+++ "b/')):
            file = line[4:].strip('"').removeprefix("b/")
        elif line.startswith("+") and SECRET.search(line) and file not in found:
            found.append(file)
    return found


def sync(args):
    """Git synchronisation of the shared folder: instructions, skills and the MCP list, never credentials."""
    if args.repository:
        if (common.SHARED / ".git").exists():
            git("remote", "set-url", "origin", args.repository)
        else:
            git("init", "--quiet", "--initial-branch=main")
            git("remote", "add", "origin", args.repository)
            if mcp.SOURCE.read_text() == mcp.EMPTY and git("ls-remote", "--heads", "origin", "main", capture_output=True, text=True).stdout:
                mcp.SOURCE.unlink()  # The one from the repository takes its place.
    if not (common.SHARED / ".git").exists():
        raise Problem("no repository yet: ai-workspace sync git@github.com:you/ai-config.git")
    if git("ls-files", "--unmerged", capture_output=True, text=True).stdout:
        raise Problem(f"resolve the conflict in {common.SHARED}, add and commit the files, and run this again")
    mcp.servers()  # A broken list must not reach the other machines.
    git("add", "--all")
    staged = git("diff", "--cached", "--no-color", "--unified=0", capture_output=True, text=True).stdout
    found = credentials(staged)
    if found:
        git("reset", "--quiet")
        raise Problem(f"something that looks like a credential is in {', '.join(found)}; nothing was committed")
    if staged or (common.SHARED / ".git/MERGE_HEAD").exists() or git("status", "--porcelain", capture_output=True, text=True).stdout:
        git("commit", "--quiet", "--message", "Update AI Workspace configuration")
    if git("ls-remote", "--heads", "origin", "main", capture_output=True, text=True).stdout:
        git("fetch", "--quiet", "origin", "main")
        merged = subprocess.run(["git", "-C", str(common.SHARED), "merge", "--quiet", "--no-edit", "--allow-unrelated-histories", "origin/main"])
        if merged.returncode != 0:
            raise Problem(f"resolve the conflict in {common.SHARED}, add and commit the files, and run this again")
    git("push", "--quiet", "--set-upstream", "origin", "HEAD:main")
    mcp_sync(args)


def backup_command(args):
    if args.stdout:
        if sys.stdout.isatty():
            raise Problem("redirect the output to a file")
        skipped = backup.create(sys.stdout.buffer)
    else:
        target, skipped = backup.create_file()
        print(f"Wrote {target} ({target.stat().st_size >> 20} MiB).")
    for name in skipped:
        print(f"skipped: {name}", file=sys.stderr)


def restore_command(_args):
    if sys.stdin.isatty():
        raise Problem("decrypt on your computer and send the archive: age -d -i KEY FILE | ssh HOST ai-workspace restore")
    print(f"Restored {backup.restore(sys.stdin.buffer)} files and folders. Restart the app now.")


# Used by the container itself


def prepare():
    """Runs as the unprivileged user on every start, before the services.

    Agents and the user can leave anything in the home folder, and the disk can be full. So each step
    stands alone, and only a missing HAPI token is reported to the entrypoint.
    """
    personal = json.load(sys.stdin)
    os.umask(0o077)
    failed = []
    for step in (prepare_folders, prepare_git, prepare_hapi, prepare_shell, prepare_agents, prepare_mcp):
        try:
            step(personal)
        except Exception as error:  # Nothing here is worth a workspace that cannot be reached.
            failed.append(step)
            print(f"ai-workspace: {step.__name__.replace('_', ' ')} failed: {redact(str(error))}", flush=True)
    sys.exit(1 if prepare_hapi in failed else 0)


def prepare_folders(_personal):
    for folder in (common.PROJECTS, common.SHARED / "skills", common.USER_BIN, common.HOME / ".hapi"):
        folder.mkdir(parents=True, exist_ok=True)
    (common.HOME / ".hapi").chmod(0o700)
    if not mcp.SOURCE.exists():
        common.write(mcp.SOURCE, mcp.EMPTY)
    if not mcp.SECRETS.exists():
        common.write(mcp.SECRETS, "# NAME=value, used as ${NAME} in shared/mcp.json\n", 0o600)
    for link in (common.HOME / ".claude/skills", common.HOME / ".agents/skills"):
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.exists() and not link.is_symlink():
            link.symlink_to(common.SHARED / "skills")


def prepare_git(personal):
    for key, value in (("user.name", personal["git_name"]), ("user.email", personal["git_email"])):
        if value:
            subprocess.run(["/usr/bin/git", "config", "--global", key, value], check=True)


def prepare_hapi(personal):
    """The hub prints a token that it generates itself, so it must find one."""
    if not personal["hapi_token"]:
        return
    file = common.HOME / ".hapi/settings.json"
    try:
        current = json.loads(file.read_text())
    except (OSError, ValueError):
        current = {}
    if not isinstance(current, dict):
        current = {}
    if current.get("cliApiToken") != personal["hapi_token"]:
        common.write(file, json.dumps({**current, "cliApiToken": personal["hapi_token"]}, indent=2) + "\n", 0o600)


def prepare_shell(_personal):
    """Without a .zshrc, zsh starts with a questionnaire."""
    recommended, mine = Path("/etc/zsh/newuser.zshrc.recommended"), common.HOME / ".zshrc"
    if settings().get("shell") == "zsh" and not mine.exists() and recommended.exists():
        common.write(mine, recommended.read_text())


def prepare_agents(_personal):
    """An app update can bring a newer agent than the one installed by hand."""
    for name in common.AGENTS:
        version, pinned = own_version(name), common.pinned_version(name)
        if not version or common.version_key(version) > common.version_key(pinned):
            continue
        replaced = common.USER_AGENTS / name / REPLACED
        if replaced.exists() and replaced.read_text() == pinned:
            continue  # An older version, chosen on purpose while the app had this one.
        shutil.rmtree(common.USER_AGENTS / name, ignore_errors=True)
        (common.USER_BIN / name).unlink(missing_ok=True)


def prepare_mcp(_personal):
    mcp.sync()


def install_tools():
    for tool in settings()["tools"]:
        code = subprocess.run(["mise", "use", "--global", "--yes", tool]).returncode
        print(f"tools: {tool} {'is ready' if code == 0 else 'could not be installed'}", flush=True)


def internal(args):
    {"prepare": prepare, "backup": backup.schedule, "tools": install_tools}[args.task]()


def parser():
    root = argparse.ArgumentParser(prog="ai-workspace", description="Manage the agents and services of this workspace.")
    commands = root.add_subparsers(required=True, metavar="COMMAND")

    def add(parent, name, handler, text, *arguments):
        command = parent.add_parser(name, help=text, description=text)
        for flags, options in arguments:
            command.add_argument(*flags, **options)
        command.set_defaults(handler=handler)
        return command

    def group(name, text):
        return commands.add_parser(name, help=text, description=text).add_subparsers(required=True, metavar="COMMAND")

    one_agent = (("agent",), {"choices": list(common.AGENTS)})
    version = (("--version",), {"default": "latest", "help": "version or npm tag"})
    add(commands, "status", status, "services, agents, sign-ins and resource use")
    add(commands, "doctor", doctor, "check isolation, services and configuration")
    add(commands, "health", health, "fail if an enabled service is down")
    agents = group("agents", "list, sign in, update and install agents")
    add(agents, "list", agents_list, "versions and sign-in state", (("--check",), {"action": "store_true", "help": "also look up the latest versions"}))
    add(agents, "login", lambda args: agent_command(args, "login"), "start the agent's own sign-in", one_agent)
    add(agents, "logout", lambda args: agent_command(args, "logout"), "sign out with the agent's own command", one_agent)
    add(agents, "update", agents_update, "install another version for yourself", one_agent, version,
        (("--reset",), {"action": "store_true", "help": "go back to the version of the app"}))
    add(agents, "install", agents_install, "add an agent from npm", (("command",), {}), (("package",), {}), version,
        (("--bin",), {"help": "the package's command, if it has another name"}))
    add(agents, "remove", agents_remove, "remove an agent added with install", (("command",), {}))
    add(group("sessions", "sessions of every interface"), "list", sessions_list, "list running sessions")
    add(group("services", "remote access services"), "status", services_status, "show what is running")
    servers = group("mcp", "one MCP server list for every agent")
    add(servers, "list", mcp_list, "show the servers")
    add(servers, "sync", mcp_sync, "write the agents' configuration files")
    one_server = (("server",), {})
    add(servers, "enable", lambda args: mcp_switch(args, True), "switch a server on", one_server)
    add(servers, "disable", lambda args: mcp_switch(args, False), "switch a server off", one_server)
    add(servers, "run", lambda args: mcp.run(args.server), "start a local server (agents use this)", one_server)
    add(commands, "sync", sync, "synchronise skills and the MCP list with Git", (("repository",), {"nargs": "?"}))
    add(commands, "backup", backup_command, "write an encrypted backup", (("--stdout",), {"action": "store_true"}))
    add(commands, "restore", restore_command, "restore a decrypted backup from standard input")
    add(commands, "internal", internal, argparse.SUPPRESS, (("task",), {"choices": ["prepare", "backup", "tools"]}))
    return root


def main():
    args = parser().parse_args()
    if os.getuid() == 0:
        # "docker exec" and the health check start as root, outside the entrypoint's filter and with
        # the container's settings in the environment. Agents could read or take over such a process
        # once it runs as their user, so it gets the filter and a clean environment first.
        import confinement

        confinement.syscall_filter().load()
        env = common.session_env(os.environ.get("TZ", "UTC"), "/bin/bash")
        os.execve("/usr/bin/setpriv", ["setpriv", f"--reuid={common.USER}", f"--regid={common.USER}", "--init-groups", "--bounding-set=-all",
                                       "/usr/bin/env", f"--chdir={common.HOME}", "/usr/local/bin/ai-workspace", *sys.argv[1:]], env)
    try:
        args.handler(args)
    except (Problem, mcp.Problem, backup.Problem) as problem:
        sys.exit(f"ai-workspace: {problem}")
    except subprocess.CalledProcessError as error:
        sys.exit(f"ai-workspace: {error.cmd[0]} failed with exit code {error.returncode}")
    except BrokenPipeError:
        sys.exit(1)


if __name__ == "__main__":
    main()
