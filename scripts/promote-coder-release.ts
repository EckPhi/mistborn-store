import fs from "node:fs/promises";
import { parse, stringify } from "yaml";

const app = "apps/coder-dev";
const versionPattern = /^v(\d+)\.(\d+)\.(\d+)-platform\.(\d+)$/;
const imagePrefix = "ghcr.io/eckphi/coder-platform/workspace:";
const roles = { "coder-dev": "server", "coder-dev-bootstrap": "bootstrap", "coder-dev-offload": "offload" } as const;

type AppConfig = { version: string; tipi_version: number; updated_at: number };
type Service = { image: string; command: string[]; user?: string; volumes: string[]; depends_on: Record<string, unknown> };
type Compose = { services: Record<string, Service> };

export function promote(release: Record<string, unknown>, config: AppConfig, compose: Compose) {
  const version = typeof release.version === "string" ? release.version : "";
  const match = versionPattern.exec(version);
  const checks = release.checks as { ci?: boolean; disposable_pilot?: boolean } | undefined;
  if (
    !match ||
    checks?.ci !== true ||
    checks.disposable_pilot !== true ||
    typeof release.commit !== "string" ||
    !/^[a-f0-9]{40}$/.test(release.commit) ||
    typeof release.image !== "string" ||
    !release.image.startsWith(`${imagePrefix}${version}@`) ||
    !/^sha256:[a-f0-9]{64}$/.test(release.image.split("@")[1] ?? "") ||
    release.image.split("@").length !== 2
  ) {
    throw new Error("Coder release has no valid immutable image and pilot/CI attestation");
  }

  const previous = versionPattern.exec(config.version);
  if (!previous) throw new Error("Install the Coder Platform wiring before enabling release promotion");
  const order = match.slice(1).map(Number);
  const old = previous.slice(1).map(Number);
  const difference = order.map((part, index) => part - old[index]).find((part) => part !== 0) ?? 0;
  if (difference < 0) return false;
  if (difference === 0) {
    if (compose.services["coder-dev"].image !== release.image) throw new Error("Published Coder release digest changed");
    return false;
  }

  const services = compose.services;
  for (const [service, role] of Object.entries(roles)) {
    if (services[service]?.command?.[0] !== role) throw new Error(`Unexpected Coder service wiring for ${service}`);
    services[service].image = release.image;
  }
  if (services["coder-dev-assets"]) {
    delete services["coder-dev-assets"];
    delete services["coder-dev"].depends_on["coder-dev-assets"];
    // biome-ignore lint/suspicious/noTemplateCurlyInString: RunTipi expands these mounts.
    services["coder-dev"].volumes.push("${APP_DATA_DIR}/runtime:/runtime");
    services["coder-dev-bootstrap"].user = "0:0";
    // biome-ignore lint/suspicious/noTemplateCurlyInString: RunTipi expands this mount.
    services["coder-dev-bootstrap"].volumes.push("workspace-caches:/caches", "${APP_DATA_DIR}/offload:/offload");
  }
  config.version = version;
  config.tipi_version += 1;
  config.updated_at = Date.now() - 1;
  return true;
}

if (import.meta.main) {
  const release = JSON.parse(await fs.readFile(process.argv[2], "utf8"));
  const configPath = `${app}/config.json`;
  const composePath = `${app}/docker-compose.yml`;
  const config = JSON.parse(await fs.readFile(configPath, "utf8"));
  const compose = parse(await fs.readFile(composePath, "utf8"));
  if (promote(release, config, compose)) {
    await fs.writeFile(configPath, `${JSON.stringify(config, null, 2)}\n`);
    await fs.writeFile(composePath, stringify(compose, { lineWidth: 0 }));
    const promoted = { ...release, store_revision: config.tipi_version };
    await fs.writeFile(`${app}/release.json`, `${JSON.stringify(promoted, null, 2)}\n`);
  }
}
