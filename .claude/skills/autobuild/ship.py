#!/usr/bin/env python3
"""ship.py: the helper behind the /autobuild autopilot.

It does the steps that must be exact (finding the plan issue, reading the
spec's status, working out what's ready to build, and the merge gate) so the
orchestrator doesn't have to judge them by eye. It uses GitHub's REST API only,
which leaves the GraphQL budget for board.sh.

  python3 .claude/skills/autobuild/ship.py preflight
  python3 .claude/skills/autobuild/ship.py plan-issue <plan file>
  python3 .claude/skills/autobuild/ship.py plan-issue <issue-list file> [--body <importer's list>]
  python3 .claude/skills/autobuild/ship.py spec-status <plan issue>
  python3 .claude/skills/autobuild/ship.py answer <plan issue>
  python3 .claude/skills/autobuild/ship.py approve <issue> [<issue> ...]
  python3 .claude/skills/autobuild/ship.py state <plan issue>
  python3 .claude/skills/autobuild/ship.py wait-ci <pr> [max minutes, default 9]
  python3 .claude/skills/autobuild/ship.py merge <pr> [--dry-run]
  python3 .claude/skills/autobuild/ship.py stuck <issue> "<reason>"
  python3 .claude/skills/autobuild/ship.py verify
  python3 .claude/skills/autobuild/ship.py cleanup
  python3 .claude/skills/autobuild/ship.py log "<text>"
  python3 .claude/skills/autobuild/ship.py report <plan issue>

answer, approve, merge and stuck refuse to run unless the repo contains
.claude/AUTOPILOT (a throwaway test repo). Everything else only reads.
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ORCH = "🤖 Orchestrator (autopilot)"
INTAKE_SPEC = re.compile(r"^🤖 Intake agent: spec v(\d+)")
MAX_FIX_ROUNDS = 2


def die(msg):
    print(f"ship: {msg}", file=sys.stderr)
    sys.exit(1)


def refuse(msg):
    print(f"REFUSED: {msg}")
    sys.exit(2)


def run(args, check=True, input=None, env=None, cwd=None):
    p = subprocess.run(args, capture_output=True, text=True, input=input, env=env, cwd=cwd)
    if check and p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip()
        if "rate limit" in err.lower():
            die(f"GitHub rate limit hit: {err}\nStop and report this. Resume later with the same /autobuild command.")
        die(f"command failed: {' '.join(args)}\n{err}")
    return p


# ---------- repo and GitHub ----------

def root():
    return Path(run(["git", "rev-parse", "--show-toplevel"]).stdout.strip())


def repo():
    r = os.environ.get("SHIP_REPO")
    if not r:
        url = run(["git", "remote", "get-url", "origin"]).stdout.strip().rstrip("/")
        url = re.sub(r"\.git$", "", url)
        parts = re.split(r"[/:]", url)
        r = f"{parts[-2]}/{parts[-1]}"
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", r):
        die(f"can't tell which GitHub repo this is (got '{r}')")
    return r


def api(path, method="GET", payload=None, check=True):
    args = ["gh", "api", "-X", method, "-H", "Accept: application/vnd.github+json", path]
    inp = None
    if payload is not None:
        args += ["--input", "-"]
        inp = json.dumps(payload)
    p = run(args, check=check, input=inp)
    if not check and p.returncode != 0:
        return None
    out = p.stdout.strip()
    return json.loads(out) if out else None


def api_list(path):
    sep = "&" if "?" in path else "?"
    items, page = [], 1
    while True:
        chunk = api(f"{path}{sep}per_page=100&page={page}") or []
        items += chunk
        if len(chunk) < 100:
            return items
        page += 1


def require_autopilot():
    if not (root() / ".claude" / "AUTOPILOT").exists():
        refuse("autopilot is off in this repo: there's no .claude/AUTOPILOT. "
               "Autopilot runs only in throwaway test repos made with new-repo.sh. "
               "Here a human approves every gate.")


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def now():
    return dt.datetime.now(dt.timezone.utc)


def mins(a, b):
    return f"{(b - a).total_seconds() / 60:.0f} min" if a and b else "-"


# ---------- run log ----------

def log_path():
    d = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "ship"
    d.mkdir(parents=True, exist_ok=True)
    return d / (repo().replace("/", "__") + ".log")


def log(text):
    stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    with open(log_path(), "a") as f:
        f.write(f"{stamp}  {text}\n")


# ---------- comments, CI and reviews ----------

def comments(n):
    return api_list(f"repos/{R}/issues/{n}/comments")


def ci_status(sha):
    """NONE | PENDING | PASS | FAIL, plus a short detail."""
    runs = (api(f"repos/{R}/commits/{sha}/check-runs?per_page=100") or {}).get("check_runs", [])
    if not runs:
        return "NONE", "no checks"
    pending = [c["name"] for c in runs if c["status"] != "completed"]
    failed = [c["name"] for c in runs
              if c["status"] == "completed" and c["conclusion"] not in ("success", "skipped", "neutral")]
    if failed:
        return "FAIL", "failed: " + ", ".join(failed)
    if pending:
        return "PENDING", "running: " + ", ".join(pending)
    return "PASS", "passed: " + ", ".join(sorted({c["name"] for c in runs}))


def latest_review(pr_number, head_sha, cs=None):
    """The reviewer agent's latest verdict, and whether it's for the PR's latest commit."""
    cs = cs if cs is not None else comments(pr_number)
    revs = [c for c in cs if c["body"].lstrip().startswith("🤖 Reviewer agent")]
    if not revs:
        return None
    c = revs[-1]
    body = c["body"]
    m = re.search(r"Verdict:?\**:?\s*`?(Ready to merge|Changes needed)", body, re.I)
    verdict = {"ready to merge": "READY", "changes needed": "CHANGES"}.get(m.group(1).lower(), "?") if m else "?"
    blocking_none = re.search(r"Blocking:?\**:?\s*`?none\b", body, re.I) is not None
    m = re.search(r"Reviewed commit:?\**:?\s*`?([0-9a-f]{7,40})", body, re.I)
    if m:
        current = head_sha.startswith(m.group(1))
    else:  # older format: the review must be newer than the latest commit
        commit = api(f"repos/{R}/commits/{head_sha}")
        current = ts(c["created_at"]) >= ts(commit["commit"]["committer"]["date"])
    return {"verdict": verdict, "blocking_none": blocking_none, "current": current,
            "url": c["html_url"], "created_at": c["created_at"]}


