import { afterEach, describe, expect, test } from "bun:test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import renovate from "../renovate.json";
import { imageApps, imageRef, updateApp, updateConnector } from "../scripts/erp-images";

const folders: string[] = [];
/** A store with one app, which has not been updated for its image yet. */
function store() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "erp-images-"));
  folders.push(root);
  for (const folder of ["images/erpnext", "apps/erpnext"]) fs.mkdirSync(path.join(root, folder), { recursive: true });
  fs.writeFileSync(
    path.join(root, "images/erpnext/Dockerfile"),
    `FROM busybox:1 AS build\nFROM frappe/erpnext:v1.2.3\nARG BILLCRAFT_COMMIT=${"a".repeat(40)}\n`,
  );
  fs.writeFileSync(
    path.join(root, "apps/erpnext/docker-compose.yml"),
    "services:\n  erpnext:\n    image: ghcr.io/eckphi/erpnext:old\n    x-runtipi:\n      is_main: true\n  worker:\n    image: ghcr.io/eckphi/erpnext:old\n  db:\n    image: mariadb:1\n",
  );
  fs.writeFileSync(path.join(root, "apps/erpnext/config.json"), JSON.stringify({ id: "erpnext", tipi_version: 4, version: "old", updated_at: 1 }));
  return root;
}
afterEach(() => {
  for (const folder of folders.splice(0)) fs.rmSync(folder, { recursive: true });
});

describe("ERP images", () => {
  test.each(imageApps)("%s uses the image built from its folder; run `bun scripts/erp-images.ts update <app>`", (app) => {
    const compose = fs.readFileSync(`apps/${app}/docker-compose.yml`, "utf8");
    const used = new Set(compose.match(/ghcr\.io\/eckphi\/\S+/g));
    expect([...used]).toEqual([imageRef(app)]);
    expect(JSON.parse(fs.readFileSync(`apps/${app}/config.json`, "utf8")).version).toBe(imageRef(app).split(":")[1]);
  });

  test("a new connector gives a new tag and one app update", () => {
    const root = store();
    updateApp("erpnext", root);
    const before = imageRef("erpnext", root);
    expect(before).toMatch(/^ghcr\.io\/eckphi\/erpnext:v1\.2\.3-[0-9a-f]{8}$/);
    expect(updateConnector("erpnext", "b".repeat(40), root)).toBe(true);
    const after = imageRef("erpnext", root);
    expect(after).not.toBe(before);
    const compose = fs.readFileSync(path.join(root, "apps/erpnext/docker-compose.yml"), "utf8");
    expect(compose.split(after)).toHaveLength(3);
    expect(compose).toContain("image: mariadb:1");
    const config = JSON.parse(fs.readFileSync(path.join(root, "apps/erpnext/config.json"), "utf8"));
    expect(config).toMatchObject({ tipi_version: 6, version: after.split(":")[1] });
    expect(updateConnector("erpnext", "b".repeat(40), root)).toBe(false);
  });

  test("rejects anything but a full commit", () => {
    expect(() => updateConnector("erpnext", "main", store())).toThrow();
  });

  test("Renovate finds the base images", () => {
    const manager = renovate.customManagers.find((entry) => entry.managerFilePatterns.some((pattern) => pattern.includes("images/")));
    const pattern = new RegExp(manager?.matchStrings[0] ?? "", "g");
    const found = imageApps.flatMap((app) =>
      [...fs.readFileSync(`images/${app}/Dockerfile`, "utf8").matchAll(pattern)].map((match) => match.groups?.depName),
    );
    expect(found).toEqual(["frappe/erpnext", "busybox", "odoo", "golang", "rust", "node"]);
  });
});
