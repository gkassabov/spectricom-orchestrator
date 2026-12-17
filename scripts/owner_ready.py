#!/usr/bin/env python3
# filename: scripts/owner_ready.py
"""[OWNER-STEP-DRY-FRESH-1] An owner step goes to George only with a dry run of THAT script at THIS sha.

Why (dream DR-2026-12-17-3; LESSONS L-842 "an owner command is run before it is handed over", broken again 12-16;
RA-3: only adds a check): the NV1 owner-apply script's guard named a constant that had moved
(`scripts/ensure-member-access-policy.ts:132`) — found by hand minutes before George's apply; the T-1 owner script was
handed over the same afternoon with no dry run newer than its last edit. prefire's SMOKE (PREFIRE-SCRIPT-SMOKE-1) judges
only `scripts/` inside a repo, so a session's own `~/_eos/<session>/…/owner-apply*.sh` was never checked.

  python3 scripts/owner_ready.py run    <script> --repo <dir> [--ref main] [--out F] -- <dry-run command…>
  python3 scripts/owner_ready.py check  <script> --repo <dir> [--ref main] [--out F]
  python3 scripts/owner_ready.py census <dir>

run     [OWNER-DRY-STAMP-1] runs the dry-run command (cwd = the script's folder) and writes the stamped record F
        (default `<script>.dry.out`): one header line `# owner_ready script=<path> script_sha256=<h> repo=<dir>
        ref=<ref> head=<sha> at=<ISO>`, the command and its output, one footer line `# owner_ready rc=<n>`. A command
        naming a real clinician id is refused before it runs (scripts/real_clinician_guard.py, rule #22). Exit: the
        command's own code; 2 usage / unreadable; 5 refused.
check   [OWNER-READY-CHECK-1] prints `READY owner step <name> — dry run <at> at <head8>, rc 0 (<F>)` and exits 0 only
        when F exists, its script_sha256 is the script's sha256 now, its head is `<ref>` of the repo now and its footer
        says rc=0; else `NOT READY owner step <name> — <every reason>` and exit 1. The READY line is the one an ask
        to George quotes. OWNER_READY=off: `owner_ready: OWNER_READY=off — not judged, said` and exit 0.
census  [OWNER-READY-CENSUS-1] every `*.dry.out` record under <dir> (depth ≤ 4), judged as `check` judges it from the
        script, repo and ref its header names: one READY / NOT READY / UNREADABLE line each, then a count line. Exit 0
        when every record is READY (or there is none), else 1.
Writes only the record file. Reads the script, the record and `git -C <repo> rev-parse <ref>`; calls no server.
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
OFF_ENV = "OWNER_READY"
HEAD = re.compile(r"^# owner_ready (script=.*)$", re.M)
FOOT = re.compile(r"^# owner_ready rc=(-?\d+)\s*$", re.M)
FIELD = re.compile(r"(\w+)=(\S+)")
CENSUS_DEPTH = 4
GIT_TIMEOUT_S = 30


def sha256_of(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def repo_head(repo: str, ref: str) -> Optional[str]:
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", ref], capture_output=True, text=True,
                           timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip()
    return out if r.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", out) else None


def default_out(script: Path) -> Path:
    return script.with_name(script.name + ".dry.out")


def read_record(out: Path) -> Optional[dict]:
    """{script, script_sha256, repo, ref, head, at, rc (int or None)} of a record, None when unreadable / no header."""
    try:
        text = out.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = HEAD.search(text)
    if not m:
        return None
    rec = dict(FIELD.findall(m.group(1)))
    feet = FOOT.findall(text)
    rec["rc"] = int(feet[-1]) if feet else None
    return rec


def real_clinician_refusal(argv: list) -> Optional[str]:
    """[REAL-CLINICIAN-GUARD-1] the guard's refusal for a command line, or None."""
    sys.path.insert(0, str(HERE))
    import real_clinician_guard as rcg  # noqa: E402 — the one id list (rule #22)
    hits = [i for i in rcg.REAL_CLINICIAN_IDS if any(i in a for a in argv)]
    return ("the dry-run command names real clinician id %s (%s, %s)" % (", ".join(hits), rcg.RULE, rcg.RULING)
            if hits else None)