def fix_rounds(cs):
    return sum(1 for c in cs if c["body"].lstrip().startswith("🤖 Builder agent (fix)"))


# ---------- commands ----------

def cmd_preflight():
    ok = True

    def line(status, text):
        nonlocal ok
        ok = ok and status != "FAIL"
        print(f"{status:4}  {text}")

    line("OK", f"repo {R}")
    if (root() / ".claude" / "AUTOPILOT").exists():
        line("OK", "autopilot allowed here (.claude/AUTOPILOT)")
    else:
        line("FAIL", "no .claude/AUTOPILOT: this isn't a test repo, so autopilot won't run here")
    who = api("user", check=False)
    line("OK" if who else "FAIL", f"gh can reach GitHub as {who['login']}" if who else "gh can't reach GitHub (run gh auth status)")
    py = shutil.which("python3.12")
    if py:
        line("OK", f"python3.12 at {py}")
    else:
        v = run([sys.executable, "--version"], check=False).stdout.strip()
        line("WARN", f"no python3.12 on PATH (python3 is {v}); builders need 3.12 for the backend")
    node = shutil.which("node")
    if node:
        v = run(["node", "--version"], check=False).stdout.strip()
        major = int(re.sub(r"\D.*", "", v.lstrip("v")) or 0)
        line("OK" if major >= 18 else "FAIL", f"node {v} at {node}")
    else:
        line("FAIL", "node isn't on PATH")
    line("OK" if shutil.which("npm") else "FAIL", "npm on PATH")
    default = api(f"repos/{R}")["default_branch"]
    existing = api(f"repos/{R}/contents/docs/spec.md?ref={default}", check=False) is not None
    line("INFO", "APP: existing (docs/spec.md is on main), so this is a change run" if existing
         else "APP: new (no docs/spec.md on main)")
    line("OK" if shutil.which("docker") else "INFO",
         "docker on PATH" if shutil.which("docker") else "no docker here: images get built in CI only")
    if ok:  # only write to GitHub in a repo where autopilot is allowed
        for name, color, desc in [("plan", "6cc2bf", "A project plan for the intake agent"),
                                  ("stuck", "ac155c", "Autopilot couldn't finish this issue")]:
            api(f"repos/{R}/labels", "POST", {"name": name, "color": color, "description": desc}, check=False)
        line("OK", "labels plan and stuck exist")
    rl = api("rate_limit")["resources"]
    for k in ("core", "graphql"):
        left = rl[k]["remaining"]
        reset = dt.datetime.fromtimestamp(rl[k]["reset"]).astimezone().strftime("%H:%M")
        line("OK" if left > 1000 else "WARN", f"GitHub {k} API budget: {left} of {rl[k]['limit']} left (resets {reset})")
    if not ok:
        sys.exit(1)


