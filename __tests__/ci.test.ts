import { afterEach, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { parse } from "yaml";

const directories: string[] = [];
afterEach(() => {
  for (const directory of directories.splice(0)) fs.rmSync(directory, { recursive: true, force: true });
});

const workflow = () => parse(fs.readFileSync(".github/workflows/test.yml", "utf8"));
const git = (directory: string, ...args: string[]) => {
  const result = spawnSync("git", args, {
    cwd: directory,
    encoding: "utf8",
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: "CI test",
      GIT_AUTHOR_EMAIL: "ci@example.test",
      GIT_COMMITTER_NAME: "CI test",
      GIT_COMMITTER_EMAIL: "ci@example.test",
    },
  });
  if (result.status !== 0) throw new Error(result.stderr);
  return result.stdout.trim();
};

for (const [file, required] of [
  ["apps/gitea-runner/config.json", false],
  ["README.md", false],
  ["apps/coder-dev/template/image/Dockerfile", true],
  ["scripts/coder-dev/package.py", true],
  ["tests/coder-dev/test_resources.py", true],
  ["tests/platform/workspace-smoke.sh", true],
  ["scripts/compose.ts", true],
  ["scripts/update-config.ts", true],
  ["apps/compose-yaml-schema.json", true],
  ["package.json", true],
  ["bun.lockb", true],
  [".github/workflows/test.yml", true],
] as const) {
  test(`Coder CI routing: ${file} requires Coder = ${required}`, () => {
    const command = workflow().jobs.changes?.steps.find((step: { id?: string }) => step.id === "coder")?.run;
    expect(command).toBeDefined();
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), "coder-ci-"));
    directories.push(directory);
    git(directory, "init", "--quiet");
    fs.writeFileSync(path.join(directory, "baseline"), "baseline");
    git(directory, "add", ".");
    git(directory, "commit", "--quiet", "-m", "baseline");
    const base = git(directory, "rev-parse", "HEAD");
    fs.mkdirSync(path.dirname(path.join(directory, file)), { recursive: true });
    fs.writeFileSync(path.join(directory, file), "changed");
    git(directory, "add", ".");
    git(directory, "commit", "--quiet", "-m", "change");
    const output = path.join(directory, "output");
    const result = spawnSync("bash", ["-e", "-o", "pipefail", "-c", command], {
      cwd: directory,
      encoding: "utf8",
      env: { ...process.env, BASE_SHA: base, HEAD_SHA: git(directory, "rev-parse", "HEAD"), GITHUB_OUTPUT: output },
    });
    expect(result.status).toBe(0);
    expect(fs.readFileSync(output, "utf8").trim()).toBe(`coder=${required}`);
  });
}

for (const [required, coder, changes, store, passed] of [
  ["false", "skipped", "success", "success", true],
  ["true", "success", "success", "success", true],
  ["true", "failure", "success", "success", false],
  ["true", "skipped", "success", "success", false],
  ["", "skipped", "failure", "success", false],
  ["false", "skipped", "success", "failure", false],
  ["true", "cancelled", "success", "success", false],
] as const) {
  test(`CI gate: required=${required}, coder=${coder}, changes=${changes}, store=${store}`, () => {
    const command = workflow().jobs.test.steps.find((step: { id?: string }) => step.id === "gate")?.run;
    expect(command).toBeDefined();
    const result = spawnSync("bash", ["-e", "-o", "pipefail", "-c", command], {
      encoding: "utf8",
      env: { ...process.env, CODER_REQUIRED: required, CODER_RESULT: coder, CHANGES_RESULT: changes, STORE_RESULT: store },
    });
    expect(result.status === 0).toBe(passed);
  });
}

for (const change of ["delete", "move"]) {
  test(`Coder CI detects a ${change} out of the Coder tree`, () => {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), "coder-ci-"));
    directories.push(directory);
    git(directory, "init", "--quiet");
    fs.mkdirSync(path.join(directory, "apps/coder-dev"), { recursive: true });
    fs.writeFileSync(path.join(directory, "apps/coder-dev/config.json"), "baseline");
    git(directory, "add", ".");
    git(directory, "commit", "--quiet", "-m", "baseline");
    const base = git(directory, "rev-parse", "HEAD");
    if (change === "delete") git(directory, "rm", "apps/coder-dev/config.json");
    else git(directory, "mv", "apps/coder-dev/config.json", "moved.json");
    git(directory, "commit", "--quiet", "-m", change);
    const output = path.join(directory, "output");
    const result = spawnSync(
      "bash",
      ["-e", "-o", "pipefail", "-c", workflow().jobs.changes.steps.find((step: { id?: string }) => step.id === "coder").run],
      {
        cwd: directory,
        encoding: "utf8",
        env: { ...process.env, BASE_SHA: base, HEAD_SHA: git(directory, "rev-parse", "HEAD"), GITHUB_OUTPUT: output },
      },
    );
    expect(result.status).toBe(0);
    expect(fs.readFileSync(output, "utf8").trim()).toBe("coder=true");
  });
}

for (const base of ["", "0000000000000000000000000000000000000000", "invalid-ref"]) {
  test(`Coder CI handles base ${base || "missing"} conservatively`, () => {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), "coder-ci-"));
    directories.push(directory);
    git(directory, "init", "--quiet");
    const output = path.join(directory, "output");
    const result = spawnSync(
      "bash",
      ["-e", "-o", "pipefail", "-c", workflow().jobs.changes.steps.find((step: { id?: string }) => step.id === "coder").run],
      {
        cwd: directory,
        encoding: "utf8",
        env: { ...process.env, BASE_SHA: base, HEAD_SHA: "HEAD", GITHUB_OUTPUT: output },
      },
    );
    if (base === "invalid-ref") {
      expect(result.status).not.toBe(0);
      expect(fs.existsSync(output)).toBe(false);
    } else {
      expect(result.status).toBe(0);
      expect(fs.readFileSync(output, "utf8").trim()).toBe("coder=true");
    }
  });
}
