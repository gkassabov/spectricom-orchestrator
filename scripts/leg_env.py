#!/usr/bin/env python3
# filename: scripts/leg_env.py
"""[LEG-ENV-SIGNAL-1] A lane leg that went red under an environment signal runs only the named file once more.

Why (dream DR-2026-12-22-2; George 2026-12-22 09:22 ET "yes", D-S7CORE92-15; Kanban 2247): on 12-21 lanes HB1, PU1, LG1 and
MS1 re-ran whole unchanged trees after a timer error with every test green, a clock step of 0.459 s, and a time-out at load
10.5: about an hour. The gate reads such signals (F-20, state/clock-steps.json); the lanes' legs did not.

legrun.sh calls it around each leg (never around a `red…` leg, which must fail):
  begin   before the run: where this run's part of the log starts
  watch   beside the run: one line a second at most in <out>/<name>.env.jsonl (load average; when each failing file ended)
  judge   after a red run. Exit 10 = run the command in <out>/<name>.rerun.argv once; 1 = the leg stays red
  settle  after that one run. Exit 0 = the leg passes, marked FLAKY; 1 = red, as before

A rerun needs ALL of this; anything else stays the red it was, and the reason is said:
  · a signal for every failing file, one of three: (1) every test passed and only an unhandled error made the run red, and
    vitest names the file it came from; (2) the file ran across a step in state/clock-steps.json (vitest's own time for
    the file; a pytest run does not show it, so (2) never holds there); (3) the load average over the leg was above 8;
  · every failing file is named in the log and there are at most 3; every file asked for ran; the run ended by itself
    (exit 1, no time-out, kill or collection error);
  · no failing file is a safety, privacy or access test, or reads source text (a scan test): a scan does not flake.
Never the live record store or a browser (SIT, Playwright). A file that fails again is red. A pass counts only when it is
written to state/flake-ledger.jsonl and the tree did not change; the line `· leg FLAKY: …` goes to stdout, the log and
summary.txt, and finish_route.py copies it into the brief's DRY RUN block (no switch turns that off). leg_reuse.py has
recorded the red before this runs, so a FLAKY result is never lent to another leg. The route gate is not touched.
LEG_ENV_SIGNAL=off, or any error here: the red stands, as before.
"""
import argparse
import fnmatch
import json
import os
import re
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import leg_reuse  # noqa: E402

VAR = "LEG_ENV_SIGNAL"
FLAKY_SAID = "· leg FLAKY: "
RED_SAID = "· leg red: "
PASS, RED, RERUN = 0, 1, 10
LOAD_ABOVE, MAX_FILES = 8.0, 3
POLL_S, LOAD_EVERY_S, SLACK_S = 1.0, 5.0, 1.5
# == queue_daemon.SAFETY_SCAN_GLOBS (test-asserted) — plus the words below, matched anywhere in the path
SAFETY_GLOBS = ("*safety*", "*crisis*", "src/lib/crisis/**", "*item9*", "*item-9*", "*red-flag*",
                "*critical-result*", "*HardStop*", "src/lib/cds/__tests__/interrupt-floor-guard.test.ts",
                "src/components/encounter/rooming/__tests__/before-this-visit.test.tsx",
                "src/components/encounter/rooming/__tests__/rooming-tied-responses.test.tsx")
GUARD_WORDS = re.compile(r"safety|crisis|privacy|phi(?![a-z])|hipaa|redact|scrub|leak|secret|consent|access|policy|"
                         r"allow-?list|permission|agent-write|guard|(?<![a-z])gate(?![a-z])|isolation|tenant|break-?glass|audit|"
                         r"security|unauth|denied|refus", re.IGNORECASE)
SCAN_READS = ("readFileSync(", "readFile(", "read_text(", "read_bytes(", "readdirSync(", "readdir(", "globSync(",
              "git grep", "'grep'", '"grep"', "import.meta.glob")
