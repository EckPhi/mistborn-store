import fs from "node:fs/promises";
import path from "node:path";
import { parse } from "yaml";

const packageFile = process.argv[2];
const newVersion = process.argv[3];

type AppConfig = {
  id: string;
  tipi_version: number;
  version: string;
  updated_at: number;
};

const updateAppConfig = async (packageFile: string, newVersion: string) => {
  try {
    if (packageFile.startsWith("apps/mlflow/") || packageFile.startsWith("apps/omnigent/") || packageFile === "scripts/platform/mlflow.compose.yml") {
      const { spawnSync } = await import("node:child_process");
      const result = spawnSync("python3", ["scripts/platform/update.py", packageFile], { stdio: "inherit" });
      if (result.status !== 0) process.exit(result.status ?? 1);
      return;
    }
    if (packageFile.startsWith("apps/coder-dev/") || packageFile === "scripts/coder-dev/compose.template.yml") {
      const { spawnSync } = await import("node:child_process");
      const result = spawnSync("python3", ["scripts/coder-dev/update.py", packageFile], { stdio: "inherit" });
      if (result.status !== 0) process.exit(result.status ?? 1);
      return;
    }
    const packageRoot = path.dirname(packageFile);
    const configPath = path.join(packageRoot, "config.json");

    const config = await fs.readFile(configPath, "utf-8");
    const configParsed = JSON.parse(config) as AppConfig;

    let appVersion = newVersion;
    if (["docker-compose.json", "docker-compose.yml"].includes(path.basename(packageFile))) {
      const source = await fs.readFile(packageFile, "utf-8");
      const isJson = packageFile.endsWith(".json");
      const compose = isJson ? JSON.parse(source) : parse(source);
      type Service = { name?: string; image: string; isMain?: boolean; "x-runtipi"?: { is_main?: boolean } };
      const services = Object.values(compose.services) as Service[];
      const mainServices = services.filter((service) => (isJson ? service.isMain : service["x-runtipi"]?.is_main));
      // Some published legacy apps have no main marker. Use the only service
      // or the service named after the app when there are sidecars.
      if (isJson && mainServices.length === 0) {
        mainServices.push(...(services.length === 1 ? services : services.filter((service) => service.name === configParsed.id)));
      }
      const [mainService] = mainServices;
      if (!mainService || mainServices.length !== 1) throw new Error("Expected exactly one main service");
      // Renovate's newVersion may belong to a sidecar. The displayed app version
      // always follows the main image, while every dependency update bumps Tipi.
      const [image = ""] = mainService.image.split("@", 1);
      const tagSeparator = image.lastIndexOf(":");
      if (tagSeparator <= image.lastIndexOf("/") || tagSeparator === image.length - 1) {
        throw new Error("Main service image must have an explicit version tag");
      }
      appVersion = image.slice(tagSeparator + 1);
    }

    configParsed.tipi_version += 1;
    configParsed.version = appVersion;
    configParsed.updated_at = Date.now();

    await fs.writeFile(configPath, JSON.stringify(configParsed, null, 2));
  } catch (e) {
    console.error(`Failed to update app config, error: ${e}`);
    process.exitCode = 1;
  }
};

if (!packageFile || !newVersion) {
  console.error("Usage: node update-config.js <packageFile> <newVersion>");
  process.exit(1);
}
updateAppConfig(packageFile, newVersion);
