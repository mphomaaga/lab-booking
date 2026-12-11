#!/usr/bin/env bash
# update-kit.sh: brings an existing autopilot test repo up to date with this repo's pipeline.
#
#   bash .claude/skills/autobuild/update-kit.sh <repo folder name>
#
# Run it from the repo that holds the pipeline (lab-booking). It copies the current
# agents, skills, CLAUDE.md, plans/ and issues/ into ~/<repo folder name>, commits
# and pushes to its main branch. App code is never touched. It refuses unless that
# repo has .claude/AUTOPILOT (a throwaway test repo) and no uncommitted changes.

set -euo pipefail

die() { echo "update-kit: $*" >&2; exit 1; }

name="${1:-}"
[[ "$name" =~ ^[A-Za-z0-9_.-]+$ ]] || die "usage: bash .claude/skills/autobuild/update-kit.sh <repo folder name>"

src="$(git rev-parse --show-toplevel)"
[[ -d "$src/.claude/agents" && -f "$src/.claude/skills/autobuild/ship.py" ]] \
  || die "run this from the repo that holds the pipeline (it needs .claude/agents and .claude/skills/autobuild)"

dest="$HOME/$name"
[[ -d "$dest/.git" ]] || die "$dest isn't a git repo"
[[ -f "$dest/.claude/AUTOPILOT" ]] || die "$dest has no .claude/AUTOPILOT, so it isn't a test repo. Refusing to touch it"
[[ "$(cd "$dest" && pwd -P)" != "$(cd "$src" && pwd -P)" ]] || die "that's this repo"

cd "$dest"
[[ -z "$(git status --porcelain)" ]] || die "$dest has uncommitted changes. Commit or remove them first"
git fetch -q origin main
git checkout -q main
git merge -q --ff-only origin/main || die "$dest's main has commits that aren't on GitHub. Sort that out first"

echo "Updating the pipeline in $dest"
rm -rf .claude/agents .claude/skills
cp -r "$src/.claude/agents" "$src/.claude/skills" .claude/
find .claude -name '__pycache__' -prune -exec rm -rf {} +
sed "1s/.*/# $name/" "$src/CLAUDE.md" > CLAUDE.md
grep -qxF '.claude/import-*.md' .gitignore 2>/dev/null || printf '%s\n' '# Issue lists the importer agent writes during an autopilot run' '.claude/import-*.md' >> .gitignore
for d in plans issues; do
  [[ -d "$src/$d" ]] && mkdir -p "$d" && cp -r "$src/$d/." "$d/"
done

git add -A .claude CLAUDE.md .gitignore plans issues 2>/dev/null || git add -A .claude CLAUDE.md .gitignore
if git diff --cached --quiet; then
  echo "Already up to date. Nothing to commit."
  exit 0
fi
git diff --cached --stat | tail -1
git commit -q -m "Update the agent pipeline kit from lab-booking"
git push -q origin main

echo
echo "Done: $dest is up to date with the pipeline and pushed."
echo "Issue lists available:"; ls issues 2>/dev/null | sed 's/^/  issues\//' || echo "  (none)"