_SCAN_HELPER = re.compile(r"^\s*(?:import|from|export)\b[^\n]*(?:scan|walk|source-text|read-source)", re.MULTILINE)
_T = r"[^\s:()\"']+\.(?:test|spec)\.[cm]?[jt]sx?"
_LABEL = r"(?:\|?[\w-]+\|?\s+)?"
_VT_FAIL = re.compile(r"^\s*FAIL\s+%s(%s)(?=\s|$)" % (_LABEL, _T), re.MULTILINE)
_VT_ENDED = re.compile(r"❯\s+%s(%s) \(\d+ tests?[^)]*\b\d+ failed[^)]*\)\s*(\d+)\s*ms" % (_LABEL, _T))
_VT_ORIGIN = re.compile(r"This error originated in \"(%s)\" test file" % _T)
_VT_FILES = re.compile(r"^ *Test Files +(?:(\d+) failed)?.*\((\d+)\) *$", re.MULTILINE)
_VT_TESTS = re.compile(r"^ *Tests +(.*\(\d+\)) *$", re.MULTILINE)
_VT_ERRORS = re.compile(r"^ *Errors +(\d+) errors?\b", re.MULTILINE)
_PY_FAIL = re.compile(r"^FAILED ([^\s:]+\.py)(?=::|\s|$)", re.MULTILINE)
_PY_LAST = re.compile(r"^=*\s*((?:\d+ [a-z]+(?:, )?)+) in [\d.]+s", re.MULTILINE)


def off() -> bool:
    return os.environ.get(VAR, "").strip().lower() == "off"


def failing_files(text: str) -> list:
    """The test files a vitest / pytest log names as failed, once each, in order (the origin of an unhandled error
    included)."""
    text = leg_reuse._ANSI.sub("", text)
    out = []
    for rx in (_VT_FAIL, _VT_ENDED, _PY_FAIL, _VT_ORIGIN):
        for m in rx.finditer(text):
            if m.group(1) not in out:
                out.append(m.group(1))
    return out


def read_run(text: str, node: bool, asked: int) -> dict:
    """What a red log says: {files, unhandled (every test passed, only an unhandled error), why (not judged)}."""
    if node:
        fs, ts = _VT_FILES.findall(text), _VT_TESTS.findall(text)
        if len(fs) != 1 or len(ts) != 1:
            return {"files": failing_files(text), "why": "the run did not finish with one result"}
        failed, total = int(fs[0][0] or 0), int(fs[0][1])
        if total != asked:
            return {"files": failing_files(text), "why": "%d of %d file(s) asked for ran" % (total, asked)}
        origin = sorted(set(_VT_ORIGIN.findall(text)))
        errors = _VT_ERRORS.findall(text)
        named = sorted(set(_VT_FAIL.findall(text)) | {m.group(1) for m in _VT_ENDED.finditer(text)})
        if not failed and "failed" not in ts[0]:
            n = int(errors[0]) if errors else 0
            if not n or text.count("This error originated in ") != n or not origin:
                return {"files": origin, "why": "no test failed and not every unhandled error names its test file"}
            return {"files": origin, "unhandled": True}
        if errors:
            return {"files": sorted(set(named) | set(origin)), "why": "tests failed and unhandled errors came too"}
        if len(named) != failed:
            return {"files": named, "why": "%d file(s) failed and %d are named" % (failed, len(named))}
        return {"files": named}
    last, named = _PY_LAST.findall(text), _PY_FAIL.findall(text)
    files = list(dict.fromkeys(named))
    if not last or "error" in last[-1]:
        return {"files": files, "why": "a collection or fixture error, or no result line"}
    m = re.search(r"(\d+) failed", last[-1])
    if not m or int(m.group(1)) != len(named):
        return {"files": files, "why": "not every failing test is named"}
    return {"files": files}


def excluded(rel: str, tree: Path) -> str:
    """Why `rel` never gets a second run; '' when it may."""
    if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(rel.rsplit("/", 1)[-1], g) for g in SAFETY_GLOBS) \
            or GUARD_WORDS.search(rel):
        return "%s is a safety, privacy or access test" % rel
    try:
        text = (tree / rel).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "%s cannot be read" % rel
    hit = next((s for s in SCAN_READS if s in text), "")
    if not hit and _SCAN_HELPER.search(text):
        hit = "through a helper"
    return "%s reads source text (%s), a scan test" % (rel, hit.rstrip("(")) if hit else ""


