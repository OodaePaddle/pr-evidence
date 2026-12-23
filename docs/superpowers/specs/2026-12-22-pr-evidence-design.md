# PR Evidence: design

Status: approved. "pr-evidence" is a working name.

## Intent

Writing code is getting cheaper, so reviewing it is becoming the bottleneck. This tool shows a reviewer how a pull request changed behavior, and which changed code was never exercised, before they read the diff. It is also a resume project, so it has to be demonstrable and measured.

## Goals

- Add to a repo with one config file and one GitHub Actions workflow.
- Work with any app whose behavior can be produced by a command.
- Show before/after behavior for each scenario.
- List changed lines that no scenario ran (Python first; JavaScript/TypeScript later).
- Label each PR `risk: low`, `risk: medium` or `risk: high`, with reasons.
- Compare what changed with what the PR said would change.
- Measure how well it works.

## Non-goals (version one)

- No web, desktop or mobile adapters, and no auto-merge (web and auto-merge are version two).
- No claim that a PR is bug-free, and no numeric score. Merging is manual.
- No AI calls in the tool itself. A coding agent may draft scenarios.
- No hosted service.

## Anti-goals

- Noisy reports: differences from timestamps or random IDs that reviewers learn to ignore.
- False reassurance: "unchanged" or "covered" when the tool did not actually check.

## Positioning

Snapshot testing already compares outputs. The difference here is combining that with untested changed lines in one PR report.

## Approaches

| Approach | For | Against |
|---|---|---|
| **Evidence report (chosen)** | Changes what gets reviewed; useful on the first PR; demos well | Needs scenarios per repo |
| Review-comment ratchet | Simple, multi-language | Savings build up slowly |
| Risk triage | Runs on almost any repo | A wrong "safe to skim" destroys trust; crowded area |

Chosen with a command-based core, so it is not limited to one kind of app. A web adapter follows in version two.

## How it works

1. Check out the base commit and the PR head into separate directories.
2. In each, run `setup`.
3. Run every scenario on base twice and on head once. Each of these three passes starts with `reset`, then starts `serve` if given, and stops it afterwards. Run `test`, the repo's existing tests, and `lint` on head.
4. Normalize outputs, then compare.
5. Collect coverage from the base and head runs and match it against the removed and added lines.
6. Write an HTML report and a short Markdown summary.

The head commit's config and scenarios are used for both sides. A change to them is flagged at the top of the report.

### Config: `.evidence.yml`

```yaml
setup: pip install -e .
reset: ./evidence/reset.sh   # restore databases and files
test: pytest
lint: ruff check .
tests: ['tests/**']
serve:
  command: python -m app.server
  ready: http://localhost:3000
scenarios:
  - name: export
    run: python -m app.cli export
    outputs: [out/report.csv]
normalize:
  - pattern: '\d{4}-\d{2}-\d{2}T[\d:.]+Z'
    replace: '<time>'
```

A scenario captures stdout, stderr, exit code and listed files. CLI, API and library checks are all commands.

### Scenario results

| Result | Meaning |
|---|---|
| unchanged | base and head match |
| changed | they differ; the diff is shown |
| unstable | the two base runs differ, so no conclusion |
| failed | it could not run; never shown as unchanged |
| new | it cannot run on base but runs on head |

Text and files are compared exactly after normalization.

### Coverage

Version one covers Python only, using coverage.py, on both the base and head runs. Every other language, including JavaScript/TypeScript, is reported as **coverage unavailable**, never as covered.

Servers started by `serve` must be shut down cleanly so coverage is written. If it is missing or incomplete, report it as unavailable. Programs that exit with `os._exit` (mypy does) lose their data unless coverage patches it, so the tool turns that patch on. A side that records no data at all is unavailable, never "nothing ran".

### Expected changes

The PR description may hold one line, `expect-changes: [export]`, naming scenarios the author means to change. Without it, nothing is expected to change.

### Risk label

