import { expect, test } from "bun:test";
import fs from "node:fs";
import { parse } from "yaml";
import renovate from "../renovate.json";

const compose = parse(fs.readFileSync("apps/rex/docker-compose.yml", "utf8"));
const config = JSON.parse(fs.readFileSync("apps/rex/config.json", "utf8"));
const description = fs.readFileSync("apps/rex/metadata/description.md", "utf8");
const { rex } = compose.services;
const script: string = rex.command[0].replaceAll("$$", "$");

test("Rex has no sign-in, so it runs unprivileged and only on its own port", () => {
  expect(Object.keys(compose.services)).toEqual(["rex"]);
  expect(script).toContain("setpriv --reuid=rex --regid=rex --init-groups");
  expect(rex.ports).toEqual(["${APP_PORT}:7297"]);
  expect(rex.privileged).toBeUndefined();
  expect(rex.volumes).toEqual(["homes:/home", "state:/state"]);
  // Without an internal port, Runtipi adds no route on a domain.
  expect(rex["x-runtipi"]).toEqual({ is_main: true });
  expect(config.exposable).toBe(false);
  expect(config.no_gui).toBe(true);
});

test("the store page warns about the missing sign-in", () => {
  expect(config.description).toContain("no sign-in");
  expect(description).toContain("There is no sign-in and no encryption.");
  expect(description).toContain(`:${config.port}`);
});

test("the persistent volumes have the names used in the backup instructions", () => {
  expect(Object.keys(compose.volumes)).toEqual(["homes", "state"]);
  for (const volume of ["homes", "state"]) {
    expect(compose.volumes[volume].name).toBe(`rex-${volume}`);
    // Once in the backup command and once in the restore command.
    expect(description.split(`-v rex-${volume}:/v/${volume}`)).toHaveLength(3);
  }
});

test("Renovate leaves the app alone, because the version shown is Rex's and not the base image's", () => {
  const rule = renovate.packageRules.find((entry) => entry.matchFileNames?.includes("apps/rex/docker-compose.yml"));
  expect(rule?.enabled).toBe(false);
});