def _epoch(iso) -> float:
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def clock_step_in(since: float, until: float, orch: Path) -> str:
    """The first recorded step between two times, in words; ''."""
    try:
        steps = json.loads((orch / "state" / "clock-steps.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    for s in steps if isinstance(steps, list) else []:
        if isinstance(s, dict) and since <= _epoch(s.get("at")) <= until:
            return "a clock step of %s s at %s" % (s.get("back_s"), str(s["at"])[11:19])
    return ""


def events(out: Path, name: str) -> list:
    got = []
    try:
        lines = (out / (name + ".env.jsonl")).read_text(encoding="utf-8").splitlines()
    except OSError:
        return got
    for l in lines:
        try:
            r = json.loads(l)
            if isinstance(r, dict):
                got.append(r)
        except ValueError:
            continue
    return got


def signals(files: list, unhandled: bool, ev: list, orch: Path) -> dict:
    """{file: the signal in words} for the files that have one."""
    loads = [float(e["load"]) for e in ev if isinstance(e.get("load"), (int, float))]
    mean = sum(loads) / len(loads) if loads else 0.0
    got = {}
    for f in files:
        if unhandled:
            got[f] = "every test passed, one unhandled error"
            continue
        ended = [e for e in ev if e.get("file") == f]
        if ended:
            e = ended[-1]
            step = clock_step_in(e["t"] - e["ms"] / 1000.0 - SLACK_S, e["t"] + SLACK_S, orch)
            if step:
                got[f] = step
                continue
        if mean > LOAD_ABOVE:
            got[f] = "load average %.1f over the leg" % mean
    return got


def begin(out: Path, name: str) -> int:
    for ext in (".env.jsonl", ".env.json", ".rerun.argv", ".rerun.log"):
        p = out / (name + ext)
        if p.exists():
            p.unlink()
    log = out / (name + ".log")
    (out / (name + ".env.json")).write_text(json.dumps(
        {"log_from": log.stat().st_size if log.is_file() else 0}) + "\n", encoding="utf-8")
    return 0


def _state(out: Path, name: str) -> dict:
    return json.loads((out / (name + ".env.json")).read_text(encoding="utf-8"))


def watch(out: Path, name: str, sleep=time.sleep, now=time.time, load=lambda: os.getloadavg()[0], turns=None) -> int:
    """Until killed: nothing before the leg writes its first byte (it may wait for the lock), then load and file ends."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    start, log = _state(out, name)["log_from"], out / (name + ".log")
    seen, last, parent = set(), 0.0, os.getppid()
    while turns is None or turns > 0:
        turns = None if turns is None else turns - 1
        if os.getppid() != parent:                                          # legrun.sh is gone
            return 0
        text = leg_reuse.log_since(log, start)
        if text:
            t, rows = now(), []
            if t - last >= LOAD_EVERY_S or t < last:
                rows.append({"t": t, "load": load()})
                last = t
            for f, ms in _VT_ENDED.findall(text):
                if f not in seen:
                    seen.add(f)
                    rows.append({"t": t, "file": f, "ms": int(ms)})
            for r in rows:
                leg_reuse.append(out / (name + ".env.jsonl"), json.dumps(r))
        sleep(POLL_S)
    return 0


def judge(out: Path, name: str, tree: Path, rc: int, argv: list, orch: Path = ROOT, say=print) -> int:
    log = out / (name + ".log")
    st = _state(out, name)
    text = leg_reuse.log_since(log, st["log_from"])
    names = failing_files(text)

    def red(why: str) -> int:
        line = "%s`%s` — %s; not run again: %s" % (RED_SAID, name, "failing file(s): " + ", ".join(names[:12])
                                                   if names else "no failing test file named", why)
        say(line)
        leg_reuse.append(out / "summary.txt", "   " + line)
        return RED
    if off():
        return red("%s=off" % VAR)
    if name.startswith("red"):
        return RED                                                          # it must fail; nothing to say
    if leg_reuse.live_store(argv):
        return red("a leg on the live record store or a browser")
    cmd, files = leg_reuse.split_files(argv, tree)
    if not files:
        return red("not a leg on named test files")
    if rc != 1:
        return red("exit %d is not a test result" % rc)
    run = read_run(text, leg_reuse.is_node(cmd), len(files))
    if run.get("why"):
        return red(run["why"])
    bad = run["files"]
    stray = [f for f in bad if f not in files]
    if stray:
        return red("%s is not a file this leg asked for" % stray[0])
    if len(bad) > MAX_FILES:
        return red("%d files failed (at most %d)" % (len(bad), MAX_FILES))
    kept = next((w for w in (excluded(f, tree) for f in bad) if w), "")
    if kept:
        return red(kept + ", never run again")
    sig = signals(bad, bool(run.get("unhandled")), events(out, name), orch)
    if len(sig) != len(bad):
        return red("no environment signal for %s" % ", ".join(f for f in bad if f not in sig))
    st.update(files=bad, signals=sig, asked=len(files), node=leg_reuse.is_node(cmd), key=leg_reuse.tree_state(tree)["key"],
              first=next((l.strip()[:200] for l in text.splitlines()
                          if re.search(r"Error: |^E  ", l)), "")[:200])
    (out / (name + ".env.json")).write_text(json.dumps(st) + "\n", encoding="utf-8")
    (out / (name + ".rerun.argv")).write_bytes(b"\0".join(a.encode("utf-8", "surrogateescape") for a in cmd + bad) + b"\0")
    say("· leg env: `%s` — %s: run once more, alone (%s)" % (name, ", ".join(bad), "; ".join(sorted(set(sig.values())))))
    return RERUN


def passed_alone(text: str, node: bool, n: int) -> bool:
    """The rerun's own words: every file ran, none failed, no unhandled error."""
    if node:
        fs, ts = _VT_FILES.findall(text), _VT_TESTS.findall(text)
        return len(fs) == 1 and len(ts) == 1 and not fs[0][0] and int(fs[0][1]) == n and "failed" not in ts[0] \
            and re.search(r"\d+ passed", ts[0]) is not None and not _VT_ERRORS.search(text) and "Unhandled" not in text
    last = _PY_LAST.findall(text)
    return len(last) == 1 and "passed" in last[0] and "failed" not in last[0] and "error" not in last[0]


def settle(out: Path, name: str, tree: Path, rc: int, orch: Path = ROOT, say=print) -> int:
    st = _state(out, name)
    bad, sig = st["files"], st["signals"]
    text = leg_reuse.log_since(out / (name + ".rerun.log"), 0)
    now = leg_reuse.tree_state(tree)
    why = ""
    if rc != 0 or not passed_alone(text, st["node"], len(bad)):
        why = "failed again, run alone (exit %d)" % rc
    elif now["key"] != st["key"]:
        why = "the tree changed under the second run"
    if why:
        line = "%s`%s` — failing file(s): %s; %s" % (RED_SAID, name, ", ".join(bad), why)
        say(line)
        leg_reuse.append(out / "summary.txt", "   " + line)
        return RED
    at = datetime.now().isoformat(timespec="seconds")
    ledger = orch / "state" / "flake-ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    for f in bad:                                                           # not written ⇒ OSError ⇒ the red stands
        leg_reuse.append(ledger, json.dumps({"at": at, "lane": out.resolve().parent.name, "leg": name, "file": f,
                                             "signal": sig[f], "main": now["main"], "patch": now["patch"],
                                             "error": st.get("first", ""), "log": str(out / (name + ".log")),
                                             "rerun_log": str(out / (name + ".rerun.log"))}))
    line = "%s`%s` %s failed once and passed when run once more alone — %s; main %s, patch %s; state/%s" % (
        FLAKY_SAID, name, ", ".join(bad), "; ".join("%s" % s for s in sorted(set(sig.values()))), now["main"][:8],
        now["patch"][:8], ledger.name)
    say(line)
    n = st["asked"] - len(bad)
    result = " Test Files  %d passed, %d FLAKY (%d)" % (n, len(bad), st["asked"]) if st["node"] else \
        "FLAKY: %d file(s) failed once then passed alone; the leg's other files passed" % len(bad)
    leg_reuse.append(out / (name + ".log"), "%s\n%s" % (line, result))
    leg_reuse.append(out / "summary.txt", "   " + line)
    return PASS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=("begin", "watch", "judge", "settle"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--dir", default=".")
    ap.add_argument("--rc", type=int, default=1)
    argv, cmd = list(sys.argv[1:] if argv is None else argv), []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    out, tree = Path(a.out), Path(a.dir)
    try:
        if a.action == "begin":
            return begin(out, a.name)
        if a.action == "watch":
            return watch(out, a.name)
        if a.action == "judge":
            return judge(out, a.name, tree, a.rc, cmd)
        return settle(out, a.name, tree, a.rc)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("· leg env: `%s` %s not done (%s: %s) — the result stands as it was" % (a.name, a.action, type(e).__name__, e))
        return RED


if __name__ == "__main__":
    sys.exit(main())
