#!/usr/bin/env python3
# filename: scripts/merge_wait.py
"""[MERGE-WAIT-STEM-1] Wait until a brief's route is on its repo's merge target — the one waiter every lane uses.

LESSONS L-748 (S7-CORE-77, George 2026-12-09 08:40 ET "all recs"): a session waiter grepped `git log` for
"fix: <stem>"; route 1143e3a merged as "TEN-2-PRACTICE-STAMP-1e3a (1143e3a, Kanban 1321)", the waiter never fired,
and the queue sat idle 06:41 -> 07:25. This waiter asks, in order:
  1. canon_assert.route_merged(repo, stem) — the route branch on the merge target (merge commit, reflog
     fast-forward, or branch ref): the same answer A11 / B6 use (A13: one owner per fact);
  2. a first-parent subject on the merge target (newest MERGE_WAIT_SCAN) that names the route: the whole stem
     ("fix: <stem> — n briefs"), or the stem's row token right after "(" and before "," ";" or ")"
     ("<NAME> (<token>, Kanban N)", "<NAME> (<token>; …)"). The row token is the stem with its tier zeros dropped,
     up to its first "-" (0000000736-crisis-line-avs-2 -> 736; 1143e3a-ten2-… -> 1143e3a; 0000h1-hrt-… -> h1).

Read-only: git log / rev-parse / reflog only (canon_assert's own reads); it never fetches, checks out or writes.

Use:
  python3 scripts/merge_wait.py <stem-or-brief-file> --repo clinical-mp [--timeout 14400] [--poll 30]
  python3 scripts/merge_wait.py <stem> --repo orchestrator --once        # ask once, do not wait
Exit: 0 merged (one line: "MERGED <stem> <sha8> [<evidence>] <subject>"); 1 not merged by --timeout (or --once);
2 usage / repo not configured / merge target unreadable; 3 the route landed as a STOP / PARTIAL (its subject starts
"stop: " or "partial: ", route_commit_message's form) — on main, but a chain must not fire its next brief on it.
"""
import argparse
import re
import sys
import time
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import canon_assert  # noqa: E402

MERGE_WAIT_SCAN = 300
POLL_S = 30.0
STOPPED_PREFIXES = ("stop: ", "partial: ")


def stem_of(arg: str) -> str:
    """A brief path or filename -> its stem; a bare stem stays as it is."""
    name = Path(arg).name
    return name[:-3] if name.endswith(".md") else name


def row_token(stem: str) -> str:
    """The stem's row token: tier zeros dropped, up to the first '-' (see the module text)."""
    head = stem.split("-", 1)[0]
    stripped = head.lstrip("0")
    return stripped or head


def subject_names(subject: str, stem: str) -> bool:
    """True when a merge-target subject names the route `stem` (the whole stem, or its row token after '(')."""
    if re.search(r"(?<![\w-])" + re.escape(stem) + r"(?![\w-])", subject):
        return True
    tok = row_token(stem)
    if len(tok) < 2:
        return False
    return re.search(r"\(" + re.escape(tok) + r"\s*[,;)]", subject) is not None


def merged(repo: "canon_assert.QueueRepo", stem: str, scan: int = MERGE_WAIT_SCAN) -> Optional[tuple]:
    """(sha, subject, evidence) when `stem`'s route is on repo's merge target, else None."""
    landed = canon_assert.route_merged(repo, stem)
    if landed:
        return landed
    out = canon_assert.git(repo.path, "log", repo.merge_target, "--first-parent", "-n", str(scan),
                           "--format=%H\x1f%s") or ""
    for line in out.splitlines():
        sha, _, subject = line.partition("\x1f")
        if subject_names(subject, stem):
            return sha, subject, "subject names the route"
    return None


def wait(repo, stem: str, timeout_s: float, poll_s: float, once: bool = False,
         sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> tuple:
    """(exit code, line). Polls `merged` every poll_s until it answers or timeout_s passes (0 = no limit)."""
    start = clock()
    while True:
        hit = merged(repo, stem)
        if hit:
            sha, subject, evidence = hit
            if subject.startswith(STOPPED_PREFIXES):
                return 3, f"STOPPED {stem} {sha[:8]} [{evidence}] {subject}"
            return 0, f"MERGED {stem} {sha[:8]} [{evidence}] {subject}"
        waited = clock() - start
        if once or (timeout_s and waited >= timeout_s):
            return 1, f"NOT MERGED {stem} on {repo.name}/{repo.merge_target} after {int(waited)} s"
        sleep(poll_s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="merge_wait.py", description=__doc__.split("\n")[0])
    ap.add_argument("brief", help="the brief's stem, filename or path")
    ap.add_argument("--repo", required=True, help="a repo name from config/repos.yaml")
    ap.add_argument("--timeout", type=float, default=0.0, help="seconds; 0 = wait without limit")
    ap.add_argument("--poll", type=float, default=POLL_S)
    ap.add_argument("--once", action="store_true", help="ask once and exit")
    a = ap.parse_args(argv)
    import prefire   # the config reader A11 uses: repo name -> QueueRepo
    repo = prefire.queue_repo(a.repo)
    if repo is None:
        print(f"merge_wait: repo '{a.repo}' is not in config/repos.yaml", file=sys.stderr)
        return 2
    if canon_assert.git(repo.path, "rev-parse", "--verify", "--quiet", repo.merge_target) is None:
        print(f"merge_wait: {repo.path} has no readable {repo.merge_target}", file=sys.stderr)
        return 2
    stem = stem_of(a.brief)
    rc, line = wait(repo, stem, a.timeout, max(a.poll, 1.0), once=a.once)
    print(line, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