def is_issue_list(path):
    """An issue-list run: the file is in issues/, or is a PDF."""
    return path.parent.name == "issues" or path.suffix.lower() == ".pdf"


def cmd_plan_issue(plan_file, body_file=None):
    """Prints the plan issue's number, reusing an open one with the same title.
    For an issue list (a file in issues/ or a PDF) with no plan issue yet, it needs
    the importer's list: without --body it prints NEEDS_IMPORT and exits 3."""
    path = Path(plan_file)
    if not path.is_absolute():
        path = root() / path
    if not path.is_file():
        die(f"no plan file at {path}")
    issues_mode = is_issue_list(path)
    title = f"Issues: {path.stem}" if issues_mode else f"Plan: {path.stem}"
    for i in api_list(f"repos/{R}/issues?labels=plan&state=open"):
        if i["title"] == title and "pull_request" not in i:
            print(i["number"])
            return
    if issues_mode:
        if not body_file:
            print("NEEDS_IMPORT: run the importer agent on this file, then plan-issue again with --body <its list>")
            sys.exit(3)
        body = Path(body_file).read_text()
        if not body.lstrip().startswith("# Issue list:"):
            die(f"{body_file} isn't an importer list (it must start with '# Issue list:')")
    else:
        body = path.read_text()
    issue = api(f"repos/{R}/issues", "POST", {"title": title, "body": body, "labels": ["plan"]})
    n = issue["number"]
    run(["bash", str(root() / ".claude/skills/board-ops/board.sh"), "card", str(n), "Inbox"])
    log(f"plan issue #{n} ({title}) created from {plan_file}")
    print(n)


