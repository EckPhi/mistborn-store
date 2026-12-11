import { expect, test } from "bun:test";
import runnerConfig from "../config.js";
import repoConfig from "../renovate.json";

test("Renovate permits every configured post-upgrade hook for a Billcraft update", () => {
  // allowedCommands are regexes checked against the compiled command by Renovate.
  const commands = repoConfig.postUpgradeTasks.commands.map((command) =>
    command.replaceAll("{{packageFile}}", "apps/billcraft/docker-compose.json").replaceAll("{{newVersion}}", "2.2.0"),
  );
  for (const command of commands) {
    expect(runnerConfig.allowedCommands.some((pattern) => new RegExp(pattern).test(command))).toBe(true);
  }
});

test("Renovate does not permit the removed test hook or extra install commands", () => {
  for (const command of ["bun install && bun run test", "bun install", "bun install --frozen-lockfile && echo unexpected"]) {
    expect(runnerConfig.allowedCommands.some((pattern) => new RegExp(pattern).test(command))).toBe(false);
  }
});
