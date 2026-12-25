## Scope

Change only what the task covers. Put anything else worth doing in a short list at the end of your reply, and ask before touching it.

## Diagnosis

Find the cause before changing anything. A symptom can come from layout, timing or environment rather than the content it shows, such as a truncated label that looks like wrong wording.
Before fixing, get a loop that reproduces the failure, and count a fix only when that loop goes from red to green.
Call a failure flaky only with evidence, such as the same failure on the base branch.
Set thresholds and limits from measured values.

## Environment

The user's shell is fish: write commands you hand to the user in fish syntax. Your own shell tool runs bash.
Check what the target accepts before writing a command or query for it. For example, a web SQL console may run one statement at a time, and a task runner may not forward env vars.
Before moving or renaming a file or folder, search for its old path and update what references it.
This machine runs out of memory when sessions run heavy work at once. Run test suites, type checks and builds as `heavy <command>`, which starts each one once memory and CPU have room across all sessions.

## TypeScript

Narrow types with type guards and schemas. `any`, non-null assertions (`!`) and type assertions (`as Type`) stay out of the code.

## Code comments

Default to no comment. Add one only for a non-obvious why: a library workaround, a security or RLS reason, a hidden constraint.

When changing code, keep existing comments at their length or shorter, and drop the ones the change made redundant. Write new comments by this rule, not by the file's existing style, unless asked to match it.

## Skills

Load every skill that covers the library, tool or workflow at hand before starting, including name-only skills, which list no description. Project instructions win a conflict.

## Subagents

Delegate without asking when a task splits into independent slices, such as server and native clients. Write the shared contract first (schemas, wire examples, spec text), then run one subagent per slice in parallel and send each slice's follow-ups to its own subagent.
Scout the same way: when mapping a change means sweeping several areas, run one read-only subagent per area and keep only their conclusions (locations, constraints, surprises).
Keep small fixes, single-file changes and lookups with a known target inline.

Pick each subagent's model by its role, capped at the session's model:
- **Implementers** (slice subagents) run on Opus: the contract carries the hard decisions, so they execute it.
- **Scouts** run on Sonnet at medium effort: they locate and report.

Nothing that implements runs on Fable, because it uses up the usage allowance too fast: Fable only plans. This covers subagents, delegates and new threads alike, so name the model on every launch, since a child inherits the session's model otherwise. A session on Fable that has to write the code itself says so first.

The session model writes the contract, judges what scouts found, and checks every slice's result, screenshots included, before reporting it.

## Review

When a feature is done, offer a review at the end of the final report.
When the user asks for one in any wording or accepts, run both in parallel and report them separately:
- **Fresh**: the review the project's quality standard prescribes, with all its passes, when it has one; otherwise the `code-review` skill against the branch's merge-base.
- **Forked**: one forked subagent that checks the change against what the conversation settled: the user's intent and corrections, and anything agreed but not done.

## Git

Commit, push and open pull requests only when the user asks; otherwise leave changes unstaged and uncommitted for them.
Push only a feature branch, named explicitly (`git push -u origin <branch>`), and never force-push.
Check whether you are in a worktree or the main checkout before editing.
Once the pull request made from a worktree is merged, remove that worktree with `git worktree remove`.
To test another state of the code, use a worktree or a scratch branch; `git stash` is off-limits.

## Deleting files

Delete only what you created, inside your workspace or a temp directory, and name each path literally. Before deleting anything else (a path outside the workspace, the repository root, `.git`, or untracked files via `git clean`), ask the user. When a deletion is blocked, don't work around it with new names or a script; report what you wanted to remove.