def spec_state(plan):
    """Returns (state, detail). States: NO_SPEC, NEEDS_INFO, ANSWERED, ARCHITECT_ASKED, COMPLETE."""
    cs = comments(plan)
    spec_i = max((i for i, c in enumerate(cs) if INTAKE_SPEC.match(c["body"].lstrip())), default=None)
    if spec_i is None:
        later = cs
        version, complete, detail = 0, False, "no spec yet"
    else:
        body = cs[spec_i]["body"]
        version = int(INTAKE_SPEC.match(body.lstrip()).group(1))
        status = re.search(r"\*\*Status:\*\*\s*([^\n]+)", body)
        status = status.group(1).strip() if status else "?"
        # Section 11 (changes since last version) may mention removed tags, so it doesn't count.
        pending = len(re.findall(r"\[pending Q\d+\]", re.split(r"\n#+\s*11\.", body)[0]))
        zero = re.search(r"\b0 blocking questions?, 0 non-blocking", status) is not None
        complete = status.lower().startswith("complete") and zero and pending == 0
        detail = f"spec v{version}: {status}; {pending} [pending] tags"
        later = cs[spec_i + 1:]
    def is_question(c):  # the architect paused to ask, rather than reporting a finished design
        b = c["body"].lstrip()
        return b.startswith("🤖 Architect agent") and "/pull/" not in b and re.search(r"suggested answer", b, re.I)

    def is_answer(c):  # the orchestrator accepting suggestions, or any human reply
        b = c["body"].lstrip()
        return (b.startswith(ORCH) and "Accept" in b) or not b.startswith("🤖")

    last_q = max((i for i, c in enumerate(later) if is_question(c)), default=None)
    last_a = max((i for i, c in enumerate(later) if is_answer(c)), default=None)
    if spec_i is None:
        return "NO_SPEC", detail, version
    if last_q is not None and (last_a is None or last_a < last_q):
        return "ARCHITECT_ASKED", detail + "; the architect asked questions after it", version
    if last_a is not None:
        return "ANSWERED", detail + "; answers posted after it, so intake must write the next version", version
    if complete:
        return "COMPLETE", detail, version
    return "NEEDS_INFO", detail, version


def cmd_spec_status(plan):
    state, detail, _ = spec_state(plan)
    nxt = {"NO_SPEC": "run the intake agent",
           "NEEDS_INFO": "run: ship.py answer, then the intake agent",
           "ARCHITECT_ASKED": "run: ship.py answer, then the intake agent",
           "ANSWERED": "run the intake agent",
           "COMPLETE": "approve the plan card and run the architect"}[state]
    print(f"{state}  ({detail})\nNEXT: {nxt}")


def cmd_answer(plan):
    require_autopilot()
    state, detail, version = spec_state(plan)
    if state not in ("NEEDS_INFO", "ARCHITECT_ASKED"):
        refuse(f"nothing to answer: {state} ({detail})")
    body = (f"{ORCH}\n\n"
            f"Accept all suggested answers: every open question in spec v{version}, "
            "and any question the architect agent asked after it.\n\n"
            "This is an autopilot run started with `/autobuild`. No human has read these answers yet, "
            "so tag everything this settles `[assumed]`, not `[answer]`.")
    api(f"repos/{R}/issues/{plan}/comments", "POST", {"body": body})
    log(f"accepted suggested answers on #{plan} (spec v{version}, {state})")
    print(f"posted: accepted the suggested answers on #{plan}")


def cmd_approve(issues):
    require_autopilot()
    env = dict(os.environ, BOARD_HUMAN="1")
    for n in issues:
        p = run(["bash", str(root() / ".claude/skills/board-ops/board.sh"), "move", str(int(n)), "Ready"], env=env)
        print(p.stdout.strip())
    log(f"approved to Ready: {' '.join('#' + str(n) for n in issues)}")


def gather(plan):
    issues = [i for i in api_list(f"repos/{R}/issues/{plan}/sub_issues") if "pull_request" not in i]
    pulls = api_list(f"repos/{R}/pulls?state=all")
    by_issue, design = {}, None
    for p in pulls:
        ref = p["head"]["ref"]
        if ref == f"architect/issue-{plan}-design":
            design = design or p  # newest first
            continue
        m = re.search(r"issue-(\d+)-", ref)
        if m:
            by_issue.setdefault(int(m.group(1)), []).append(p)
    return issues, by_issue, design


