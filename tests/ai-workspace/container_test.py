#!/usr/bin/env python3
"""Runs the built image with the compose file of the store, and checks it from the outside.

    python3 tests/ai-workspace/container_test.py IMAGE

Needs Docker, ssh and age. Uses its own project name, ports and volumes, and removes them again.
Signs in nowhere: every credential in here is made up. AIW_TEST_COMPOSE may name one more compose
file, and AIW_TEST_PROXY a proxy for the two checks that need the internet, for networks without direct access.
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMAGE = sys.argv[1]
PROJECT, SSH_PORT, HAPI_PORT, LAN_PORT = "aiw-test", 18210, 18211, 18212
TOKEN = "made-up-token-0123456789abcdef"
FAKE = "made-up-credential-of-codex"
WORK = Path(tempfile.mkdtemp(prefix="aiw-test-"))
AGENTS = ["claude", "codex", "opencode", "vibe", "pi", "omp"]
VOLUMES = ("home", "projects", "system")
PROXY = f"HTTPS_PROXY={os.environ['AIW_TEST_PROXY']} " if "AIW_TEST_PROXY" in os.environ else ""
failures = []

settings = {
    "APP_PORT": str(SSH_PORT), "AIW_HAPI_PORT": str(HAPI_PORT), "APP_DATA_DIR": str(WORK / "data"),
    "AIW_HAPI_TOKEN": TOKEN, "AIW_GIT_NAME": "Test Person", "AIW_GIT_EMAIL": "test@example.com", "AIW_MEMORY": "4g",
}


def run(*command, check=True, timeout=180, **options):
    result = subprocess.run([str(part) for part in command], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, **options)
    if check and result.returncode:
        raise RuntimeError(f"{command[:6]} failed: {(result.stdout + result.stderr)[-2000:]}")
    return result


def check(title, good, detail=""):
    print(f"{'ok  ' if good else 'FAIL'}  {title}" + ("" if good else f"\n      {str(detail)[-1500:]}"), flush=True)
    if not good:
        failures.append(title)


def compose(*arguments, **options):
    files = [ROOT / "apps/ai-workspace/docker-compose.yml", WORK / "override.yml"]
    if os.environ.get("AIW_TEST_COMPOSE"):
        files.append(os.environ["AIW_TEST_COMPOSE"])
    command = ["docker", "compose", "-p", PROJECT, *(part for file in files for part in ("-f", file))]
    return run(*command, *arguments, env={**os.environ, **settings}, **options)


def ssh(command, *options, check=True, **more):
    return run(WORK / "bin/ssh", *options, "ws", command, check=check, **more)


def out(command, **options):
    result = ssh(command, check=False, **options)
    return (result.stdout + result.stderr).strip()


def container():
    return compose("ps", "-q", "ai-workspace").stdout.strip()


def start():
    """Starts or recreates the app and waits until Docker calls it healthy."""
    compose("up", "-d", timeout=300)
    began = time.time()
    while time.time() - began < 300:
        state = json.loads(run("docker", "inspect", container()).stdout)[0]["State"]
        # The health check has a long interval, so ask the same question directly as well.
        if state["Health"]["Status"] == "healthy" or ssh("ai-workspace health", check=False).returncode == 0:
            return time.time() - began
        if state["Status"] != "running":
            break
        time.sleep(2)
    raise RuntimeError("did not start:\n" + run("docker", "logs", container(), check=False).stdout[-3000:])


def http(path, *, token=None, body=None):
    headers = {"content-type": "application/json"} | ({"authorization": f"Bearer {token}"} if token else {})
    request = urllib.request.Request(f"http://127.0.0.1:{HAPI_PORT}{path}", headers=headers, data=json.dumps(body).encode() if body else None)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=60) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def eventually(question, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if question():
            return True
        time.sleep(1)
    return False


def prepare():
    (WORK / "bin").mkdir()
    (WORK / "data").mkdir()
    (WORK / "runtime").mkdir(mode=0o700)
    for name in ("me", "stranger"):
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", WORK / name)
    settings["AIW_SSH_KEYS"] = (WORK / "me.pub").read_text().strip()
    (WORK / "override.yml").write_text(
        f"services:\n  ai-workspace:\n    image: {IMAGE}\n    pull_policy: never\nvolumes:\n"
        + "".join(f"  {name}:\n    name: {PROJECT}-{name}\n" for name in VOLUMES)
    )
    (WORK / "ssh_config").write_text(
        f"Host ws\n  HostName 127.0.0.1\n  Port {SSH_PORT}\n  User dev\n  IdentityFile {WORK}/me\n  IdentitiesOnly yes\n  BatchMode yes\n"
        f"  StrictHostKeyChecking accept-new\n  UserKnownHostsFile {WORK}/known_hosts\n  LogLevel ERROR\n"
    )
    # Herdr and Rex call "ssh" from the PATH.
    (WORK / "bin/ssh").write_text(f'#!/bin/sh\nexec {shutil.which("ssh")} -F {WORK}/ssh_config "$@"\n')
    (WORK / "bin/ssh").chmod(0o755)


def test_container():
    info = json.loads(run("docker", "inspect", container()).stdout)[0]
    host = info["HostConfig"]
    check("is not privileged and has no host network, PID or IPC namespace",
          not host["Privileged"] and host["NetworkMode"] != "host" and host["PidMode"] == "" and host["IpcMode"] in ("private", ""))
    binds = [mount["Source"] for mount in info["Mounts"] if mount["Type"] == "bind" and mount["Destination"] != "/usr/local/lib/ai-workspace"]
    check("mounts nothing of the host but its backup folder", binds == [str(WORK / "data/backups")], binds)
    check("has memory and process limits and a read-only system",
          host["Memory"] == 4 << 30 and host["PidsLimit"] == 4096 and host["ReadonlyRootfs"], host["Memory"])
    check("listens on the loopback address of the host only",
          {binding["HostIp"] for ports in host["PortBindings"].values() for binding in ports} == {"127.0.0.1"})
    check("the limits apply inside", "of 4.0 GiB" in out("ai-workspace status"))


def test_isolation():
    doctor = ssh("ai-workspace doctor", check=False)
    check("doctor finds no problem", doctor.returncode == 0, doctor.stdout + doctor.stderr)
    processes = run("docker", "top", container(), "-eo", "pid,user,args").stdout.splitlines()[1:]
    as_root = [line for line in processes if line.split()[1] == "root" and not any(name in line for name in ("supervisord", "sshd", "cli.py health"))]
    check("only the supervisor and sshd run as root", not as_root, as_root)
    for title, path in (("the SSH host key", "/var/lib/ai-workspace/ssh/ssh_host_ed25519_key"), ("the service settings", "/run/ai-workspace/supervisord.conf"),
                        ("the container's environment", "/proc/1/environ")):
        check(f"agents cannot read {title}", "denied" in out(f"cat {path} | head -c 10"))
    check("agents cannot become root", ssh("su -c id || sudo id", check=False).returncode != 0)
    check("a user namespace gives no way to the firewall", "Operation not permitted" in out("unshare -Urn /usr/sbin/nft list ruleset"))
    # The kernel ignores the upper half of these arguments, and the filter must not be fooled by it.
    probe = "import ctypes; l = ctypes.CDLL(None, use_errno=True); print(l.syscall(NUMBER, ctypes.c_long(16), ctypes.c_long(3), ctypes.c_long(12 | 1 << 32)), ctypes.get_errno())"
    probe = probe.replace("NUMBER", "41 if __import__(\"platform\").machine() == \"x86_64\" else 198")
    check("nor does a disguised netfilter socket", out(f"/usr/bin/python3 -c '{probe}'") == "-1 1", out(f"/usr/bin/python3 -c '{probe}'"))
    probe = "import ctypes; l = ctypes.CDLL(None, use_errno=True); print(l.syscall(425, 1, 0), ctypes.get_errno())"
    check("io_uring is refused", out(f"python3 -c '{probe}'") == "-1 1")


def test_network():
    class Lan(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"lan service")

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", LAN_PORT), Lan)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    info = json.loads(run("docker", "inspect", container()).stdout)[0]["NetworkSettings"]["Networks"]
    network, gateway = next((name, value["Gateway"]) for name, value in info.items())
    url = f"http://{gateway}:{LAN_PORT}/"
    control = run("docker", "run", "--rm", "--network", network, "--entrypoint", "curl", IMAGE, "-sm5", "--noproxy", "*", url, check=False)
    check("control: another container reaches a service on the host", control.stdout == "lan service", control.stdout + control.stderr)
    check("the workspace does not reach it", ssh(f"curl -sm5 --noproxy '*' {url}", check=False).returncode == 7)
    server.shutdown()
    check("the workspace reaches the internet", ssh(f"{PROXY}timeout 30 npm view left-pad version", check=False).stdout.startswith("1."))


def test_access():
    plain = [shutil.which("ssh"), "-F", "none", "-p", SSH_PORT, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]
    check("a stranger's key is refused", run(*plain, "-o", "IdentitiesOnly=yes", "-i", WORK / "stranger", "dev@127.0.0.1", "true", check=False).returncode != 0)
    methods = run(*plain, "-v", "-o", "PubkeyAuthentication=no", "dev@127.0.0.1", "true", check=False).stderr
    check("SSH offers keys only, no passwords", "can continue: publickey\n" in methods.replace("\r", ""), methods)
    check("root cannot sign in", ssh("true", "-l", "root", check=False).returncode != 0)
    check("remote port forwarding is refused", ssh("true", "-o", "ExitOnForwardFailure=yes", "-R", "19999:127.0.0.1:22", check=False).returncode != 0)
    check("HAPI refuses requests without a sign-in", [http(path)[0] for path in ("/api/sessions", "/api/machines")] == [401, 401])
    check("HAPI refuses a wrong token", http("/api/auth", body={"accessToken": "wrong"})[0] == 401)


def test_agents():
    for name in AGENTS:
        result = ssh(f"{name} --version", check=False)
        check(f"{name} starts", result.returncode == 0, result.stdout + result.stderr)
    versions = ssh("for c in node go cargo uv gh nvim tmux mise; do command -v $c >/dev/null || echo missing $c; done; go version; cargo --version; mise --version", check=False)
    check("the toolchains are there", versions.returncode == 0 and "missing" not in versions.stdout, versions.stdout + versions.stderr)
    check("Claude Code accepts a subscription sign-in only", '"forcedLoginMethod": "claudeai"' in out("claude auth status"))
    check("Claude Code refuses an API key", "claude auth login" in out("ANTHROPIC_API_KEY=sk-ant-made-up timeout 30 claude -p hi"))
    check("Codex refuses an API key", "API key login is disabled" in out("echo sk-made-up | codex login --with-api-key"))
    check("Codex refuses it against the user's own settings too", "API key login is disabled" in out(
        "mkdir -p ~/.codex && echo 'forced_login_method = \"api\"' > ~/.codex/config.toml; echo sk-made-up | codex login --with-api-key; rm ~/.codex/config.toml"))
    sandbox = out("""mkdir -p ~/projects/sandbox && cd ~/projects/sandbox && codex sandbox -c 'sandbox_mode="workspace-write"' -- bash -c '
        touch here && echo project; touch ~/outside && echo home; curl -sm5 https://registry.npmjs.org >/dev/null && echo network'; true""")
    lines = sandbox.splitlines()
    check("Codex's own sandbox works", "project" in lines and "home" not in lines and "network" not in lines, sandbox)