| Label | When | Reviewer |
|---|---|---|
| `risk: low` | nothing expected, nothing changed, no high-risk reason | may skip |
| `risk: medium` | exactly the expected scenarios changed (or are new), no high-risk reason | checks the new behavior is right |
| `risk: high` | any high-risk reason | reads the code |

High-risk reasons:

- a scenario changed or is new without being expected
- an expected scenario did not change, or the name does not exist
- a scenario is unstable or failed, or there are no scenarios
- `test` or `lint` is missing or failing
- a changed file is neither docs nor measurable by coverage
- an added or modified line did not run on head, or a removed or modified one did not run on base
- an existing test, scenario, setting or evidence script was edited or deleted, or a workflow file changed
- a changed file matches a protected path (defaults: dependency manifests, lockfiles, CI files, database migrations; repos add auth, billing and so on)

Adding tests and scenarios does not raise the risk:

- A new test file, or new test functions added to an existing one with everything already there left as it was, needs no scenario coverage. A new or changed `conftest.py` is `high`.
- Adding scenarios, and new files under `evidence/`, is not a config change. A new scenario counts as expected new behavior, so the PR is `medium`.

The comment lists the reasons. The label is recomputed on every push and every description edit. Docs-only PRs can be `low` without coverage.

Limits: `low` means the checks found nothing, not that the change is harmless. A line that ran is not a line that was checked. Non-Python changes are always `high` in version one. Fork PRs cannot be labeled.

### Report delivery

The PR gets one comment, updated on each push, with the result table and uncovered files. Full diffs are in an HTML report attached to the workflow run.

## Constraints

- PR code runs in a job with no write access. A separate job, which runs no PR code, posts the comment and label and treats the results as untrusted data. PR code could still forge its own results, so the label must not be relied on against a hostile author.
- PR code runs in CI, so use the `pull_request` trigger, never `pull_request_target`.
- Pull requests from forks get a read-only token: the report is still produced, but no comment is posted.
- Apps needing special hardware, live paid services or manual startup need fakes supplied by the repo.

## Shadow mode

Teams keep reviewing as usual and add the label `evidence: problem-found` to any PR where review or later use turned up a bug. `pr-evidence shadow` counts merged PRs by risk label and how many `low` ones have that label. This is the evidence needed before auto-merge is built.

A merged `low` PR has a problem if it is reverted, or followed by a fix for a bug it introduced, within 30 days. "No pushback" is not enough, so a PR counts as clean only once those 30 days have passed without either.

Every result records the version of the risk rules that labelled it. The record counts only PRs labelled by the current version, so loosening a rule restarts the count. Rules are tuned on one set of PRs and measured on PRs they have not seen.

## Testing and measurement

- Before polishing, replay 20 past PRs from a real Python repo. If nearly all come out `high`, change the rules first.
- Unit tests for comparison, normalization and changed-line matching.
- End-to-end tests on two Python sample apps in this repo: a CLI and an API.
- Bugs generated by a mutation testing tool, or taken from real past bug-introducing commits, not hand-picked. Record how many appear as `changed`, how many land only in uncovered lines, and how many are missed.
- Count injected bugs that got `risk: low`. This is the most important number.
- False alarms: run PRs with no behavior change and count `changed` and `unstable`.
- Review timing, with and without the report. With one reviewer this is anecdotal and must be described that way.

## Build order

1. Command scenarios, comparison, local CLI producing the report.
2. GitHub Action and PR comment.
3. Python coverage, then the risk label and expected changes.
4. Sample apps, measurements, README with a demo.

## Later, not version one

- Web adapter: Playwright scenarios with before/after screenshots and video.
- Auto-merge of `risk: low` PRs, off by default, using GitHub native auto-merge, only where required checks protect the branch.
- JavaScript/TypeScript coverage.
- Turning a review comment into a lint rule, kept only if it catches a bad example and passes a good one.

## Builder's calls

These are mine, not yet discussed: Python for the tool; the config format; the result names; the report delivery method. Internal module layout and report styling are left to the builder.