def classify(issue, prs):
    """One build issue -> dict with its state and what to do next."""
    n = issue["number"]
    labels = {l["name"] for l in issue.get("labels", [])}
    row = {"n": n, "title": issue["title"], "pr": None, "ci": "-", "review": "-", "fixes": 0,
           "blockers": [], "state": None, "detail": ""}
    open_prs = [p for p in prs if p["state"] == "open"]
    merged = [p for p in prs if p.get("merged_at")]
    if issue["state"] == "closed":
        row.update(state="DONE", pr=(merged[0]["number"] if merged else None))
        return row
    if "stuck" in labels:
        row["state"] = "STUCK"
    if open_prs:
        p = api(f"repos/{R}/pulls/{open_prs[0]['number']}")  # the list leaves out mergeable
        sha = p["head"]["sha"]
        row["pr"] = p["number"]
        ci, ci_detail = ci_status(sha)
        cs = comments(p["number"])
        rv = latest_review(p["number"], sha, cs)
        row["ci"], row["fixes"] = ci, fix_rounds(cs)
        row["review"] = ("-" if not rv else (rv["verdict"] if rv["current"] else rv["verdict"] + " (old commit)"))
        if row["state"] == "STUCK":
            return row
        if p.get("mergeable") is False:
            row.update(state="FIX", detail="conflicts with main")
        elif ci == "FAIL":
            row.update(state="FIX", detail=ci_detail)
        elif not rv or not rv["current"]:
            row["state"] = "REVIEW"
        elif rv["verdict"] == "CHANGES" or not rv["blocking_none"]:
            row.update(state="FIX", detail=f"reviewer: {rv['url']}")
        elif ci in ("PENDING", "NONE"):
            row.update(state="WAIT_CI", detail=ci_detail)
        else:
            row["state"] = "MERGE"
        if row["state"] == "FIX" and row["fixes"] >= MAX_FIX_ROUNDS:
            row.update(state="STUCK", detail=f"{row['fixes']} fix rounds used; " + row["detail"])
        return row
    if merged:
        row.update(state="DONE", pr=merged[0]["number"], detail="PR merged; issue still open")
        return row
    if row["state"] == "STUCK":
        return row
    blockers = api_list(f"repos/{R}/issues/{n}/dependencies/blocked_by")
    row["blockers"] = [b["number"] for b in blockers if b["state"] == "open"]
    row["state"] = "BLOCKED" if row["blockers"] else "BUILD"
    return row


def cmd_state(plan):
    issues, by_issue, design = gather(plan)
    if design:
        d_state = "merged" if design.get("merged_at") else design["state"]
        print(f"DESIGN_PR: #{design['number']} {d_state}")
    else:
        print("DESIGN_PR: none yet")
    if not issues:
        print("No build issues yet (they're sub-issues of the plan issue).")
        return
    rows = [classify(i, by_issue.get(i["number"], [])) for i in issues]
    stuck = {r["n"] for r in rows if r["state"] == "STUCK"}
    for r in rows:
        if r["state"] == "BLOCKED" and stuck.intersection(r["blockers"]):
            r["detail"] = "waits on a stuck issue"
    print(f"\n{'issue':>6}  {'state':8} {'PR':>5}  {'CI':8} {'review':20} fixes  title")
    for r in rows:
        pr = f"#{r['pr']}" if r["pr"] else "-"
        extra = f"  [blocked by {', '.join('#' + str(b) for b in r['blockers'])}]" if r["blockers"] else ""
        extra += f"  ({r['detail']})" if r["detail"] else ""
        print(f"{'#' + str(r['n']):>6}  {r['state']:8} {pr:>5}  {r['ci']:8} {r['review']:20} {r['fixes']:>5}  {r['title']}{extra}")
    print()
    for state in ("MERGE", "WAIT_CI", "REVIEW", "FIX", "BUILD", "BLOCKED", "STUCK"):
        picked = [r for r in rows if r["state"] == state]
        if state in ("MERGE", "WAIT_CI", "REVIEW", "FIX"):
            items = " ".join(f"PR#{r['pr']}(issue#{r['n']})" for r in picked)
        else:
            items = " ".join(f"#{r['n']}" for r in picked)
        print(f"{state}: {items}")
    done = sum(r["state"] == "DONE" for r in rows)
    print(f"DONE: {done} of {len(rows)}")
    active = [r for r in rows if r["state"] in ("MERGE", "WAIT_CI", "REVIEW", "FIX", "BUILD")]
    if done == len(rows):
        print("RESULT: every build issue is done")
    elif not active:
        print("RESULT: nothing left that can move (the rest is stuck or waits on stuck issues)")


