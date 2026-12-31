import { expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { parse } from "yaml";
import renovate from "../renovate.json";

const compose = parse(fs.readFileSync("apps/rex/docker-compose.yml", "utf8"));
const config = JSON.parse(fs.readFileSync("apps/rex/config.json", "utf8"));
const { rex, tailscale } = compose.services;
const script: string = rex.command[0].replaceAll("$$", "$");

// Stand in for the image's CPU type and account database, so the host's don't matter.
const stubs = `
uname() { echo x86_64; }
getent() {
  case "$2" in
    root) echo 'root:x:0:0:root:/root:/bin/bash' ;;
    node) echo 'node:x:1000:1000::/home/node:/bin/bash' ;;
    existing) echo 'existing:x:2000:2000:rex project:/home/existing:/bin/bash' ;;
    *) return 2 ;;
  esac
}
`;

// Run only the validation, which ends where the script starts to write.
const validate = (accounts: string, owner = "Me@example.com", mode = "login") => {
  const [checks, rest] = script.split("# Rex and the agents are cached");
  expect(rest).toBeDefined();
  return spawnSync("bash", ["-euc", `${stubs}${checks}\necho "accounts=\${accounts[*]}"`], {
    encoding: "utf8",
    env: { ...process.env, REX_OWNER: owner, REX_ACCOUNTS: accounts, REX_MODE: mode },
  });
};

test("startup accepts project lists and rejects unsafe or reserved names", () => {
  // staff is a Debian group, and existing is an account from an earlier start.
  for (const accounts of ["work", "personal,work", "personal, client-x", "staff", "existing"]) {
    expect(validate(accounts)).toMatchObject({ status: 0, stderr: "" });
  }
  const rejected = [
    ["", "List at least one project account."],
    ["root", "Reserved account name: root"],
    ["work,node", "Reserved account name: node"],
    ["Work", "Invalid account name: Work"],
    ["a;b", "Invalid account name: a;b"],
    ['a"b', 'Invalid account name: a"b'],
    ["../x", "Invalid account name: ../x"],
  ];
  for (const [accounts, message] of rejected) {
    expect(validate(accounts)).toMatchObject({ status: 1, stderr: `${message}\n` });
  }
});

test("the settings accept a Tailscale auth key but not an API access token", () => {
  const field = config.form_fields.find((entry: { env_variable: string }) => entry.env_variable === "REX_TS_AUTHKEY");
  const pattern = new RegExp(field.regex);
  expect(pattern.test("tskey-auth-kExample-Secret")).toBe(true);
  for (const key of ["tskey-api-kExample-Secret", "tskey-client-kExample-Secret", " tskey-auth-k", ""]) expect(pattern.test(key)).toBe(false);
});

test("project groups are named by ID, so they can't clash with Debian's own groups", () => {
  expect(script).toContain('groupadd -g "$id" "rex$id"');
});

test("the persistent volumes have the names used in the backup instructions", () => {
  const description = fs.readFileSync("apps/rex/metadata/description.md", "utf8");
  for (const volume of ["homes", "state", "tailscale"]) {
    expect(compose.volumes[volume].name).toBe(`rex-${volume}`);
    // Once in the backup command and once in the restore command.
    expect(description.split(`-v rex-${volume}:/v/${volume}`)).toHaveLength(3);
  }
});

test("shared mode uses one common account and ignores the project list", () => {
  expect(validate("personal,work", undefined, "login").stdout).toBe("accounts=personal work\n");
  for (const accounts of ["personal,work", ""]) expect(validate(accounts, undefined, "shared").stdout).toBe("accounts=rex\n");
  expect(validate("work", undefined, "other")).toMatchObject({ status: 1, stderr: "Unknown server mode: other\n" });
  const field = config.form_fields.find((entry: { env_variable: string }) => entry.env_variable === "REX_MODE");
  expect(field.default).toBe("login");
  expect(field.options.map((option: { value: string }) => option.value)).toEqual(["login", "shared"]);
});

test("startup rejects logins that would widen access", () => {
  for (const owner of ["", "*", "tag:server", 'a@b","anonymous']) {
    expect(validate("work", owner)).toMatchObject({ status: 1, stderr: "Tailscale login must look like you@example.com or you@github.\n" });
  }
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
