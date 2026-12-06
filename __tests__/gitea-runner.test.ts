import { afterEach, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parse } from "yaml";

const directories: string[] = [];
afterEach(() => {
  for (const directory of directories.splice(0)) fs.rmSync(directory, { recursive: true, force: true });
});

// Exercise the shipped startup command at the process boundary, with an offline
// runner stand-in that deliberately prints its input secret during registration.
const fixture = () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "gitea-runner-"));
  directories.push(directory);
  fs.writeFileSync(
    path.join(directory, "gitea-runner"),
    `#!/bin/sh
case "$1" in
  register)
    printf '%s\\n' "$GITEA_RUNNER_REGISTRATION_TOKEN"
    printf '%s\\n' "$GITEA_RUNNER_REGISTRATION_TOKEN" >&2
    test "\${FAIL_REGISTRATION:-0}" = 0 || exit 1
    printf 'registered-identity' > .runner
    printf 'register\\n' >> calls
    ;;
  daemon)
    test -z "\${GITEA_RUNNER_REGISTRATION_TOKEN:-}" || exit 9
    test -s .runner || exit 10
    printf 'daemon\\n' >> calls
    ;;
esac
`,
    { mode: 0o755 },
  );
  const compose = parse(fs.readFileSync("apps/gitea-runner/docker-compose.yml", "utf8"));
  const command = compose.services["gitea-runner"].command[0].replaceAll("$$", "$");
  const start = (extra: Record<string, string> = {}) =>
    spawnSync("/bin/sh", ["-ec", command], {
      cwd: directory,
      encoding: "utf8",
      env: {
        ...process.env,
        PATH: `${directory}:${process.env.PATH}`,
        GITEA_INSTANCE_URL: "https://git.example.test",
        GITEA_RUNNER_NAME: "test runner",
        GITEA_RUNNER_LABELS: "ubuntu-latest:docker://example/job:1.0.0",
        GITEA_RUNNER_REGISTRATION_TOKEN: "offline-secret-sentinel",
        ...extra,
      },
    });
  return { directory, start };
};

test("first boot registers without logging secrets; restart preserves identity and skips registration", () => {
  const { directory, start } = fixture();
  const first = start();
  expect(first.status).toBe(0);
  expect(first.stdout + first.stderr).not.toContain("offline-secret-sentinel");
  const state = fs.readFileSync(path.join(directory, ".runner"), "utf8");
  const second = start({ GITEA_RUNNER_REGISTRATION_TOKEN: "" });
  expect(second.status).toBe(0);
  expect(fs.readFileSync(path.join(directory, ".runner"), "utf8")).toBe(state);
  expect(fs.readFileSync(path.join(directory, "calls"), "utf8")).toBe("register\ndaemon\ndaemon\n");
  expect(parse(fs.readFileSync(path.join(directory, "config.yaml"), "utf8")).container.docker_host).toBe("-");
});

test("failed registration stops before daemon and suppresses stdout and stderr secrets", () => {
  const { directory, start } = fixture();
  const result = start({ FAIL_REGISTRATION: "1" });
  expect(result.status).not.toBe(0);
  expect(result.stdout + result.stderr).not.toContain("offline-secret-sentinel");
  expect(result.stderr).toContain("Registration failed");
  expect(fs.existsSync(path.join(directory, "calls"))).toBe(false);
});

test("headless runner uses persistent private DinD without publishing ports or mounting the host socket", () => {
  const compose = parse(fs.readFileSync("apps/gitea-runner/docker-compose.yml", "utf8"));
  const runner = compose.services["gitea-runner"];
  const docker = compose.services.docker;
  expect(runner["x-runtipi"]).toEqual({ is_main: true });
  expect(docker.privileged).toBe(true);
  expect(runner.privileged).toBeUndefined();
  expect(docker.command).toEqual(["dockerd", "--host=unix:///runner-socket/docker.sock", "--group=0"]);
  expect(runner.depends_on.docker.condition).toBe("service_healthy");
  for (const service of [runner, docker]) {
    expect(service.ports).toBeUndefined();
    expect(service.network_mode).toBeUndefined();
    expect(service.volumes.some((volume: string) => volume.startsWith("/var/run/docker.sock:"))).toBe(false);
    expect(service.volumes.some((volume: string) => volume.endsWith(":/runner-socket"))).toBe(true);
  }
  expect(runner.volumes.some((volume: string) => volume.endsWith("/runner:/data"))).toBe(true);
  expect(docker.volumes.some((volume: string) => volume.endsWith("/docker:/var/lib/docker"))).toBe(true);
  const config = JSON.parse(fs.readFileSync("apps/gitea-runner/config.json", "utf8"));
  expect(config.no_gui).toBe(true);
  expect(config.exposable).toBe(false);
  expect(config.form_fields.find((field: { env_variable: string }) => field.env_variable === "GITEA_RUNNER_TOKEN").type).toBe("password");
});