def cmd_wait_ci(pr, max_min=9.0):
    sha = api(f"repos/{R}/pulls/{pr}")["head"]["sha"]
    start = time.time()
    while True:
        state, detail = ci_status(sha)
        waited = time.time() - start
        if state in ("PASS", "FAIL"):
            print(f"{state}: {detail}")
            return
        if state == "NONE" and waited > 120:
            print("NONE: no CI checks started on this PR's latest commit within 2 minutes")
            return
        if waited > max_min * 60:
            print(f"PENDING: {detail}. Still running after {max_min:g} min: run wait-ci again")
            return
        time.sleep(20)


def merge_gate(pr):
    """Checks every merge rule. Calls refuse() on the first one that fails.
    Returns (pull request, head sha, branch, description of the gates passed)."""
    p = api(f"repos/{R}/pulls/{pr}")
    if p["state"] != "open":
        refuse(f"PR #{pr} isn't open (it's {p['state']})")
    if p.get("draft"):
        refuse(f"PR #{pr} is a draft")
    default = api(f"repos/{R}")["default_branch"]
    if p["base"]["ref"] != default:
        refuse(f"PR #{pr} targets {p['base']['ref']}, not {default}")
    sha, ref = p["head"]["sha"], p["head"]["ref"]
    files = [f["filename"] for f in api_list(f"repos/{R}/pulls/{pr}/files")]
    design = re.fullmatch(r"architect/issue-\d+-design", ref) is not None
    if design and not all(f.startswith("docs/") for f in files):
        refuse(f"design PR #{pr} changes files outside docs/: "
               + ", ".join(f for f in files if not f.startswith("docs/")))
    ci, detail = ci_status(sha)
    if ci == "FAIL":
        refuse(f"CI failed on the latest commit ({detail})")
    if ci == "PENDING":
        refuse(f"CI is still running ({detail}). Run wait-ci first")
    if ci == "NONE" and not design:
        refuse("no CI ran on the latest commit. A build PR can't merge without passing CI")
    if not design:
        rv = latest_review(pr, sha)
        if not rv:
            refuse("the reviewer agent hasn't reviewed this PR")
        if not rv["current"]:
            refuse("the reviewer's verdict is for an older commit. Run the reviewer again")
        if rv["verdict"] != "READY":
            refuse(f"the reviewer's verdict is {rv['verdict']}, not Ready to merge ({rv['url']})")
        if not rv["blocking_none"]:
            refuse(f"the reviewer's comment doesn't say '**Blocking:** none' ({rv['url']})")
    for _ in range(6):  # GitHub works out mergeability in the background
        if p.get("mergeable") is not None:
            break
        time.sleep(5)
        p = api(f"repos/{R}/pulls/{pr}")
    if p.get("mergeable") is False:
        refuse("the PR conflicts with main. Send a builder fix round to merge main into it")
    if design:
        gates = "design PR, docs/ only" + (f", CI {detail}" if ci == "PASS" else ", no CI yet")
    else:
        gates = f"CI {detail}; reviewer: Ready to merge, no blocking findings, on {sha[:7]}"
    return p, sha, ref, gates


def cmd_merge(pr, dry_run=False):
    require_autopilot()
    p, sha, ref, gates = merge_gate(pr)
    if dry_run:
        print(f"DRY RUN: would squash-merge PR #{pr} ({gates})")
        return
    # Passing sha makes GitHub refuse if someone pushed after these checks.
    api(f"repos/{R}/pulls/{pr}/merge", "PUT", {"merge_method": "squash", "sha": sha})
    api(f"repos/{R}/git/refs/heads/{ref}", "DELETE", check=False)
    log(f"merged PR #{pr} ({p['title']}); {gates}")
    print(f"MERGED: PR #{pr} squash-merged ({gates}); branch {ref} deleted")


