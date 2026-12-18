import { describe, expect, test } from "bun:test";
import { readCompose } from "../scripts/compose";

const { document } = readCompose("apps/kopia");
const service = document.services.kopia;

describe("Kopia Coder backup boundary", () => {
  test("reads the existing workspace volume without exposing host files or caches", () => {
    expect(document.volumes["workspace-data"]).toEqual({ external: true, name: "coder-dev-workspaces" });
    expect(service.volumes).toContain("workspace-data:/data/workspaces:ro");
    expect(service.volumes.join(" ")).not.toMatch(/docker\.sock|coder-dev-caches|\/var\/lib\/docker/);
    expect(service.volumes).toContain("restore-data:/restore");
    expect(service.volumes).toContain("kopia-cache:/app/cache");
    expect(service["x-runtipi"]).toEqual({ is_main: true, internal_port: 51515 });
    expect(service.ports).toBeUndefined();
    expect(service.privileged).toBeUndefined();
  });

  test("keeps authentication, stable source identity and persistent rclone credentials", () => {
    expect(service.hostname).toBe("coder-workspace-backup");
    expect(service.command).toContain("--server-username=kopia");
    // biome-ignore lint/suspicious/noTemplateCurlyInString: Verify literal Compose interpolation.
    expect(service.command).toContain("--server-password=${KOPIA_UI_PASSWORD}");
    expect(service.command.join(" ")).not.toMatch(/disable-csrf|unauthenticated/);
    expect(service.environment.RCLONE_CONFIG).toBe("/app/rclone/rclone.conf");
    // biome-ignore lint/suspicious/noTemplateCurlyInString: Verify literal Compose interpolation.
    expect(service.volumes).toContain("${APP_DATA_DIR}/rclone:/app/rclone");
  });

  test("gives the platform bootstrap time to stop workspaces without mounting app-data snapshots", () => {
    const { document: coder } = readCompose("apps/coder-dev");
    const bootstrap = coder.services["coder-dev-bootstrap"] ?? coder.services["coder-dev"];
    expect(bootstrap.volumes).toContain("workspace-data:/workspaces");
    expect(bootstrap.volumes.join(" ")).not.toMatch(/legacy-workspaces|snapshots/);
    expect(bootstrap.stop_grace_period).toBe(coder.services["coder-dev-bootstrap"] ? "30m" : "32m");
  });
});
