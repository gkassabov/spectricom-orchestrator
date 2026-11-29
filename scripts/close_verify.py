#!/usr/bin/env python3
# filename: scripts/close_verify.py
"""[CLOSE-VERIFY-1] The rule #15 close-out check: every Kanban row a close-out marks MERGED is read back through
`orchestrator.py verify` before the bump lands.

Why (S7-CORE-64 first work 5, carried in hot.md item 10 and SESSION-BOOT; PDLC Retrospective S7-CORE-64 item 11):
1011 (`0982583`) made `orchestrator.py verify <stem>` say a handback FORMAT MISS, but no close script calls it — every
S7-CORE-66 close-out ancestor-checked its SHAs and read the handback by hand, so a missing `## STATUS`, a handback not
committed under briefs/, a STOPPED final status or a route with no orch log could still close as MERGED.

What it does, for each row of a kanban_bump updates file (`{"rows": {"<n>": {"state": "…"}}}`) whose state starts
`**MERGED` (`**MERGED**`, `**MERGED (slice 3b-1)**`; never `**NOT MERGED**`):
  * the row must name its handback (`briefs/<stem>.handback.md`) and a commit (the first backticked hex after MERGED);
  * `orchestrator.py verify <stem>` runs with NO --commit (verify then shows the orch log's merge commit, which holds
    the handback; the feature commit does not when the handback lands in a later `docs:` commit, so `--commit <feat>`
    reports a false FORMAT MISS — measured 2026-11-29 on 1085 / 1018 / 1089r), stdin closed;
  * any FORMAT MISS line, a STOPPED final status, no FINAL STATUS line, verify exit 2 (cannot verify) or any other
    non-zero verify exit is a refusal of that row;
  * the row's commit must be an ancestor of the merge target of the repo verify names (`git merge-base --is-ancestor`).

Usage:
  close_verify.py UPDATES.json [UPDATES.json …]
  close_verify.py --stem STEM --sha SHA            (one route closed by hand)
  [--orchestrator PATH]                            (default: the orchestrator.py beside this script's repo)
Exit: 0 every MERGED row verified · 1 a row refused (each named on its own line) · 2 usage, an unreadable updates file,
or no MERGED row in it.
Read-only apart from what `orchestrator.py verify` itself records (a FORMAT MISS line in logs/opx/format-misses.ndjson);
never runs queue_daemon.py; never touches a checkout.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
ORCHESTRATOR = ROOT / "orchestrator.py"
REPOS_CONFIG = ROOT / "config" / "repos.yaml"
VERIFY_TIMEOUT_S = 180
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2

MERGED_STATE_RE = re.compile(r"^\s*\*\*MERGED\b")
HANDBACK_RE = re.compile(r"briefs/([A-Za-z0-9._-]+?)\.handback\.md")
SHA_RE = re.compile(r"`([0-9a-f]{7,40})`")
VERIFY_HEAD_RE = re.compile(r"^verify \S+ — repo (\S+) \(.*\) · (.+)$")


def merged_rows(upd: dict) -> list[tuple[str, Optional[str], Optional[str]]]:
    """(row, stem or None, sha or None) for each row whose new state starts **MERGED. Pure."""
    out = []
    for row, cell in (upd.get("rows") or {}).items():
        state = (cell or {}).get("state") or ""
        if not MERGED_STATE_RE.match(state):
            continue
        hb = HANDBACK_RE.search(state)
        sha = SHA_RE.search(state)
        out.append((str(row), hb.group(1) if hb else None, sha.group(1) if sha else None))
    return out


def repo_from_verify(out: str) -> tuple[Optional[str], Optional[str]]:
    """(repo name, repo dir) from verify's first line, else (None, None). Pure."""
    for line in out.splitlines():
        m = VERIFY_HEAD_RE.match(line.strip())
        if m:
            return m.group(1), m.group(2).strip()
    return None, None