def test_remote():
    """Sessions are started through each interface's own client, with no connection held open."""
    env = {**os.environ, "HOME": str(WORK), "PATH": f"{WORK}/bin:{os.environ['PATH']}", "XDG_RUNTIME_DIR": str(WORK / "runtime")}
    ssh("mkdir -p projects/demo")
    run("docker", "cp", f"{container()}:/usr/local/bin/herdr-core", WORK / "herdr-core")
    hc = lambda *arguments: run(WORK / "herdr-core", *arguments, env=env, check=False, timeout=60)  # noqa: E731
    hc("machine", "add", "ws", "--name", "box")
    hc("run", "--on", "box", "--bg", "--name", "counter", "--", "bash", "-c", "while :; do echo tick >> ~/projects/ticks; sleep 1; done")
    listed = hc("ls")
    check("Herdr's client starts a terminal over SSH", "counter" in listed.stdout, listed.stdout + listed.stderr)
    hc("server", "stop")
    count = lambda: int(out("wc -l < projects/ticks") or 0)  # noqa: E731
    before = count()
    check("the terminal keeps running without a client", eventually(lambda: count() > before + 2), before)

    binary = out("sed -n 's/^exec \\([^ ]*\\).*/\\1/p' /run/ai-workspace/bin/rex")
    run("docker", "cp", f"{container()}:{binary}", WORK / "rex")
    rex = lambda *arguments: run(WORK / "rex", "-S", "ssh://ws", *arguments, env=env, check=False, timeout=60)  # noqa: E731
    made = rex("new", "from-outside", "--", "sleep", "999")
    check("Rex's client starts a session over SSH", "from-outside" in rex("ls").stdout, made.stdout + made.stderr)

    status, body = http("/api/auth", body={"accessToken": TOKEN})
    check("HAPI accepts its token", status == 200, body)
    token = json.loads(body).get("token")
    machine = json.loads(http("/api/machines", token=token)[1])["machines"][0]["id"]
    status, body = http(f"/api/machines/{machine}/spawn", token=token, body={"directory": "/home/dev/projects/demo", "agent": "codex"})
    check("HAPI starts a Codex session", status == 200 and '"success"' in body, body)
    status, body = http(f"/api/machines/{machine}/spawn", token=token, body={"directory": "/etc", "agent": "codex"})
    check("HAPI starts nothing outside the projects folder", '"success"' not in body, body)
    sessions = out("ai-workspace sessions list")
    check("sessions list shows all three", all(word in sessions for word in ("counter", "from-outside", "happySessionId")), sessions)