def cmd_stuck(n, reason):
    require_autopilot()
    api(f"repos/{R}/issues/{n}/labels", "POST", {"labels": ["stuck"]})
    api(f"repos/{R}/issues/{n}/comments", "POST",
        {"body": f"{ORCH}\n\n**Stuck:** {reason}\n\nAutopilot stopped working on this issue. "
                 "Issues that depend on it won't start. A human needs to look at it."})
    log(f"marked #{n} stuck: {reason}")
    print(f"#{n} marked stuck")


def cmd_verify():
    top = root()
    default = api(f"repos/{R}")["default_branch"]
    run(["git", "fetch", "origin", default])
    d = Path(tempfile.gettempdir()) / f"ship-verify-{R.replace('/', '__')}"
    if d.exists():
        run(["git", "worktree", "remove", "--force", str(d)], check=False)
        shutil.rmtree(d, ignore_errors=True)
    run(["git", "worktree", "add", "--detach", str(d), f"origin/{default}"], cwd=top)
    head = run(["git", "rev-parse", "--short", "HEAD"], cwd=d).stdout.strip()
    print(f"Checked out a fresh copy of {default} ({head}) at {d}")
    results = []

    def step(name, args, cwd):
        p = run(args, check=False, cwd=cwd)
        tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-6:])
        results.append((name, p.returncode == 0, tail))
        return p.returncode == 0

    be = d / "backend"
    if (be / "pyproject.toml").exists():
        py = shutil.which("python3.12") or sys.executable
        if step("backend: create venv", [py, "-m", "venv", ".venv"], be) and \
                step("backend: install", [".venv/bin/pip", "install", "-q", "-e", ".[dev]"], be):
            step("backend: pytest", [".venv/bin/python", "-m", "pytest", "-q"], be)
    else:
        results.append(("backend", False, "no backend/pyproject.toml"))
    fe = d / "frontend"
    if (fe / "package.json").exists():
        if step("frontend: npm ci", ["npm", "ci", "--no-audit", "--no-fund"], fe):
            step("frontend: npm run build", ["npm", "run", "build"], fe)
    else:
        results.append(("frontend", False, "no frontend/package.json"))
    for name, ok, tail in results:
        print(f"\n{'PASS' if ok else 'FAIL'}  {name}")
        if not ok or "pytest" in name:
            print("      " + tail.replace("\n", "\n      "))
    passed = all(ok for _, ok, _ in results)
    log(f"final check on {default} {head}: {'PASS' if passed else 'FAIL'}")
    print(f"\nVERIFY: {'PASS' if passed else 'FAIL'}. The copy stays at {d} for the smoke test; cleanup removes it.")


def cmd_cleanup():
    top = root()
    out = run(["git", "worktree", "list", "--porcelain"]).stdout
    paths = [l.split(" ", 1)[1] for l in out.splitlines() if l.startswith("worktree ")]
    verify = str(Path(tempfile.gettempdir()) / f"ship-verify-{R.replace('/', '__')}")
    here = str(Path.cwd().resolve())
    for p in paths:
        if p == verify:
            run(["git", "worktree", "remove", "--force", p], check=False, cwd=top)
            print(f"removed the final-check copy {p}")
        elif "/.claude/worktrees/agent-" in p and not here.startswith(p):
            r = run(["git", "worktree", "remove", p], check=False, cwd=top)
            print(f"{'removed' if r.returncode == 0 else 'left (has changes)'}  {p}")
    run(["git", "worktree", "prune"], check=False, cwd=top)


