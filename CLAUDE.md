# lab-booking

This repo is built by a multi-agent pipeline: a project plan goes in, a team of agents turns it into a spec, then issues, then working code. The app is test material. The pipeline is what's being tested. `README.md` says what the app is.

## Pipeline

1. **Intake:** a plan arrives as an issue labelled `plan`. The intake agent turns it into a spec (see the `spec` skill) and asks about anything missing. A list of issues (a PDF or text file in `issues/`, such as a Jira export) works too: the importer agent first turns it into a checked list, and every issue on it is kept.
2. **Architect:** turns an approved spec into an API contract and issues on the board.
3. **Build:** db, backend, frontend and infra agents work Ready cards.
4. **Verify:** reviewer, CI and QA check every PR.

A human approves at every gate. Agents never merge.

## Autopilot (test repos only)

A repo that contains the file `.claude/AUTOPILOT` is a throwaway test repo. There, a human can start a whole run with one command: `/autobuild <plan file>` (the `autobuild` skill). Typing that command is the human's approval for that run only, so the orchestrator (the main session, never a subagent) may do three things a human normally does, and only through `ship.py`:

- accept the suggested answers to open questions (`ship.py answer`), which intake tags `[assumed]`, not `[answer]`
- move cards to Ready (`ship.py approve`)
- squash-merge a PR (`ship.py merge`), which refuses unless CI passed and the reviewer's verdict on the PR's latest commit is `Ready to merge` with no blocking findings

Subagents never merge, in any mode. Repos without `.claude/AUTOPILOT`, such as lab-booking, keep a human at every gate: `ship.py` refuses to run there.

## The board

The board is GitHub Projects board 2 (Agent Pipeline). Always use the `board-ops` skill to read or change it. Never call `gh project` directly.

## House defaults

Use these unless the plan, or an answer from a human, says otherwise. When you use one, mark it as a default so a human can see it wasn't in the plan.

| Area | Default |
|---|---|
| Backend | Python 3.12, FastAPI |
| Database | SQLite via SQLAlchemy, migrations with Alembic |
| Frontend | React + Vite, TypeScript |
| Platform | Responsive web app that works on phones. No native app. |
| Tests | pytest for the backend, Playwright for end-to-end |
| Packaging | Docker + docker compose. CI builds the images, because the machines agents run on may not have Docker. |
| CI | GitHub Actions, tests on every PR |
| Deployment | Out of scope for the prototype |
| Time zone | Store UTC; display Africa/Johannesburg |

There is **no default for login/authentication**: always ask. There is **no email or SMS service**: flag any feature that needs one.

## Rules for every agent

- Stay inside your role. Don't edit files outside your area.
- Never invent requirements. If something isn't in the plan, an answer or the house defaults, ask.
- Start every comment you post with a header naming your role, for example `🤖 Intake agent`. Local agents post under a human's GitHub account, so the header is how people tell agent comments apart.
- Branches: `<role>/issue-<number>-<short-slug>`.
- Run `gh` from inside the repo without `--repo`: it picks the repo from git, so the same agents work in every repo the pipeline builds.
