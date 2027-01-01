import { expect, test } from "bun:test";
import fs from "node:fs";
import { parse } from "yaml";
import renovate from "../renovate.json";

const read = (file: string) => fs.readFileSync(file, "utf8");
const compose = parse(read("apps/ai-workspace/docker-compose.yml"));
const config = JSON.parse(read("apps/ai-workspace/config.json"));
const catalog = JSON.parse(read("images/ai-workspace/catalog.json"));
const service = compose.services["ai-workspace"];
type Field = { env_variable: string; default?: unknown; required: boolean; options?: { value: string }[] };
const fields: Field[] = config.form_fields;
const field = (name: string) => fields.find((entry) => entry.env_variable === name);

test("the container has no way to the host", () => {
  expect(Object.keys(compose.services)).toEqual(["ai-workspace"]);
  for (const key of ["privileged", "network_mode", "pid", "ipc", "devices", "user"]) expect(service[key]).toBeUndefined();
  expect(service.volumes).toEqual([
    "home:/home/dev",
    "projects:/home/dev/projects",
    "system:/var/lib/ai-workspace",
    "${APP_DATA_DIR}/backups:/backups",
  ]);
  expect(service.cap_drop).toEqual(["ALL"]);
  expect(service.cap_add).toEqual(["NET_ADMIN", "SETPCAP", "AUDIT_WRITE", "CHOWN", "KILL", "SETGID", "SETUID", "SYS_CHROOT"]);
  expect(service.security_opt).toContain("no-new-privileges:true");
  expect(service.read_only).toBe(true);
});

test("it is private by default", () => {
  for (const port of service.ports) expect(port).toStartWith("${AIW_BIND:-127.0.0.1}:");
  expect(field("AIW_BIND")?.default).toBe("127.0.0.1");
  expect(field("AIW_API_BILLING")?.default).toBe(false);
  // Without an internal port, Runtipi adds no route on a domain.
  expect(service["x-runtipi"]).toEqual({ is_main: true });
  expect(config.exposable).toBe(false);
});

test("every setting reaches the app, with the same default on both sides", () => {
  const text = read("apps/ai-workspace/docker-compose.yml");
  const used = new Map([...text.matchAll(/\$\{(AIW_\w+)(?::-([^}]*))?\}/g)].map((match) => [match[1], match[2] ?? ""]));
  expect([...used.keys()].sort()).toEqual(fields.map((entry) => entry.env_variable).sort());
  for (const entry of fields) expect(used.get(entry.env_variable)).toBe(String(entry.default ?? ""));
});

test("proprietary software stays out of the image", () => {
  expect(catalog.agents.claude.bundled).toBe(false);
  expect(read("images/ai-workspace/Dockerfile")).not.toContain("superlogical.com");
});

test("everything is pinned with a checksum", () => {
  for (const name of Object.keys(catalog.agents).filter((name) => catalog.agents[name].npm)) {
    const lock = JSON.parse(read(`images/ai-workspace/agents/${name}/package-lock.json`));
    for (const [path, entry] of Object.entries<{ integrity?: string }>(lock.packages)) if (path) expect(entry.integrity).toBeString();
    const wanted = JSON.parse(read(`images/ai-workspace/agents/${name}/package.json`));
    for (const version of Object.values<string>({ ...wanted.dependencies, ...wanted.optionalDependencies }))
      expect(version).toMatch(/^\d+\.\d+\.\d+$/);
  }
  expect(read("images/ai-workspace/agents/vibe/requirements.txt")).toContain("--hash=sha256:");
  for (const sum of Object.values(catalog.rex.sha256)) expect(sum).toMatch(/^[0-9a-f]{64}$/);
});

test("updates wait for a review", () => {
  const labels = renovate.packageRules.filter((rule) => rule.addLabels?.some((label) => label.startsWith("automerge")));
  for (const rule of labels) expect(rule.matchFileNames?.some((file) => file === "!images/**" || file === "images/erpnext/Dockerfile")).toBe(true);
  const own = renovate.packageRules.find((rule) => rule.matchPackageNames?.includes("ghcr.io/eckphi/ai-workspace"));
  expect(own?.enabled).toBe(false);
});