def cmd_report(plan):
    issues, by_issue, design = gather(plan)
    rows = [classify(i, by_issue.get(i["number"], [])) for i in issues]
    cs = comments(plan)
    specs = [c for c in cs if INTAKE_SPEC.match(c["body"].lstrip())]
    last = specs[-1]["body"] if specs else ""
    rounds = sum(1 for c in cs if c["body"].lstrip().startswith(ORCH) and "Accept" in c["body"])
    lines = log_path().read_text().splitlines() if log_path().exists() else []
    start = ts(lines[0][:25]) if lines else None
    print(f"## Run report: {R}, plan #{plan}\n")
    print(f"- Started: {lines[0][:25] if lines else '?'}; report at "
          f"{dt.datetime.now().astimezone().isoformat(timespec='seconds')} "
          f"({mins(start, now()) if start else '?'} so far)")
    print(f"- Spec: {len(specs)} versions, {rounds} autopilot answer rounds; latest has "
          f"{last.count('[assumed]')} `[assumed]`, {last.count('[default]')} `[default]`, "
          f"{last.count('[plan]')} `[plan]` items")
    print(f"- Design PR: " + (f"#{design['number']} ({'merged' if design.get('merged_at') else design['state']})"
                               if design else "none"))
    done = sum(r["state"] == "DONE" for r in rows)
    print(f"- Build issues: {done} of {len(rows)} done; "
          f"{sum(r['state'] == 'STUCK' for r in rows)} stuck\n")
    print("| Issue | From list | State | PR | Opened → merged | Fix rounds | Reviews asking for changes |")
    print("|---|---|---|---|---|---|---|")
    bodies = {i["number"]: i.get("body") or "" for i in issues}
    for r in rows:
        prs = by_issue.get(r["n"], [])
        p = next((x for x in prs if x.get("merged_at")), prs[0] if prs else None)
        took, changes, fixes = "-", 0, 0
        if p:
            took = mins(ts(p["created_at"]), ts(p.get("merged_at"))) if p.get("merged_at") else "not merged"
            pcs = comments(p["number"])
            fixes = fix_rounds(pcs)
            changes = sum(1 for c in pcs if c["body"].lstrip().startswith("🤖 Reviewer agent")
                          and re.search(r"Verdict:?\**:?\s*`?Changes needed", c["body"], re.I))
        m = re.search(r"\*\*Source:\*\*\s*([^\n]+?)(?: in the issue list)?\s*$", bodies.get(r["n"], ""), re.M)
        src = m.group(1).strip() if m else "-"
        print(f"| #{r['n']} {r['title']} | {src} | {r['state']} | {('#' + str(p['number'])) if p else '-'} "
              f"| {took} | {fixes} | {changes} |")
    print("\n### Run log\n")
    for l in lines:
        print(f"- {l}")


def main():
    global R
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, args = a[0], a[1:]
    R = repo()

    def need(k):
        if len(args) < k:
            die(f"'{cmd}' needs {k} argument(s). Run with --help for usage")

    if cmd == "preflight":
        cmd_preflight()
    elif cmd == "plan-issue":
        need(1)
        body = args[args.index("--body") + 1] if "--body" in args and args.index("--body") + 1 < len(args) else None
        cmd_plan_issue(args[0], body)
    elif cmd == "spec-status":
        need(1); cmd_spec_status(int(args[0]))
    elif cmd == "answer":
        need(1); cmd_answer(int(args[0]))
    elif cmd == "approve":
        need(1); cmd_approve([int(x.lstrip("#")) for x in args])
    elif cmd == "state":
        need(1); cmd_state(int(args[0]))
    elif cmd == "wait-ci":
        need(1); cmd_wait_ci(int(args[0]), float(args[1]) if len(args) > 1 else 9.0)
    elif cmd == "merge":
        need(1); cmd_merge(int(args[0]), dry_run="--dry-run" in args)
    elif cmd == "stuck":
        need(2); cmd_stuck(int(args[0]), " ".join(args[1:]))
    elif cmd == "verify":
        cmd_verify()
    elif cmd == "cleanup":
        cmd_cleanup()
    elif cmd == "log":
        need(1); log(" ".join(args)); print("logged")
    elif cmd == "report":
        need(1); cmd_report(int(args[0]))
    else:
        die(f"unknown command '{cmd}'. Run with --help for usage")


R = ""
if __name__ == "__main__":
    main()
