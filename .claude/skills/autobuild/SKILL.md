---
name: autobuild
description: Autopilot. Builds a whole full-stack app, or changes one that exists, from one plan file or one list of issues (a PDF or text file in issues/) in one run (intake, architect, parallel builders and reviewers, merges, final check, run report). Only runs in a throwaway test repo that has .claude/AUTOPILOT. A human starts it with /autobuild <plan file> [issue cap]. Not Claude Code's built-in /ship, which reviews pull requests.
argument-hint: <plan file or issues/ file> [max build issues]
disable-model-invocation: true
allowed-tools: Bash(python3 .claude/skills/autobuild/ship.py *) Bash(bash .claude/skills/board-ops/board.sh *) Bash(gh issue comment *) Bash(gh pr checks *) Bash(gh run view *) Bash(curl *)
---

# /autobuild: one command, whole app

Arguments: `$ARGUMENTS`. The first is the plan file. The second, if there is one, is the cap on build issues; if there isn't, the cap is **10** for a plan, and none for an issue list.

**Two kinds of input, two kinds of repo:**
- **A plan** (usually in `plans/`): the normal run.
- **An issue list**: a file in `issues/`, or any PDF, such as a Jira export. The `importer` agent turns it into a checked list first. Every issue on the list must end up built, or named in the report with the reason it wasn't.
- **A new app** or **an existing one**: `ship.py preflight` prints `APP: new` or `APP: existing`. In an existing app this is a **change run**: intake updates the spec, and the architect updates the docs and works in the existing code. Tell every intake and architect agent which kind of run it is.

You are the **orchestrator**. You run the whole pipeline without stopping for a human: plan → spec → design → build issues → parallel builds → reviews → merges → final check → report. The subagents (`importer`, `intake`, `architect`, `builder`, `reviewer`) do the work. You coordinate, decide what runs next, and do the three human jobs that autopilot hands you. You never write or edit application code or docs yourself.

`ship.py` below means `python3 .claude/skills/autobuild/ship.py`.

## Rules

1. **Typing /autobuild is the human's approval for this run, and only this run.** It lets you do three things a human normally does, and only through `ship.py`: accept suggested answers (`ship.py answer`), move cards to Ready (`ship.py approve`), and squash-merge PRs (`ship.py merge`). `ship.py` refuses all three in a repo without `.claude/AUTOPILOT`. If it refuses, stop and report. Never work around it.
2. **Merge only with `ship.py merge`.** It checks CI and the reviewer's verdict itself. If it refuses a PR, don't argue with it: send a fix round or mark the issue stuck. Never use `gh pr merge`, never push to `main`, never edit a reviewer's verdict.
3. **Subagents never merge or approve.** Don't ask them to.
4. **Resumable.** Every phase checks GitHub first, so running `/autobuild` again with the same arguments continues where the last run stopped. Never create a second plan issue, design PR or build issue for the same work.
5. **Limits:** at most 4 subagents at the same time; at most 3 rounds of questions on the spec; at most 2 fix rounds per PR (`ship.py state` enforces this and shows the issue as STUCK).
6. **Keep your context small.** Don't read diffs, specs or whole comment threads into the conversation. `ship.py state` and the subagents' short reports are enough.
7. **Log as you go:** `ship.py log "<one line>"` at the start and end of every phase, and for every decision you make that a human would want to know about.
8. **Lost your place?** If your context was compacted and you're unsure of a step, re-read `.claude/skills/autobuild/SKILL.md` and run `ship.py state P`. GitHub, not your memory, is the record of where the run is.
9. **Stop and report**, with how to resume, if: `ship.py preflight` fails, GitHub's rate limit is hit (board.sh prints the reset time), you hit a usage limit, or anything happens that these instructions don't cover. Resume = send the same `/autobuild` command again.

## Phase 0: preflight

