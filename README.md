# lab-booking

Campus lab booking pilot: students book one-hour slots in Lab A, Lab B and Lab C (30 seats each), and admins view bookings and close a lab for a day. The backend is Python 3.12 with FastAPI and SQLite, the frontend is React with Vite and TypeScript. It is also the test material for a multi-agent build pipeline.

See `docs/architecture.md` for how to run the app and the tests, the folder layout and the configuration.

## Autopilot test runs

The pipeline can also build an app from one command, with no human gates, in a throwaway repo:

1. In this repo: `bash .claude/skills/autobuild/new-repo.sh <name>` makes `github.com/<you>/<name>` with only the pipeline and the plans in `plans/`, and clones it to `~/<name>`.
2. Open Claude Code in `~/<name>` and send `/autobuild plans/lab-booking.md` (optionally followed by a cap on build issues; the default is 10).

It can also build from a **list of issues** instead of a plan: put a PDF (such as an issue tracker export) or a text file in `issues/` and send `/autobuild issues/<file>`. The importer agent turns it into a checked list, and every issue on it is either built or named in the report with the reason. In a repo that already has an app, the same command changes that app. To bring an existing test repo up to date with the pipeline first: `bash .claude/skills/autobuild/update-kit.sh <name>`.

The orchestrator merges a PR only when CI passes and the reviewer agent's verdict on its latest commit is `Ready to merge` with nothing blocking. It posts a run report on the plan issue. See `.claude/skills/autobuild/SKILL.md`. This repo has no `.claude/AUTOPILOT`, so here a human still approves every gate.

