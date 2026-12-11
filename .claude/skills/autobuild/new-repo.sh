#!/usr/bin/env bash
# new-repo.sh: makes a fresh, throwaway test repo for an autopilot run.
#
#   bash .claude/skills/autobuild/new-repo.sh <repo name>
#
# Run it from the repo that holds the pipeline (lab-booking). It creates
# github.com/<you>/<repo name> as a public repo holding only the pipeline:
# CLAUDE.md, the agents and skills, .gitignore, plans/ and the .claude/AUTOPILOT
# marker that lets /autobuild run there. No app code. It clones it to ~/<repo name>.
# Then open a Claude Code session in that folder and send: /autobuild plans/<plan>.md

set -euo pipefail

die() { echo "new-repo: $*" >&2; exit 1; }

name="${1:-}"
[[ "$name" =~ ^[A-Za-z0-9_.-]+$ ]] || die "usage: bash .claude/skills/autobuild/new-repo.sh <repo name>   (letters, digits, - _ . only)"

src="$(git rev-parse --show-toplevel)"
[[ -d "$src/.claude/agents" && -f "$src/.claude/skills/autobuild/ship.py" ]] \
  || die "run this from the repo that holds the pipeline (it needs .claude/agents and .claude/skills/autobuild)"

git config user.email > /dev/null || die "git doesn't know who you are yet. Set git config --global user.name and user.email first"

owner="$(gh api user --jq .login)"
dest="$HOME/$name"
[[ ! -e "$dest" ]] || die "$dest already exists. Pick another name, or delete that folder first"
if gh api "repos/$owner/$name" --silent 2>/dev/null; then
  die "github.com/$owner/$name already exists. Pick another name"
fi

echo "Copying the pipeline into $dest"
mkdir -p "$dest/.claude"
cp -r "$src/.claude/agents" "$src/.claude/skills" "$dest/.claude/"
cp "$src/.gitignore" "$dest/"
[[ -d "$src/plans" ]] && cp -r "$src/plans" "$dest/"
[[ -d "$src/issues" ]] && cp -r "$src/issues" "$dest/"
sed "1s/.*/# $name/" "$src/CLAUDE.md" > "$dest/CLAUDE.md"
find "$dest/.claude" -name '__pycache__' -prune -exec rm -rf {} +

cat > "$dest/.claude/AUTOPILOT" <<EOF
This is a throwaway test repo for the agent pipeline, made with new-repo.sh on $(date +%F).
This file lets /autobuild run here in autopilot: the orchestrator may accept suggested
answers, move cards to Ready and merge PRs that pass CI and review.
Never copy this file into a real project.
EOF

cat > "$dest/README.md" <<EOF
# $name

An autopilot test run of the multi-agent pipeline from
[mphomaaga/lab-booking](https://github.com/mphomaaga/lab-booking).

One command builds the app from a plan in \`plans/\`: in Claude Code, send
\`/autobuild plans/<plan>.md\`. Intake writes the spec, the architect designs it and
files the build issues, builders and reviewers work them in parallel, and the
orchestrator merges each PR once CI passes and the reviewer finds nothing
blocking. The run report is posted on the plan issue.

This repo is test material and may be deleted at any time.
EOF

cd "$dest"
git init -q -b main
git add -A
git commit -q -m "Agent pipeline kit for an autopilot test run"
gh repo create "$owner/$name" --public --source . --push \
  --description "Autopilot test run of the agent pipeline (throwaway)" > /dev/null
gh label create plan  --color 6cc2bf --description "A project plan for the intake agent" --force > /dev/null
gh label create stuck --color ac155c --description "Autopilot couldn't finish this issue" --force > /dev/null

echo
echo "Done: https://github.com/$owner/$name (cloned at $dest)"
echo "Plans available:"; ls "$dest/plans" 2>/dev/null | sed 's/^/  plans\//' || echo "  (none: add one to plans/)"
echo
echo "Next: open a new Claude Code session in $dest and send"
echo "  /autobuild plans/<plan>.md"