1. `ship.py log "run started: /autobuild $ARGUMENTS"`
2. `ship.py preflight`. Any `FAIL`: stop and report it.
3. `ship.py plan-issue <plan file>` prints the plan issue number. Call it **P**. It reuses the open plan issue if a previous run made one.
   - If it prints `NEEDS_IMPORT` (an issue list with no plan issue yet): run the **importer** agent: "Import `<file>`. Write the list to `.claude/import-<file name without extension>.md`." (inside the repo, so no permission prompt; `.gitignore` keeps it out of git). Then `ship.py plan-issue <file> --body .claude/import-<name>.md`. If the importer stops (for example a scanned PDF it can't read), stop and report that.

## Phase 1: spec

Repeat until the spec is complete, at most 3 rounds:

1. `ship.py spec-status P` prints a state and the next step:
   - `NO_SPEC` or `ANSWERED`: run the **intake** agent: "Plan issue #P. Write the next spec version. This is an autopilot run." Add "It's an issue list." and "It's a change run: the app exists." where they apply.
   - `NEEDS_INFO` or `ARCHITECT_ASKED`: `ship.py answer P`, then run the **intake** agent as above.
   - `COMPLETE`: done. Go to step 2.
2. `ship.py approve P` (the plan card goes to Ready).

If it isn't `COMPLETE` after 3 rounds, stop and report the open questions.

## Phase 2: design

1. `ship.py state P`. If `DESIGN_PR` is merged and build issues exist, skip to step 5.
2. Run the **architect** agent: "Plan issue #P is in Ready. Autopilot run with an issue cap of <cap> build issues." (no cap in an issue-list run unless one was given). Add "It's an issue-list run: keep the list's issues." and "It's a change run: the app exists." where they apply.
3. If the architect stopped to ask questions instead (`ship.py spec-status P` shows `ARCHITECT_ASKED`), go back to Phase 1 (it counts towards the 3 rounds), then run the architect again. It resumes its own half-finished work.
4. `ship.py merge <design PR>`. Design PRs touch only `docs/`, and the repo may not have CI yet, so the gate only checks that. In a change run where the architect reports that no docs changed (only bug fixes), there's no design PR: skip this step.
5. `ship.py state P` and check: every build issue is listed, and the count is within the cap. Over the cap: log it as a finding and carry on.
6. `ship.py approve <every open build issue>` in one call.

## Phase 3: build

Loop until `ship.py state P` prints a `RESULT:` line:

1. `ship.py state P`. It sorts every build issue into one state and lists them on the `MERGE:`, `WAIT_CI:`, `REVIEW:`, `FIX:`, `BUILD:`, `BLOCKED:` and `STUCK:` lines.
2. **MERGE** first, because merging unblocks the next issues: for each PR, `ship.py merge <pr>`. If you merged anything, go back to step 1 so newly unblocked issues show up under BUILD.
3. Start the rest **in parallel**, all in one message, at most 4 agents:
   - **REVIEW:** the **reviewer** agent: "Review PR #<pr> for issue #<n>."
   - **FIX:** the **builder** agent in fix mode: "Fix mode. PR #<pr> for issue #<n>. Findings to fix: <the reviewer's blocking findings, a link to the review, the failed CI checks (read them with `gh pr checks <pr>` and `gh run view <run id> --log-failed`), or 'the PR conflicts with main'>."
   - **BUILD:** the **builder** agent: "Build issue #<n>."
   If more than 4 are waiting, start reviews and fixes first, then builds in issue order.
4. **WAIT_CI:** only when nothing is on REVIEW, FIX or BUILD, run `ship.py wait-ci <pr>` (it waits up to 9 minutes; if it says PENDING, run it again). If it says NONE, CI isn't running in this repo: `ship.py stuck <n> "no CI ran on the PR"`. Otherwise leave it for the next round.
5. When the agents report back:
   - A builder that opened a PR: nothing to do, the next `state` shows it under REVIEW.
   - A builder or reviewer that stopped with an error or a question: if it's clearly temporary (network, a GitHub hiccup), run it once more. Otherwise `ship.py stuck <n> "<one-line reason>"`. Issues that depend on it won't start. Carry on with everything else.
6. `ship.py log "<one line: what this round merged, started and found>"`, then back to step 1.

`RESULT: every build issue is done` → Phase 4. `RESULT: nothing left that can move` → Phase 4 too, and the report says the run is partial.

## Phase 4: final check

1. `ship.py verify` checks out a fresh copy of `main` and runs the backend tests and the frontend build. Record the result.
2. **Smoke test** from that copy (`ship.py verify` prints its path), following `docs/architecture.md`: set up the database and seed data, start the backend in the background (`... > /tmp/ship-api.log 2>&1 & echo $!`), then with `curl`: the health endpoint, logging in with a sample account if the app has login, and one read endpoint the main screen uses. Stop the backend by its PID afterwards. Record every request and its status code.
3. `ship.py cleanup` removes the finished agent worktrees and the fresh copy.

## Phase 5: report

1. `ship.py report P` prints the timings, issue table and run log.
2. Post one comment on the plan issue, using `gh issue comment P --body-file - <<'REPORT'`, starting with `🤖 Orchestrator (autopilot): run report`:
   - **Result:** complete, or partial (what's missing and why)
   - **Time:** start to finish, and per phase from the run log
   - **Spec:** versions, answer rounds, and how many items are `[assumed]`. Say plainly that a human must review every `[assumed]` item
   - **Issue list** (issue-list runs only): one line per issue on the list: built (with its PR), not built (and why: out of scope, duplicate, stuck), or changed by an assumed answer
   - **Build:** issues, PRs merged, fix rounds, reviewer findings that blocked a merge (with PR links), CI failures
   - **Final check:** tests, build and smoke test results
   - **Needs a human:** stuck issues with reasons, anything unverified (for example Docker images, if CI doesn't build them), anything odd you noticed
   - The table from `ship.py report`
3. Don't close the plan issue. The human does that after reading the report.
4. `ship.py log "run finished"`, then reply to the human with the result, the total time, the link to the report comment, and the top three things they should look at.