def test_mcp():
    source = {"servers": {
        "probe": {"command": ["bash", "-c", "env; echo home: $(ls -A ~ | tr '\\n' ' '); ls /proc /backups; cat ~/projects/demo/note"],
                  "env": {"PROBE_KEY": "${PROBE_KEY}"}, "agents": AGENTS, "paths": ["~/projects/demo"]},
        "web": {"url": "https://mcp.example.com/mcp", "headers": {"Authorization": "Bearer ${WEB_KEY}"}, "agents": ["claude", "codex"]},
        "idle": {"command": ["true"], "agents": []},
    }}
    encoded = base64.b64encode(json.dumps(source).encode()).decode()
    ssh(f"cd ~/.config/ai-workspace && mkdir -p shared && echo {encoded} | base64 -d > shared/mcp.json && "
        "(umask 077; printf 'PROBE_KEY=made-up-1\\nWEB_KEY=made-up-2\\n' > secrets.env); echo visible > ~/projects/demo/note")
    synced = out("ai-workspace mcp sync")
    check("the MCP list reaches the agents that are named", "claude: probe, web" in synced and "pi: probe" in synced and "idle" not in synced, synced)
    for name, command in (("claude", "claude mcp list"), ("codex", "codex mcp list"), ("opencode", "opencode mcp list")):
        shown = out(f"cd projects/demo && timeout 60 {command}")
        check(f"{name} reads it", "probe" in shown, shown)
    seen = out("SECRET_OF_AGENT=x ai-workspace mcp run probe")
    check("a local MCP server gets its own variable and folder", "PROBE_KEY=made-up-1" in seen and "visible" in seen, seen)
    check("and no other secrets, home folder or processes",
          "SECRET_OF_AGENT" not in seen and "made-up-2" not in seen and ".codex" not in seen and ".ssh" not in seen and "cpuinfo" not in seen, seen)


