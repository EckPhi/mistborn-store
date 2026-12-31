import { spawnSync } from "node:child_process";
import fs from "node:fs/promises";

type Release = { tag_name: string; draft: boolean; prerelease: boolean };

const versionPattern = /^v(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)$/;
const imagePattern = /("image": "eckphi\/billcraft:)([^"@]+)(")/;

/** The highest published version, or null if none is higher than the current one. */
export function newerVersion(releases: Release[], current: string, testBuilds: boolean) {
  const versions = releases
    .filter((release) => !release.draft && (testBuilds || !release.prerelease))
    .map((release) => versionPattern.exec(release.tag_name)?.[1])
    .filter((version): version is string => version !== undefined && (testBuilds || !version.includes("-")));
  const highest = versions.sort(Bun.semver.order).at(-1);
  return highest && Bun.semver.order(highest, current) > 0 ? highest : null;
}

/** Points a Compose file at a newer version. Returns the new content, or null if there is none. */
export function update(compose: string, releases: Release[], testBuilds: boolean) {
  const current = imagePattern.exec(compose)?.[2];
  if (!current) throw new Error("No eckphi/billcraft image found");
  const version = newerVersion(releases, current, testBuilds);
  return version && { version, compose: compose.replace(imagePattern, `$1${version}$3`) };
}

if (import.meta.main) {
  // The newest releases as GitHub's API lists them.
  const releases = JSON.parse(await fs.readFile(process.argv[2], "utf8")) as Release[];
  for (const app of ["billcraft", "billcraft-dev"]) {
    const file = `apps/${app}/docker-compose.json`;
    const result = update(await fs.readFile(file, "utf8"), releases, app === "billcraft-dev");
    if (!result) continue;
    await fs.writeFile(file, result.compose);
    const { status } = spawnSync(process.execPath, ["scripts/update-config.ts", file, result.version], { stdio: "inherit" });
    if (status !== 0) process.exit(1);
    console.log(`${app} ${result.version}`);
  }
}
