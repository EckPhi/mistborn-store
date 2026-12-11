# Coder CI Split Implementation Plan

> Execute inline in the current checkout; the user authorized implementation.

**Goal:** Isolate manual Coder updates and conditional Coder validation.
**Architecture:** Reusable Renovate runner, scoped entry points, conditional Coder
job and aggregate `test` gate.
**Tech Stack:** GitHub Actions YAML, Bash, Bun.
**Spec:** docs/superpowers/specs/2026-12-11-coder-ci-split-design.md

## Constraints and review focus

Preserve metadata hooks, review labels, grouping, existing branch names and the
`test` status name. Never let scoped Renovate runs prune one another's branches.
Check normal app changes, Coder source changes, shared dependencies, workflow
changes, renamed/deleted files, initial pushes and invalid Git refs. A Coder job
failure or change detection failure must fail the aggregate gate.

## Tasks

- [x] Add process-boundary tests for workflow change detection and aggregate gate;
  run them and confirm the existing workflow lacks these behaviors.
- [x] Extract the Renovate runner into a reusable workflow and add the manual
  Coder entry point. Force complementary scopes and disable stale pruning.
- [x] Add Git-based change detection, move Coder setup/tests into their own job,
  exclude that test file from general CI, and preserve `test` as an aggregate gate.
- [x] Document manual invocation and CI scope, then verify workflow YAML, routing,
  gate behavior, lint and the full local test suite. Report CI-only checks that
  cannot run locally. Leave changes uncommitted for review.

## Verification results

- 24 process-boundary CI routing/gate tests pass; the original workflow failed
  the initial 19 scenarios before implementation.
- Full local suite: 358 passed, 0 failed. CI-only Docker builds and Terraform
  provider-plan scenarios remain for GitHub's Coder job.
- General test invocation: 351 passed, 0 failed, with Coder tests excluded.
- Actionlint and Renovate 40.62.1 config validation passed.
- Real Renovate extraction on Node 22: Coder 5 files/21 dependencies;
  store 58 files/91 dependencies. Both scopes preserve stale branches.
- Biome CI passed with existing warnings. Formatting in the previous updater
  fix was corrected so the PR lint gate passes.
- Git diff whitespace check passed. Changes are uncommitted.
