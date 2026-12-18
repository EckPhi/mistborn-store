import { describe, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { readCompose } from "../scripts/compose";

const root = "apps/coder-dev";
const { document } = readCompose(root);
const services = document.services;
const config = JSON.parse(fs.readFileSync(`${root}/config.json`, "utf8"));
const roles = {
  "coder-dev": "server",
  "coder-dev-bootstrap": "bootstrap",
  "coder-dev-offload": "offload",
};
const image = services["coder-dev"].image;

describe("Coder RunTipi deployment", () => {
  test("pins all configured runtime roles to the same published release", () => {
    expect(image).toMatch(/^ghcr[.]io[/]eckphi[/]coder-platform[/]workspace:v[\d.]+-platform[.]\d+@sha256:[a-f0-9]{64}$/);
    expect(config.version).toBe(image.split("@")[0]?.split(":").at(-1));
    const runtimeRoles = services["coder-dev-assets"] ? { ...roles, "coder-dev-assets": "assets" } : roles;
    for (const [service, role] of Object.entries(runtimeRoles)) {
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
      expect(services["coder-dev-bootstrap"].volumes).toContain("workspace-caches:/caches");
    }
    expect(services["coder-dev-bootstrap"].depends_on["coder-dev"].condition).toBe("service_healthy");
    expect(services["coder-dev-offload"].depends_on["coder-dev-bootstrap"].condition).toBe("service_healthy");
    for (const service of Object.values(services) as Record<string, unknown>[]) {
      expect(service.ports).toBeUndefined();
      expect(service.privileged).toBeUndefined();
    }
  });

  test("preserves persistent volume names and separates socket and repository access", () => {
    expect(document.volumes["workspace-data"].name).toBe("coder-dev-workspaces");
    expect(document.volumes["workspace-caches"].name).toBe("coder-dev-caches");
    expect(services["coder-dev"].volumes).toContain("/var/run/docker.sock:/var/run/docker.sock");
    for (const name of ["coder-dev-bootstrap", "coder-dev-postgres", "coder-dev-assets", "coder-dev-offload"]) {
      if (services[name]) expect(services[name].volumes.join(" ")).not.toContain("docker.sock");
    }
    expect(services["coder-dev-bootstrap"].user).toBe(services["coder-dev-assets"] ? "1000:1000" : "0:0");
    // biome-ignore lint/suspicious/noTemplateCurlyInString: Verify the literal Compose mount.
    expect(services["coder-dev-offload"].volumes).toContain("${APP_DATA_DIR}/bootstrap:/bootstrap:ro");
    expect(Object.keys(services["coder-dev-offload"].environment).join(" ")).not.toContain("ADMIN_PASSWORD");
    // biome-ignore lint/suspicious/noTemplateCurlyInString: Verify the literal RunTipi setting.
    expect(services["coder-dev-offload"].environment.CODER_DEV_OFFLOAD_ENABLED).toBe("${CODER_DEV_OFFLOAD_ENABLED:-false}");
  });
});