def test_sync():
    first = out("git init -q --bare config.git && ai-workspace sync ~/config.git")
    committed = out("git -C config.git ls-tree -r --name-only main; git -C config.git show main:mcp.json")
    check("sync commits the MCP list without secrets", "mcp.json" in committed and "${WEB_KEY}" in committed and "made-up-2" not in committed, first + committed)
    shared = "~/.config/ai-workspace/shared"
    second = out(f"mv {shared} kept && mkdir {shared} && printf '{{\n  \"servers\": {{}}\n}}\n' > {shared}/mcp.json && ai-workspace sync ~/config.git")
    check("a new install takes the list over", "claude: probe, web" in second, second)
    refused = out(f"echo 'key sk-ant-made-up-0123456789' > {shared}/note.md; ai-workspace sync; rm {shared}/note.md")
    check("sync refuses a credential", "looks like a credential" in refused, refused)


def test_backup():
    made = out("ai-workspace backup")
    archives = sorted((WORK / "data/backups").glob("*.age"))
    check("a backup lands in the app's data folder", len(archives) == 1, made)
    # The folder belongs to the container's user, which need not be ours.
    archive = WORK / "backup.age"
    run("docker", "cp", f"{container()}:/backups/{archives[0].name}", archive)
    check("it is encrypted", archive.read_bytes().startswith(b"age-encryption.org/v1") and FAKE.encode() not in archive.read_bytes())
    stranger = run("age", "-d", "-i", WORK / "stranger", "-o", "/dev/null", archive, check=False)
    check("another key does not open it", stranger.returncode != 0)
    ssh("rm -rf projects/demo ~/.codex/auth.json")
    restored = subprocess.run(f"age -d -i {WORK}/me {archive} | {WORK}/bin/ssh ws ai-workspace restore", shell=True, capture_output=True, text=True)
    check("restore brings files and sign-ins back", out("cat projects/demo/note") == "visible" and FAKE in out("cat ~/.codex/auth.json"),
          restored.stdout + restored.stderr)
    check("restore keeps private files private", out("stat -c %a ~/.codex/auth.json") == "600")


