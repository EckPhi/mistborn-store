# Separate Coder updates and CI

Approved direction: daily Renovate excludes Coder; a manual-only Renovate
Coder workflow updates it. Coder validation runs automatically for relevant PRs.

## Approach

Keep Renovate and its existing repository rules and metadata hooks. Share its
runner in a reusable workflow with two entry points. Compared with duplicating
the runner, this keeps credentials, tool versions and setup synchronized. Compared
with leaving Coder in the daily run, it gives Coder maintenance an explicit trigger.

Use forced path scopes so repository presets cannot override the split. Preserve
existing branch names and disable stale-branch pruning in both scopes: neither run
has enough information to delete the other's branches. Merged branch cleanup is
unchanged; orphan PR cleanup becomes manual.

Split PR validation into general store tests and a conditional Coder job. Detect
changes from Git diffs, including shared dependencies and workflow changes, and
fail on invalid refs. Keep the existing `test` check as an aggregate gate so its
success requires general validation and any required Coder validation. Keep Rust
validation unchanged. Full validation stays in PR CI, not Renovate hooks.

## Acceptance

- Default Renovate remains daily and manually runnable; it excludes Coder paths.
- Renovate Coder has only a manual trigger and includes only Coder paths.
- Both retain existing Coder review/grouping and packaging behavior.
- Coder Docker, regression and Terraform checks run in a separate CI job.
- Unrelated app PRs skip that job while retaining store validation.
- The existing required `test` check cannot pass if required Coder validation fails.
- Existing uncommitted removal of Renovate's test hook is preserved.
