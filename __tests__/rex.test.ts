import { expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { parse } from "yaml";
import renovate from "../renovate.json";

const compose = parse(fs.readFileSync("apps/rex/docker-compose.yml", "utf8"));
const config = JSON.parse(fs.readFileSync("apps/rex/config.json", "utf8"));
const { rex, tailscale } = compose.services;
const script: string = rex.command[0].replaceAll("$$", "$");

// Run only the validation, which ends where the script starts to write.
const validate = (accounts: string, owner = "Me@example.com", mode = "login") => {
  const [checks, rest] = script.split("# Rex and the agents are cached");
  expect(rest).toBeDefined();
  return spawnSync("bash", ["-euc", `${checks}\necho "accounts=\${accounts[*]}"`], {
    encoding: "utf8",
    env: { ...process.env, REX_OWNER: owner, REX_ACCOUNTS: accounts, REX_MODE: mode },
  });
};

test("startup accepts project lists and rejects unsafe or reserved names", () => {
  for (const accounts of ["work", "personal,work", "personal, client-x"]) expect(validate(accounts).status).toBe(0);
  for (const accounts of ["", "root", "Work", "a;b", 'a"b', "../x"]) expect(validate(accounts).status).not.toBe(0);
});

test("shared mode uses one common account and ignores the project list", () => {
  expect(validate("personal,work", undefined, "login").stdout).toBe("accounts=personal work\n");
  for (const accounts of ["personal,work", ""]) expect(validate(accounts, undefined, "shared").stdout).toBe("accounts=rex\n");
  expect(validate("work", undefined, "other").status).not.toBe(0);
  const field = config.form_fields.find((entry: { env_variable: string }) => entry.env_variable === "REX_MODE");
  expect(field.default).toBe("login");
  expect(field.options.map((option: { value: string }) => option.value)).toEqual(["login", "shared"]);
});

test("startup rejects logins that would widen access", () => {
  for (const owner of ["", "*", "tag:server", 'a@b","anonymous']) expect(validate("work", owner).status).not.toBe(0);
});

test("the login server is only reachable through the Tailscale sidecar", () => {
  expect(rex["x-runtipi"]).toEqual({ is_main: true });
  expect(script).toContain("tailnet-serve:///run/tailscale/rex.sock");
  expect(script).not.toContain("allow-anonymous");
  expect(script).toContain("chmod 700 /run/tailscale");
  expect(tailscale.command[0]).toContain("unix:/run/tailscale/rex.sock");
  for (const service of [rex, tailscale]) {
    expect(service.ports).toBeUndefined();
    expect(service.privileged).toBeUndefined();
    expect(service.volumes.some((volume: string) => volume.includes("docker.sock"))).toBe(false);
  }
  expect(Object.values(rex.environment).join()).not.toContain("AUTHKEY");
  expect(config.exposable).toBe(false);
  expect(config.no_gui).toBe(true);
});

test("Renovate leaves the app alone, because the version shown is Rex's and not the base image's", () => {
  const rule = renovate.packageRules.find((entry) => entry.matchFileNames?.includes("apps/rex/docker-compose.yml"));
  expect(rule?.enabled).toBe(false);
});