def judge(script: Path, repo: str, ref: str, out: Path) -> tuple:
    """(ready, words): READY words, or every reason it is not."""
    rec = read_record(out)
    if rec is None:
        return False, "no dry-run record %s (run: owner_ready.py run %s --repo %s -- <dry-run command>)" % (
            out, script, repo)
    why = []
    now_sha = sha256_of(script)
    if now_sha is None:
        why.append("the script %s is unreadable" % script)
    elif rec.get("script_sha256") != now_sha:
        why.append("the script changed after its dry run (sha256 %s at the run, %s now)"
                   % ((rec.get("script_sha256") or "?")[:8], now_sha[:8]))
    head = repo_head(repo, ref)
    if head is None:
        why.append("cannot read %s of %s" % (ref, repo))
    elif rec.get("head") != head:
        why.append("the dry run ran at %s, %s is %s now" % ((rec.get("head") or "?")[:8], ref, head[:8]))
    if rec.get("rc") is None:
        why.append("the record has no rc footer (the run did not finish)")
    elif rec["rc"] != 0:
        why.append("the dry run ended rc=%d" % rec["rc"])
    if why:
        return False, "; ".join(why)
    return True, "dry run %s at %s, rc 0 (%s)" % (rec.get("at", "?"), head[:8], out)


def cmd_run(a, rest: list) -> int:
    script = Path(a.script).expanduser().resolve()
    if not rest:
        print("owner_ready run: no dry-run command after --")
        return 2
    if not script.is_file():
        print("owner_ready run: %s is not a file" % script)
        return 2
    refused = real_clinician_refusal(rest)
    if refused:
        print("owner_ready run: REFUSED — %s; nothing ran" % refused)
        return 5
    head = repo_head(a.repo, a.ref)
    if head is None:
        print("owner_ready run: cannot read %s of %s" % (a.ref, a.repo))
        return 2
    out = Path(a.out).expanduser() if a.out else default_out(script)
    at = datetime.now().astimezone().replace(microsecond=0).isoformat()
    try:
        p = subprocess.run(rest, cwd=str(script.parent), capture_output=True, text=True)
        rc, body = p.returncode, (p.stdout or "") + (p.stderr or "")
    except OSError as e:
        rc, body = 127, "cannot run: %s\n" % e
    try:
        out.write_text("# owner_ready script=%s script_sha256=%s repo=%s ref=%s head=%s at=%s\n$ %s\n%s%s"
                       "# owner_ready rc=%d\n" % (script, sha256_of(script), a.repo, a.ref, head, at,
                                                  " ".join(rest), body, "" if body.endswith("\n") or not body else "\n",
                                                  rc), encoding="utf-8")
    except OSError as e:
        print("owner_ready run: cannot write %s (%s)" % (out, e))
        return 2
    print("owner_ready run: %s rc=%d at %s — record %s" % (script.name, rc, head[:8], out))
    return rc


def cmd_check(a) -> int:
    if os.environ.get(OFF_ENV, "").strip().lower() == "off":
        print("owner_ready: %s=off — not judged, said" % OFF_ENV)
        return 0
    script = Path(a.script).expanduser().resolve()
    out = Path(a.out).expanduser() if a.out else default_out(script)
    ok, words = judge(script, a.repo, a.ref, out)
    print("%s owner step %s — %s" % ("READY" if ok else "NOT READY", script.name, words))
    return 0 if ok else 1


def records(root: Path) -> list:
    out = []
    base = len(root.resolve().parts)
    for dirpath, dirs, files in os.walk(root):
        if len(Path(dirpath).resolve().parts) - base >= CENSUS_DEPTH:
            dirs[:] = []
        out += [Path(dirpath) / f for f in files if f.endswith(".dry.out")]
    return sorted(out)


def cmd_census(a) -> int:
    root = Path(a.dir).expanduser()
    if not root.is_dir():
        print("owner_ready census: %s is not a folder" % root)
        return 2
    ready = bad = 0
    for out in records(root):
        rec = read_record(out)
        if rec is None or not rec.get("script") or not rec.get("repo"):
            print("UNREADABLE %s — no owner_ready header" % out)
            bad += 1
            continue
        ok, words = judge(Path(rec["script"]), rec["repo"], rec.get("ref") or "main", out)
        print("%s owner step %s — %s" % ("READY" if ok else "NOT READY", Path(rec["script"]).name, words))
        ready, bad = ready + ok, bad + (not ok)
    print("owner_ready census %s: %d READY, %d not" % (root, ready, bad))
    return 0 if not bad else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    rest = []
    if "--" in argv:
        i = argv.index("--")
        argv, rest = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="owner_ready.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")
    for name in ("run", "check"):
        p = sub.add_parser(name)
        p.add_argument("script")
        p.add_argument("--repo", required=True)
        p.add_argument("--ref", default="main")
        p.add_argument("--out")
    c = sub.add_parser("census")
    c.add_argument("dir")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    if a.cmd == "run":
        return cmd_run(a, rest)
    if a.cmd == "check":
        return cmd_check(a)
    if a.cmd == "census":
        return cmd_census(a)
    ap.print_usage()
    return 2


if __name__ == "__main__":
    sys.exit(main())
