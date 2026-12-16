import { afterEach, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const directories: string[] = [];
afterEach(() => {
  for (const directory of directories.splice(0)) fs.rmSync(directory, { recursive: true, force: true });
});

// Catch dependency versions overwriting the main app version at the Renovate CLI boundary.
for (const format of ["json", "yml"]) {
  for (const dependencyVersion of ["29.10.2", "6.2.0"]) {
    test(`${format}: dependency ${dependencyVersion} uses main image version and increments update counter`, () => {
      const directory = fs.mkdtempSync(path.join(os.tmpdir(), "update-config-"));
      directories.push(directory);
      const configPath = path.join(directory, "config.json");
      fs.writeFileSync(configPath, JSON.stringify({ version: "6.1.0", tipi_version: 3, updated_at: 1 }));
      const composePath = path.join(directory, `docker-compose.${format}`);
      fs.writeFileSync(
        composePath,
        format === "json"
          ? JSON.stringify({
              services: [
                { name: "docker", image: "docker:29.10.2-dind" },
                { name: "runner", image: "registry.example.test:5000/gitea/runner:6.2.0", isMain: true },
              ],
            })
          : "x-runtipi:\n  schema_version: 2\nservices:\n  docker:\n    image: docker:29.10.2-dind\n  runner:\n    image: registry.example.test:5000/gitea/runner:6.2.0\n    x-runtipi:\n      is_main: true\n",
      );
      const before = Date.now();
      const result = spawnSync(process.execPath, ["scripts/update-config.ts", composePath, dependencyVersion], { encoding: "utf8" });
      expect(result.status).toBe(0);
      const config = JSON.parse(fs.readFileSync(configPath, "utf8"));
      expect(config.version).toBe("6.2.0");
      expect(config.tipi_version).toBe(4);
      expect(config.updated_at).toBeGreaterThanOrEqual(before);
      expect(config.updated_at).toBeLessThanOrEqual(Date.now());
    });
  }
}

test.each([
  {
    id: "go2rtc",
    services: [{ name: "go2rtc", image: "alexxit/go2rtc:1.11.0", networkMode: "host" }],
    expectedVersion: "1.11.0",
  },
  {
    id: "home-assistant",
    services: [
      { name: "filebrowser", image: "filebrowser/filebrowser:2.55.0" },
      { name: "home-assistant", image: "ghcr.io/home-assistant/home-assistant:2026.12.0", networkMode: "host" },
    ],
    expectedVersion: "2026.12.0",
  },
])("legacy app $id updates its metadata without a main marker", ({ id, services, expectedVersion }) => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "update-config-"));
  directories.push(directory);
  const configPath = path.join(directory, "config.json");
  fs.writeFileSync(configPath, JSON.stringify({ id, version: "old", tipi_version: 3, updated_at: 1 }));
  const composePath = path.join(directory, "docker-compose.json");
  fs.writeFileSync(composePath, JSON.stringify({ services }));

  const result = spawnSync(process.execPath, ["scripts/update-config.ts", composePath, "2.55.0"], { encoding: "utf8" });
  expect(result.status).toBe(0);
  expect(JSON.parse(fs.readFileSync(configPath, "utf8"))).toMatchObject({ version: expectedVersion, tipi_version: 4 });
});
