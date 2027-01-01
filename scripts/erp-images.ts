// Keeps the apps whose images this repository builds on the image of images/<app>.
//
//   bun scripts/erp-images.ts ref <app>                 prints the image that belongs to images/<app>
//   bun scripts/erp-images.ts update <app>              points the app at that image
//   bun scripts/erp-images.ts connector <app> <commit>  takes over a new BillCraft connector, then updates the app
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

export const imageApps = ["erpnext", "odoo-community", "ai-workspace"];

/** The image is named after its content, so a tag never changes its meaning. */
export function imageRef(app: string, root = ".") {
  const folder = path.join(root, "images", app);
  const hash = createHash("sha256");
  const files = (fs.readdirSync(folder, { recursive: true }) as string[]).filter(
    (file) => !/\.md$|(^|\/)__pycache__(\/|$)/.test(file) && fs.statSync(path.join(folder, file)).isFile(),
  );
  for (const file of files.sort()) {
    const content = fs.readFileSync(path.join(folder, file));
    hash.update(`${file}\0${content.length}\0`).update(content);
  }
  // An image with a version of its own has a VERSION file. The others go by their base image.
  const own = path.join(folder, "VERSION");
  const bases = [...fs.readFileSync(path.join(folder, "Dockerfile"), "utf8").matchAll(/^FROM (?:--\S+ )*[^\s:]+:(\S+)/gm)];
  const version = fs.existsSync(own) ? fs.readFileSync(own, "utf8").trim() : bases.at(-1)?.[1];
  if (!version) throw new Error(`No pinned base image in images/${app}/Dockerfile`);
  return `ghcr.io/eckphi/${app}:${version}-${hash.digest("hex").slice(0, 8)}`;
}

/** Returns whether the app changed. */
export function updateApp(app: string, root = ".") {
  const file = path.join(root, "apps", app, "docker-compose.yml");
  const compose = fs.readFileSync(file, "utf8");
  const ref = imageRef(app, root);
  const updated = compose.replace(/^(\s+image: )ghcr\.io\/eckphi\/([^\s:]+):\S+$/gm, (line, key, name) => (name === app ? key + ref : line));
  if (!updated.includes(`image: ${ref}\n`)) throw new Error(`apps/${app} does not use the image of images/${app}`);
  if (updated === compose) return false;
  fs.writeFileSync(file, updated);
  const tag = ref.slice(ref.lastIndexOf(":") + 1);
  const script = path.join(import.meta.dir, "update-config.ts");
  const { status } = spawnSync(process.execPath, [script, file, tag], { stdio: "inherit" });
  if (status !== 0) throw new Error(`Could not update apps/${app}/config.json`);
  return true;
}

export function updateConnector(app: string, commit: string, root = ".") {
  if (!/^[0-9a-f]{40}$/.test(commit)) throw new Error(`Not a commit: ${commit}`);
  const file = path.join(root, "images", app, "Dockerfile");
  const dockerfile = fs.readFileSync(file, "utf8");
  const pin = /^(ARG BILLCRAFT_COMMIT=)[0-9a-f]{40}$/m;
  if (!pin.test(dockerfile)) throw new Error(`No BILLCRAFT_COMMIT in images/${app}/Dockerfile`);
  fs.writeFileSync(file, dockerfile.replace(pin, `$1${commit}`));
  return updateApp(app, root);
}

if (import.meta.main) {
  const [command, app = "", commit = ""] = process.argv.slice(2);
  if (!imageApps.includes(app)) throw new Error(`Expected one of: ${imageApps.join(", ")}`);
  if (command === "ref") console.log(imageRef(app));
  else if (command === "update") updateApp(app);
  else if (command === "connector") updateConnector(app, commit);
  else throw new Error("Expected ref, update or connector");
}
