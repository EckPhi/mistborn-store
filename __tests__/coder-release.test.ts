import { expect, test } from "bun:test";
import { promote } from "../scripts/promote-coder-release";

const imagePrefix = "ghcr.io/eckphi/coder-platform/workspace:";
const release = {
  version: "v2.36.6-platform.2",
  image: `${imagePrefix}v2.36.6-platform.2@sha256:${"a".repeat(64)}`,
  commit: "a".repeat(40),
  checks: { ci: true, disposable_pilot: true },
};
const service = (role: string) => ({
  image: `${imagePrefix}v2.36.6-platform.1@sha256:${"b".repeat(64)}`,
  command: [role],
  user: "1000:1000",
  volumes: ["workspace-data:/workspaces"],
  depends_on: { "coder-dev-assets": { condition: "service_healthy" } },
});
const fixture = () => ({
  config: { version: "v2.36.6-platform.1", tipi_version: 83, updated_at: 1 },
  compose: {
    services: {
      "coder-dev": service("server"),
      "coder-dev-bootstrap": service("bootstrap"),
      "coder-dev-offload": service("offload"),
      "coder-dev-assets": service("assets"),
      "coder-dev-postgres": { ...service("postgres"), image: "postgres:17.11-bookworm" },
    },
  },
});

test("promotes a gated release once, removes the assets service and preserves PostgreSQL", () => {
  const { config, compose } = fixture();
  expect(promote(release, config, compose)).toBe(true);
  expect(config).toMatchObject({ version: release.version, tipi_version: 84 });
  expect(compose.services["coder-dev-assets"]).toBeUndefined();
  expect(compose.services["coder-dev"].depends_on["coder-dev-assets"]).toBeUndefined();
  expect(compose.services["coder-dev-bootstrap"].user).toBe("0:0");
  expect(compose.services["coder-dev-bootstrap"].volumes).toContain("workspace-caches:/caches");
  expect(compose.services["coder-dev-postgres"].image).toBe("postgres:17.11-bookworm");
  expect(promote(release, config, compose)).toBe(false);
  expect(config.tipi_version).toBe(84);
});

test("rejects a release without a successful pilot or with a mismatched runtime tag", () => {
  const { config, compose } = fixture();
  expect(() => promote({ ...release, checks: { ci: true } }, config, compose)).toThrow();
  expect(() => promote({ ...release, image: compose.services["coder-dev"].image }, config, compose)).toThrow();
  expect(config.tipi_version).toBe(83);
});
