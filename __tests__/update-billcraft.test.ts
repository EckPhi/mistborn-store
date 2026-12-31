import { expect, test } from "bun:test";
import fs from "node:fs";
import { newerVersion, update } from "../scripts/update-billcraft";

const release = (tag_name: string, prerelease = tag_name.includes("-"), draft = false) => ({ tag_name, prerelease, draft });
const releases = ["v2.13.0-dev.99", "v2.12.0", "v2.13.0-dev.412", "v2.9.0"].map((tag) => release(tag));

test("the normal app gets releases only, the test app gets the newest build", () => {
  expect(newerVersion(releases, "2.11.0", false)).toBe("2.12.0");
  expect(newerVersion(releases, "2.12.0", true)).toBe("2.13.0-dev.412");
  // Build numbers are compared as numbers.
  expect(newerVersion(releases, "2.13.0-dev.99", true)).toBe("2.13.0-dev.412");
});

test("a release replaces the test builds before it", () => {
  expect(newerVersion([...releases, release("v2.13.0")], "2.13.0-dev.412", true)).toBe("2.13.0");
  expect(newerVersion([release("v2.13.0"), release("v2.14.0-dev.420")], "2.13.0", true)).toBe("2.14.0-dev.420");
});

test("the apps never go back and skip releases that are not public or stable", () => {
  expect(newerVersion(releases, "2.12.0", false)).toBeNull();
  expect(newerVersion(releases, "2.13.0", true)).toBeNull();
  expect(newerVersion([release("v2.14.0", false, true), release("nightly")], "2.12.0", true)).toBeNull();
  expect(newerVersion([release("v2.14.0", true), release("v2.14.0-rc.1", false)], "2.12.0", false)).toBeNull();
});

test("only the BillCraft image changes", () => {
  for (const app of ["billcraft", "billcraft-dev"]) {
    const compose = fs.readFileSync(`apps/${app}/docker-compose.json`, "utf8");
    const result = update(compose, [release("v999.0.0")], false);
    expect(result?.compose).toContain('"image": "eckphi/billcraft:999.0.0"');
    expect(result?.compose.replace("999.0.0", "")).toBe(compose.replace(/(?<=eckphi\/billcraft:)[^"]+/, ""));
  }
});

test("both apps can run on one server", () => {
  const load = (app: string) => ({
    config: JSON.parse(fs.readFileSync(`apps/${app}/config.json`, "utf8")),
    services: JSON.parse(fs.readFileSync(`apps/${app}/docker-compose.json`, "utf8")).services.map(({ name }: { name: string }) => name),
  });
  const [normal, dev] = [load("billcraft"), load("billcraft-dev")];
  expect(dev.config.port).not.toBe(normal.config.port);
  // Apps share a network, where a service name leads to the container.
  expect(dev.services.filter((name: string) => normal.services.includes(name))).toEqual([]);
});