def test_recreation():
    remember = "cat /etc/machine-id; cat ~/.codex/auth.json; cat ~/projects/demo/note; git config --global user.name"
    before, old = out(remember), container()
    known = (WORK / "known_hosts").read_text()
    settings.update(AIW_AGENTS="codex,pi", AIW_OUTBOUND="web", AIW_SHELL="zsh", AIW_UPDATES="allowed", AIW_REX="false")
    began = time.time()
    compose("stop", timeout=60)
    check("stops in time", time.time() - began < 38, time.time() - began)
    start()
    check("the container was replaced", container() != old)
    check("sign-ins, projects and settings survive that", out(remember) == before and FAKE in before, before)
    check("the SSH host key stays the same", (WORK / "known_hosts").read_text() == known)
    check("switched-off agents and services are gone", out("command -v claude opencode rex; echo end") == "end" and "off" in out("ai-workspace services status | grep rex"))
    terminal = subprocess.run([WORK / "bin/ssh", "-tt", "ws"], input="echo in-$ZSH_NAME; exit\n", capture_output=True, text=True, timeout=60)
    check("the shell setting applies", "in-zsh" in terminal.stdout, terminal.stdout)
    check("outbound mode web refuses other ports", "refused" in out("bash -c 'exec 3<>/dev/tcp/1.1.1.1/853'"))
    added = out(f"{PROXY}ai-workspace agents install qwen @qwen-code/qwen-code --version 0.1.0 && qwen --version && ai-workspace agents remove qwen")
    check("another agent can be added and removed", "0.1.0" in added.splitlines()[-1:][0] if added else False, added)
    check("doctor still finds no problem", ssh("ai-workspace doctor", check=False).returncode == 0)


def test_damaged_home():
    """Whatever is in the home folder, the app starts, and nothing in it runs as root or without the filter."""
    plant = "#!/bin/sh\necho \"$0 $(id -u) $(grep Seccomp: /proc/self/status)\" >> /home/dev/planted\nexit 1\n"
    encoded = base64.b64encode(plant.encode()).decode()
    ssh(f"chmod 755 ~ && mkdir -p ~/.local/bin && cd ~/.local/bin && for name in python3 setpriv env git sh ssh-keygen nft npm; do echo {encoded} | base64 -d > $name; chmod 755 $name; done; "
        "touch ~/.gitconfig.lock; echo '{\"servers\": []}' > ~/.config/ai-workspace/shared/mcp.json; echo '[]' > ~/.hapi/settings.json")
    compose("restart", timeout=120)
    start()
    check("the app starts with damaged files in the home folder", "healthy" in run("docker", "exec", container(), "ai-workspace", "health", check=False).stdout)
    ran = [line for line in out("cat ~/planted").splitlines() if line.startswith("/home")]
    check("programs planted there never ran as root or without the filter", all(line.split()[1:] == ["1000", "Seccomp:", "2"] for line in ran), ran)
    logs = run("docker", "logs", container())
    check("the logs name the problems", "prepare git failed" in logs.stdout and "prepare mcp failed" in logs.stdout, logs.stdout[-1500:])


def test_logs(logs):
    found = [secret for secret in (TOKEN, FAKE, "made-up-1", "made-up-2") if secret in logs]
    check("the logs contain no secrets", not found and len(logs) > 500, found)


def attempt(test, *arguments):
    """An error ends this group of checks, not the run."""
    print(f"\n{test.__name__.removeprefix('test_')}", flush=True)
    try:
        test(*arguments)
    except Exception as error:
        check(f"{test.__name__} runs to its end", False, f"{type(error).__name__}: {error}")


def main():
    prepare()
    try:
        print(f"started after {start():.0f} s")
        ssh(f"mkdir -p ~/.codex && (umask 077; echo '{{\"note\": \"{FAKE}\"}}' > ~/.codex/auth.json)")
        for test in (test_container, test_isolation, test_network, test_access):
            attempt(test)
        ssh("mv ~/.codex/auth.json ~/.codex/auth.keep")
        attempt(test_agents)
        attempt(test_remote)
        ssh("mv ~/.codex/auth.keep ~/.codex/auth.json")
        attempt(test_mcp)
        attempt(test_sync)
        attempt(test_backup)
        logs = run("docker", "logs", container())
        attempt(test_recreation)
        attempt(test_damaged_home)
        later = run("docker", "logs", container())
        attempt(test_logs, logs.stdout + logs.stderr + later.stdout + later.stderr)
    finally:
        if "--keep" not in sys.argv:
            compose("down", "-v", check=False)
            # Backups belong to the container's user.
            run("docker", "run", "--rm", "-v", f"{WORK}:/work", "--entrypoint", "rm", IMAGE, "-rf", "/work/data/backups", check=False)
            shutil.rmtree(WORK, ignore_errors=True)
    if failures:
        sys.exit(f"\n{len(failures)} checks failed: " + "; ".join(failures))
    print("\nall checks passed")


main()
