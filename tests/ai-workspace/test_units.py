"""Unit tests. They need the image's Python packages and catalog, so they run inside the image:

    docker run --rm -v "$PWD/tests/ai-workspace:/tests:ro" --entrypoint python3 IMAGE -B /tests/test_units.py
"""

import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, "/usr/local/lib/ai-workspace")

import backup  # noqa: E402
import cli  # noqa: E402
import common  # noqa: E402
import firewall  # noqa: E402
import init  # noqa: E402
import mcp  # noqa: E402

ED = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHrhCQoZnuCyb3HqKxdbgTVVNi8f0Ohd7hL7lLJ2GNeO"


def new_key(kind, *options):
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["ssh-keygen", "-q", "-t", kind, *options, "-N", "", "-C", "", "-f", f"{folder}/key"], check=True)
        return Path(f"{folder}/key.pub").read_text().strip()


class Settings(unittest.TestCase):
    def test_keys_are_separated_and_stripped_of_options(self):
        other = new_key("ecdsa")
        text = f'command="evil" {ED} me@laptop, {ED} twice, {other} phone'
        self.assertEqual(init.ssh_keys(text), [ED, other])

    def test_a_truncated_or_private_key_is_refused(self):
        self.assertEqual(init.ssh_keys("ssh-ed25519 AAAA"), [])
        with mock.patch.object(init, "log"):
            for end in range(len("ssh-ed25519 ") + 1, len(ED)):
                self.assertEqual(init.ssh_keys(f"{ED[:end]}, {ED}"), [ED])
        self.assertEqual(init.ssh_keys("-----BEGIN OPENSSH PRIVATE KEY----- b3BlbnNzaC1rZXk="), [])

    def test_unknown_agents_are_left_out(self):
        self.assertEqual(init.chosen_agents("codex, Pi nonsense"), ["codex", "pi"])

    def test_policy_allows_subscriptions_only_by_default(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(common, "RUN", Path(folder)):
            init.write_policy(False)
            self.assertEqual(json.loads((common.RUN / "etc/claude-managed-settings.json").read_text())["forceLoginMethod"], "claudeai")
            self.assertIn('forced_login_method = "chatgpt"', (common.RUN / "etc/codex.toml").read_text())
            init.write_policy(True)
            self.assertNotIn("forceLoginMethod", (common.RUN / "etc/claude-managed-settings.json").read_text())

    def test_sessions_do_not_get_the_container_settings(self):
        with mock.patch.dict("os.environ", {"AIW_HAPI_TOKEN": "secret", "ANTHROPIC_API_KEY": "secret"}):
            self.assertNotIn("secret", common.session_env("UTC", "/bin/bash").values())


class Firewall(unittest.TestCase):
    def test_private_ranges_are_refused_after_the_exceptions(self):
        rules = firewall.ruleset("internet", firewall.networks("192.168.1.20:5432"), firewall.networks("203.0.113.9"), [])
        allowed = rules.index("ip daddr 192.168.1.20/32 tcp dport 5432 accept")
        self.assertLess(allowed, rules.index("ip daddr 192.168.0.0/16"))
        for network in ("10.0.0.0/8", "100.64.0.0/10", "169.254.0.0/16", "fc00::/7", "203.0.113.9/32"):
            self.assertIn(f"daddr {network} counter goto refuse", rules)

    def test_bad_settings_stop_the_start(self):
        for text in ("example.com", "10.0.0.1:99999", "10.0.0.1; drop"):
            with self.assertRaises(ValueError):
                firewall.networks(text)
        with self.assertRaises(ValueError):
            firewall.ruleset("everything", [], [], [])

    def test_resolvers_the_host_asks_need_no_exception(self):
        text = "nameserver 127.0.0.11\n# ExtServers: [host(192.168.1.1) 10.0.0.53]\n"
        self.assertEqual([str(server) for server in firewall.resolvers(text)], ["10.0.0.53"])


class Mcp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        files = {agent: (self.home / path.relative_to(common.HOME), key) for agent, (path, key) in mcp.FILES.items()}
        for name, value in (("FILES", files), ("SOURCE", self.home / "mcp.json"), ("SECRETS", self.home / "secrets.env"), ("OWNED", self.home / "owned.json")):
            patch = mock.patch.object(mcp, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def servers(self, **servers):
        mcp.SOURCE.write_text(json.dumps({"servers": servers}))

    def test_other_settings_and_servers_stay(self):
        codex, claude, vibe = (mcp.FILES[name][0] for name in ("codex", "claude", "vibe"))
        common.write(codex, '# mine\nmodel = "x"\n\n[mcp_servers.own]\ncommand = "own"\n')
        common.write(claude, '{"theme": "dark"}')
        common.write(vibe, '[[mcp_servers]]\nname = "own"\ntransport = "stdio"\n')
        self.servers(one={"command": ["x"], "agents": ["codex", "claude", "vibe"]})
        mcp.sync()
        self.assertIn("# mine", codex.read_text())
        self.assertIn("[mcp_servers.one]", codex.read_text())
        self.assertEqual(json.loads(claude.read_text())["theme"], "dark")
        self.assertEqual(vibe.read_text().count("[[mcp_servers]]"), 2)
        self.servers()
        mcp.sync()
        self.assertIn("[mcp_servers.own]", codex.read_text())
        self.assertNotIn("one", codex.read_text())
        self.assertEqual(vibe.read_text().count("[[mcp_servers]]"), 1)

    def test_a_server_reaches_named_agents_only(self):
        self.servers(one={"command": ["x"]}, two={"command": ["x"], "agents": ["pi"], "enabled": False})
        self.assertEqual(set(map(tuple, mcp.sync().values())), {()})

    def test_a_secret_is_never_passed_on_the_command_line_of_a_local_server(self):
        mcp.SECRETS.write_text("KEY=hidden\n")
        mcp.SECRETS.chmod(0o600)
        self.servers(one={"command": ["x"], "env": {"KEY": "${KEY}"}, "agents": list(common.AGENTS)})
        mcp.sync()
        for path, _ in mcp.FILES.values():
            self.assertNotIn("hidden", path.read_text())

    def test_mistakes_are_reported(self):
        for server in ({}, {"command": "x y"}, {"command": ["x"], "url": "y"}, {"command": ["x"], "agents": ["nobody"]}):
            self.servers(one=server)
            with self.assertRaises(mcp.Problem):
                mcp.servers()
        for text in ('{"servers": []}', '{"servers": {"one": "x"}}', '{"servers": {"one": {"command": ["x"], "agents": [1]}}}', '[]', '{'):
            mcp.SOURCE.write_text(text)
            with self.assertRaises(mcp.Problem):
                mcp.servers()
        mcp.SECRETS.write_text("KEY=hidden\n")
        mcp.SECRETS.chmod(0o644)
        with self.assertRaises(mcp.Problem):
            mcp.secrets()


    def test_one_agent_with_a_broken_file_does_not_stop_the_others(self):
        common.write(mcp.FILES["claude"][0], "[]")
        common.write(mcp.FILES["opencode"][0], "{ // mine\n}")
        self.servers(one={"command": ["x"], "agents": list(common.AGENTS)})
        with self.assertRaises(mcp.Problem) as raised:
            mcp.sync()
        self.assertEqual(len(str(raised.exception).splitlines()), 2)
        self.assertEqual(mcp.FILES["claude"][0].read_text(), "[]")
        self.assertIn("one", mcp.FILES["gemini"][0].read_text())


class Archive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "dev"
        self.home.mkdir()
        patch = mock.patch.object(common, "HOME", self.home)
        patch.start()
        self.addCleanup(patch.stop)

    def archive(self, *members, end=True):
        stream = io.BytesIO()
        members = [*members, *([(backup.END, tarfile.REGTYPE, b"")] if end else [])]
        with tarfile.open(fileobj=stream, mode="w:gz") as tar:
            for name, kind, value in members:
                info = tarfile.TarInfo(name)
                info.type = kind
                info.mode = 0o444 if kind == tarfile.REGTYPE else 0o500
                if kind == tarfile.REGTYPE:
                    info.size = len(value)
                    tar.addfile(info, io.BytesIO(value))
                else:
                    info.linkname = value
                    tar.addfile(info)
        stream.seek(0)
        return stream

    def test_restore_stays_in_the_home_folder(self):
        file, link, hard = tarfile.REGTYPE, tarfile.SYMTYPE, tarfile.LNKTYPE
        for members in (
            [("etc/passwd", file, b"x")],
            [("dev/../escaped", file, b"x")],
            [("dev/out", link, str(self.home.parent)), ("dev/out/escaped", file, b"x")],
            [("dev/hard", hard, "../etc/passwd")],
        ):
            with self.assertRaises(backup.Problem):
                backup.restore(self.archive(*members))
        self.assertFalse((self.home.parent / "escaped").exists())

    def test_restore_replaces_read_only_files_and_keeps_links(self):
        members = [("dev/repo", tarfile.DIRTYPE, ""), ("dev/repo/object", tarfile.REGTYPE, b"new"), ("dev/tool", tarfile.SYMTYPE, "/opt/tool")]
        for _ in range(2):
            self.assertEqual(backup.restore(self.archive(*members)), 3)
            self.assertEqual((self.home / "repo/object").read_bytes(), b"new")
            self.assertEqual(str((self.home / "tool").readlink()), "/opt/tool")
            self.assertEqual((self.home / "repo").stat().st_mode & 0o777, 0o500)
            (self.home / "repo").chmod(0o700)

    def test_a_cut_off_archive_is_reported(self):
        whole = self.archive(("dev/one", tarfile.REGTYPE, b"1")).getvalue()
        for stream in (self.archive(("dev/one", tarfile.REGTYPE, b"1"), end=False), io.BytesIO(whole[:40]), io.BytesIO(b""), io.BytesIO(b"no archive")):
            with self.assertRaises(backup.Problem):
                backup.restore(stream)

    def test_a_folder_in_the_place_of_a_file_is_kept(self):
        (self.home / "one").mkdir()
        (self.home / "one/newer").write_text("work")
        self.assertEqual(backup.restore(self.archive(("dev/one", tarfile.REGTYPE, b"1"))), 1)
        self.assertEqual((self.home / "one").read_bytes(), b"1")
        self.assertEqual([path.read_text() for path in self.home.glob("one.before-restore-*/newer")], ["work"])

    def test_a_key_that_age_refuses_does_not_end_the_backup(self):
        keys = self.home / "keys"
        good = new_key("ed25519")
        keys.write_text(f"{new_key('rsa', '-b', '1024')}\n{good}\n{new_key('ecdsa')}\n")
        with mock.patch.object(backup, "KEYS", keys):
            self.assertEqual(backup.recipients(), [good])

    def test_rebuildable_folders_are_skipped(self):
        entry = lambda name: backup.included(tarfile.TarInfo(name))  # noqa: E731
        self.assertIsNone(entry("dev/projects/web/node_modules"))
        self.assertIsNone(entry("dev/.cache"))
        self.assertIsNotNone(entry("dev/projects/.cache"))

    def test_a_shrinking_file_keeps_its_announced_size(self):
        self.assertEqual(backup.Padded(io.BytesIO(b"ab"), 4).read(10), b"ab\0\0")


class Redaction(unittest.TestCase):
    def test_tokens_are_hidden_and_text_is_kept(self):
        secrets = ("sk-ant-api03-abcdefgh12345", "ghp_" + "a" * 36, "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abc", "Bearer abcdefghijklmnop1234")
        for secret in secrets:
            self.assertEqual(cli.redact(f"before {secret} after"), "before [redacted] after")
        for text in ("risk-assessment", "task-management", "desk-research-notes"):
            self.assertEqual(cli.redact(text), text)

    def test_the_file_with_a_credential_is_named(self):
        diff = "+++ b/skills/risk-assessment.md\n+the task-management skill\n+++ b/note.md\n+key sk-ant-made-up-0123456789\n"
        self.assertEqual(cli.credentials(diff), ["note.md"])


class Agents(unittest.TestCase):
    def test_an_older_version_stays_until_the_app_changes_its_own(self):
        with tempfile.TemporaryDirectory() as folder:
            agents, commands = Path(folder) / "agents", Path(folder) / "bin"
            lock = {"packages": {"node_modules/@openai/codex": {"version": "0.0.1"}}}
            common.write(agents / "codex/package-lock.json", json.dumps(lock))
            common.write(commands / "codex", "")
            with mock.patch.object(common, "USER_AGENTS", agents), mock.patch.object(common, "USER_BIN", commands):
                common.write(agents / "codex" / cli.REPLACED, common.pinned_version("codex"))
                cli.prepare_agents({})
                self.assertTrue((commands / "codex").exists())
                common.write(agents / "codex" / cli.REPLACED, "0.0.2")
                cli.prepare_agents({})
                self.assertFalse((commands / "codex").exists() or (agents / "codex").exists())

    def test_an_update_without_the_agents_program_keeps_the_old_one(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(common, "USER_AGENTS", Path(folder)), \
                mock.patch.object(cli, "settings", lambda: {"updates": "allowed"}), mock.patch.object(cli.subprocess, "run"):
            common.write(Path(folder) / "omp/old", "")
            with self.assertRaises(cli.Problem):
                cli.npm_install("omp", ["x@1"], lambda target: common.executables("omp", target))
            self.assertTrue((Path(folder) / "omp/old").exists())


unittest.main()