def judge(stem: Optional[str], sha: Optional[str], rc: Optional[int], out: str,
          ancestor: Optional[bool], target: str = "main") -> list[str]:
    """Every reason the row may not close as MERGED; [] when it may. Pure."""
    if stem is None:
        return ["the state names no handback `briefs/<stem>.handback.md` — verify cannot be run"]
    if sha is None:
        return ["the state names no commit (a backticked SHA after MERGED)"]
    problems = []
    if rc == 2:
        first = next((l for l in out.splitlines() if l.strip()), "no output")
        return ["orchestrator.py verify cannot verify %s (exit 2): %s" % (stem, first.strip()[:200])]
    lines = out.splitlines()
    problems += [l.strip() for l in lines if l.startswith("FORMAT MISS")]
    if any(l.startswith("FINAL STATUS is ") for l in lines):
        problems.append("verify: the route's FINAL STATUS is stopped — its handback says STOP / PARTIAL")
    if any(l.startswith("no FINAL STATUS line") for l in lines):
        problems.append("verify: no FINAL STATUS line in the orch log — the route has not finished, or was killed")
    if rc not in (0, None) and not problems:
        problems.append("orchestrator.py verify exit %s (a handback-scan finding, or the commit / handback not shown) "
                        "— read `orchestrator.py verify %s`" % (rc, stem))
    if ancestor is None:
        problems.append("the repo of %s could not be read from verify's output — ancestry of %s not checked" % (stem, sha))
    elif ancestor is False:
        problems.append("%s is not an ancestor of the merge target %s" % (sha, target))
    return problems


def run_verify(orchestrator: Path, stem: str) -> tuple[int, str]:
    """`python3 orchestrator.py verify <stem>` (no --commit), stdin closed; (exit, stdout + stderr)."""
    try:
        p = subprocess.run([sys.executable, str(orchestrator), "verify", stem], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=VERIFY_TIMEOUT_S, cwd=str(orchestrator.parent))
    except subprocess.TimeoutExpired:
        return 2, "verify timed out after %ss" % VERIFY_TIMEOUT_S
    except OSError as e:
        return 2, "verify could not start: %s" % e
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def is_ancestor(repo_dir: str, sha: str, target: str) -> bool:
    """`git merge-base --is-ancestor <sha> <target>` in repo_dir."""
    p = subprocess.run(["git", "-C", repo_dir, "merge-base", "--is-ancestor", sha, target],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return p.returncode == 0


def merge_target(repo: str, config: Path = REPOS_CONFIG) -> str:
    """The repo's merge_target from config/repos.yaml; 'main' when it cannot be read."""
    try:
        import yaml
        cfg = yaml.safe_load(config.read_text()) or {}
        return ((cfg.get("repos") or {}).get(repo) or {}).get("merge_target") or "main"
    except Exception:
        return "main"


def check_row(row: str, stem: Optional[str], sha: Optional[str], orchestrator: Path,
              verify: Callable = run_verify, ancestor_fn: Callable = is_ancestor,
              target_fn: Callable = merge_target) -> list[str]:
    if stem is None or sha is None:
        return judge(stem, sha, None, "", None)
    rc, out = verify(orchestrator, stem)
    repo, repo_dir = repo_from_verify(out)
    target = target_fn(repo) if repo else "main"
    anc = ancestor_fn(repo_dir, sha, target) if repo_dir else None
    return judge(stem, sha, rc, out, anc, target)


def main(argv: Optional[list[str]] = None, verify: Callable = run_verify, ancestor_fn: Callable = is_ancestor,
         target_fn: Callable = merge_target) -> int:
    ap = argparse.ArgumentParser(prog="close_verify.py", description=__doc__.splitlines()[0])
    ap.add_argument("updates", nargs="*", help="kanban_bump updates JSON file(s)")
    ap.add_argument("--stem", default=None)
    ap.add_argument("--sha", default=None)
    ap.add_argument("--orchestrator", default=str(ORCHESTRATOR))
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    if bool(a.stem) != bool(a.sha) or (a.stem and a.updates) or (not a.stem and not a.updates):
        print("close_verify: give UPDATES.json file(s), or --stem STEM --sha SHA", file=sys.stderr)
        return EXIT_USAGE
    rows: list[tuple[str, Optional[str], Optional[str]]] = []
    if a.stem:
        rows = [("-", a.stem, a.sha)]
    for f in a.updates:
        try:
            upd = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print("close_verify: %s cannot be read: %s" % (f, e), file=sys.stderr)
            return EXIT_USAGE
        rows += merged_rows(upd if isinstance(upd, dict) else {})
    if not rows:
        print("close_verify: no row in %s is marked **MERGED — nothing to verify" % ", ".join(a.updates),
              file=sys.stderr)
        return EXIT_USAGE
    refused = 0
    for row, stem, sha in rows:
        problems = check_row(row, stem, sha, Path(a.orchestrator), verify, ancestor_fn, target_fn)
        if problems:
            refused += 1
            print("❌ row %s %s %s — REFUSED: %s" % (row, stem or "?", sha or "?", " · ".join(problems)))
        else:
            print("✅ row %s %s %s — verify clean, an ancestor of its merge target" % (row, stem, sha))
    print("close_verify: %d MERGED row(s), %d refused" % (len(rows), refused))
    return EXIT_REFUSED if refused else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
