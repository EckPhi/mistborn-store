import { describe, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { readCompose } from "../scripts/compose";

const root = "apps/coder-dev";
const { document } = readCompose(root);
const services = document.services;
const release = JSON.parse(fs.readFileSync(`${root}/release.json`, "utf8"));
const config = JSON.parse(fs.readFileSync(`${root}/config.json`, "utf8"));
const server = services["coder-dev"];
const offload = services["coder-dev-offload"];
const bootstrap = services["coder-dev-bootstrap"];
const assets = services["coder-dev-assets"];
const roles = {
  "coder-dev": "server",
  "coder-dev-offload": "offload",
  ...(bootstrap && { "coder-dev-bootstrap": "bootstrap" }),
  ...(assets && { "coder-dev-assets": "assets" }),
};
const image = services["coder-dev"].image;

describe("Coder RunTipi deployment", () => {
  test("pins all configured runtime roles to the same published release", () => {
    expect(image).toMatch(/^ghcr[.]io[/]eckphi[/]coder-platform[/]workspace:v[\d.]+-platform[.]\d+@sha256:[a-f0-9]{64}$/);
    expect(config.version).toBe(image.split("@")[0]?.split(":").at(-1));
    expect(image).toBe(release.image);
    if (release.layout === "embedded-bootstrap") {
      expect(Object.keys(services).sort()).toEqual(["coder-dev", "coder-dev-offload", "coder-dev-postgres"]);
    }
    for (const [service, role] of Object.entries(roles)) {
      expect(services[service].image).toBe(image);
      expect(services[service].command).toEqual([role]);
      expect(services[service].entrypoint).toBeUndefined();
    }
    expect(services["coder-dev-postgres"].image).toMatch(/^postgres:\d+\.\d+-bookworm$/);
  });

  test("pulls the pinned runtime and checks its installation contract in CI", () => {
    if (!process.env.CI) return;
    const smoke = spawnSync(
      "docker",
      [
        "run",
        "--rm",
        "--entrypoint",
        "/bin/sh",
        image,
        "-ec",
        "/opt/coder version; kopia --version; test -r /opt/coder-platform/template/image-lock.json",
      ],
      { encoding: "utf8", timeout: 600_000 },
    );
    if (smoke.status !== 0) console.error(smoke.stderr || smoke.stdout);
    expect(smoke.status).toBe(0);
  }, 620_000);

  test("routes only Coder and gates dependent services on readiness", () => {
    expect(services["coder-dev"]["x-runtipi"]).toEqual({ is_main: true, internal_port: 7080 });
    expect(services["coder-dev"].depends_on["coder-dev-postgres"].condition).toBe("service_healthy");
    if (services["coder-dev-assets"]) {
      expect(services["coder-dev"].depends_on["coder-dev-assets"].condition).toBe("service_healthy");
      expect(services["coder-dev-assets"].network_mode).toBe("none");
    } else {
      expect(services["coder-dev"].depends_on["coder-dev-assets"]).toBeUndefined();
      // biome-ignore lint/suspicious/noTemplateCurlyInString: RunTipi expands the runtime mount.
      expect(services["coder-dev"].volumes).toContain("${APP_DATA_DIR}/runtime:/runtime");
      expect((bootstrap ?? server).volumes).toContain("workspace-caches:/caches");
    }
    if (bootstrap) {
      expect(bootstrap.depends_on["coder-dev"].condition).toBe("service_healthy");
      expect(offload.depends_on["coder-dev-bootstrap"].condition).toBe("service_healthy");
    } else {
      expect(offload.depends_on).toEqual({ "coder-dev": { condition: "service_healthy" } });
      expect(server.healthcheck.test.join(" ")).toContain("test -f /tmp/ready && curl");
      expect(server.volumes.join(" ")).not.toContain(":/offload");
      expect(server.stop_grace_period).toBe("32m");
    }
    for (const service of Object.values(services) as Record<string, unknown>[]) {
      expect(service.ports).toBeUndefined();
      expect(service.privileged).toBeUndefined();
    }
  });

  test("passes optional S3 settings only to the offload worker", () => {
    const prefix = "CODER_DEV_OFFLOAD_S3_";
    for (const suffix of ["BUCKET", "PREFIX", "ENDPOINT", "REGION", "ACCESS_KEY", "SECRET_KEY", "PASSWORD", "CREATE"]) {
      const field = config.form_fields.find(({ env_variable }: { env_variable: string }) => env_variable === prefix + suffix);
      expect(field?.required).toBe(false);
      if (["ACCESS_KEY", "SECRET_KEY", "PASSWORD"].includes(suffix)) expect(field.type).toBe("password");
      if (suffix === "CREATE") expect(field.default).toBe("false");
      const fallback = suffix === "CREATE" ? "false" : "";
      expect(offload.environment[prefix + suffix]).toBe(`\${${prefix}${suffix}:-${fallback}}`);
    }
    for (const [name, service] of Object.entries(services)) {
      if (name === "coder-dev-offload") continue;
      const environment = (service as { environment?: Record<string, string> }).environment ?? {};
      expect(Object.keys(environment).some((key) => key.startsWith(prefix))).toBe(false);
    }
    expect(config.form_fields.find(({ env_variable }: { env_variable: string }) => env_variable === "CODER_DEV_OFFLOAD_ENABLED").default).toBe(
      "false",
    );
  });

  test("preserves persistent volume names and separates socket and repository access", () => {
    expect(document.volumes["workspace-data"].name).toBe("coder-dev-workspaces");
    expect(document.volumes["workspace-caches"].name).toBe("coder-dev-caches");
    expect(services["coder-dev"].volumes).toContain("/var/run/docker.sock:/var/run/docker.sock");
    expect(server.environment.CODER_CACHE_DIRECTORY).toBe("/tmp/coder-server-cache");
    expect(server.volumes.some((volume: string) => volume.includes(":/tmp"))).toBe(false);
    for (const name of ["coder-dev-bootstrap", "coder-dev-postgres", "coder-dev-assets", "coder-dev-offload"]) {
      if (services[name]) expect(services[name].volumes.join(" ")).not.toContain("docker.sock");
    }
    expect((bootstrap ?? server).user).toBe(assets ? "1000:1000" : "0:0");
    // biome-ignore lint/suspicious/noTemplateCurlyInString: Verify the literal Compose mount.
    expect(services["coder-dev-offload"].volumes).toContain("${APP_DATA_DIR}/bootstrap:/bootstrap:ro");
    expect(Object.keys(services["coder-dev-offload"].environment).join(" ")).not.toContain("ADMIN_PASSWORD");
    // biome-ignore lint/suspicious/noTemplateCurlyInString: Verify the literal RunTipi setting.
    expect(services["coder-dev-offload"].environment.CODER_DEV_OFFLOAD_ENABLED).toBe("${CODER_DEV_OFFLOAD_ENABLED:-false}");
  });
});
