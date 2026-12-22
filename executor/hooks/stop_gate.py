#!/usr/bin/env python3
# filename: executor/hooks/stop_gate.py
"""[TONI-STOP-GATE-1] The executor may not end its turn before its work is finished: a Stop hook in every
executor/settings/<repo>.json, after the denial logger.

Why (Anthropic guides review U-2; George 2026-12-22 08:53 ET "agree with all 8", D-S7CORE92-13; Kanban 2244): "write the
handback" and "run the type check after your last change" are sentences in the prompt; a route that ends without them
costs a gate run and a re-fire. The CLI asks this hook each time the executor wants to end its turn.

fire_toni sets TONI_STOP_GATE (JSON) for a fire: {"handback": [paths], "since": epoch, "project": dir, "base": sha,
"typecheck": bool, "preflight": path or null}. The turn may end when
  · one of the handback paths exists, was written in this fire and has a status line in its first 40 lines;
  · a STOP or PARTIAL handback: nothing more is asked (a route that stops is allowed to stop);
  · typecheck true and a TypeScript file differs from the base: the transcript shows a `tsc --noEmit` run after the last
    change to such a file, and its output holds no `error TS`;
  · preflight set (only while ORCH_EXEC_PREFLIGHT=on asks for one): that record is newer than the fire and says PASS.
Otherwise exit 2 with what is missing on stderr; the CLI gives it to the executor, which goes on.

Loop guard: after MAX_BLOCKS refusals in one session the turn may end, said in the log (the CLI itself overrides a Stop
hook after 8 in a row); the route's own handback guard and gate then judge the work, as before. Never refuses while
KILL exists (the kill switch has told the executor to end its turn), with no TONI_STOP_GATE (a session no fire started,
or TONI_STOP_HOOK=off at the daemon), or when anything here fails: a broken hook must not strand a route.
Each decision is one line in <state dir>/logs/opx/stop-gate.ndjson. State dir: as the kill hook's.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VAR = "TONI_STOP_GATE"
MAX_BLOCKS = 3
LOG_REL = Path("logs") / "opx" / "stop-gate.ndjson"
STATUS_LINES = 40                                    # == orchestrator.HANDBACK_STATUS_LINES (test-asserted)
_STATUS = re.compile(r"^(?:route )?status\s*:\s*(.*)$", re.IGNORECASE)
_TS = re.compile(r"\.[cm]?tsx?$")
_TSC = re.compile(r"(?:^|[\s;&|(])tsc\s[^;&|\n]*--noEmit")
_HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n.*?^\s*\1\s*$", re.DOTALL | re.MULTILINE)


def state_dir() -> Path:
    if os.environ.get("TONI_GUARDS_HOME"):
        return Path(os.environ["TONI_GUARDS_HOME"])
    return Path(os.environ["HOME"]) / "spectricom-orchestrator"


def handback_status(paths: list, since: float) -> tuple:
    """(the status text or None, why none) of the first handback written in this fire."""
    for p in map(Path, paths):
        try:
            if p.stat().st_mtime < since:
                continue
            lines = p.read_text(encoding="utf-8").splitlines()[:STATUS_LINES]
        except (OSError, UnicodeDecodeError):
            continue
        for raw in lines:
            m = _STATUS.match(re.sub(r"[*`]+", "", raw).strip().strip("#_ \t"))
            if m:
                return m.group(1).strip(), ""
        return None, "%s has no `## STATUS:` line in its first %d lines" % (p, STATUS_LINES)
    return None, "the handback %s is not written" % paths[0]


def last_ts_change(project: Path, base: str) -> float:
    """The newest change time of a TypeScript file that differs from the base (0 when none does)."""
    names = set()
    for args in (["diff", "--name-only", base], ["ls-files", "--others", "--exclude-standard"]):
        r = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise OSError("git %s exit %d" % (args[0], r.returncode))
        names |= {n for n in r.stdout.splitlines() if _TS.search(n)}
    times = [(project / n).stat().st_mtime for n in names if (project / n).is_file()]
    return max(times) if times else (1.0 if names else 0.0)          # only deletions: any run counts


def _epoch(iso) -> float:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def typecheck(transcript: Path, after: float) -> str:
    """'' when a tsc run after `after` shows no error; else what is missing."""
    asked, last = {}, None
    for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        content = ((e.get("message") or {}).get("content")) if isinstance(e, dict) and isinstance(e.get("message"), dict) \
            else None
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("name") == "Bash":
                asked[b.get("id")] = _HEREDOC.sub("", str((b.get("input") or {}).get("command") or ""))
            elif b.get("type") == "tool_result" and _TSC.search(asked.get(b.get("tool_use_id"), "")):
                c = b.get("content")
                text = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                at = _epoch(e.get("timestamp"))
                if at:
                    last = (at, bool(b.get("is_error")), "error TS" in text)
    if last is None:
        return "no type check ran in this session: run `npx tsc --noEmit` (plus `-p server` where the repo has one)"
    if last[0] < after:
        return "a TypeScript file changed after the last type check: run it once more"
    if last[1] or last[2]:
        return "the last type check was not clean: fix it, or write a STOP handback"
    return ""


def missing(gate: dict, payload: dict) -> list:
    since = float(gate["since"])
    status, why = handback_status(gate["handback"], since)
    out = [why] if status is None else []
    if status is not None and re.match(r"STOP|HELD|PARTIAL", status, re.IGNORECASE):
        return []
    if gate.get("typecheck"):
        changed = last_ts_change(Path(gate["project"]), gate["base"])
        if changed:
            said = typecheck(Path(payload["transcript_path"]), changed)
            out += [said] if said else []
    if gate.get("preflight"):
        try:
            p = Path(gate["preflight"])
            ok = p.stat().st_mtime >= since and json.loads(p.read_text(encoding="utf-8")).get("exit") == 0
        except (OSError, ValueError, AttributeError):
            ok = False
        out += [] if ok else ["the preflight has not passed in this fire: run it as the prompt says"]
    return out


def read_log(log: Path) -> list:
    out = []
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for l in lines:
        try:
            r = json.loads(l)
        except ValueError:
            continue
        out += [r] if isinstance(r, dict) else []
    return out


def main(stdin: str) -> int:
    raw = os.environ.get(VAR, "").strip()
    sdir = state_dir()
    if not raw or (sdir / "KILL").exists() or (sdir / "KILL").is_symlink():
        return 0
    payload = json.loads(stdin)
    owed = missing(json.loads(raw), payload)
    log, session = sdir / LOG_REL, str(payload.get("session_id") or "")
    blocks = sum(1 for r in read_log(log) if r.get("session_id") == session and r.get("decision") == "refused")
    decision = "ended" if not owed else "refused" if blocks < MAX_BLOCKS else "ended by the loop guard"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:                         # not written ⇒ no refusal: the guard needs it
        f.write(json.dumps({"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "session_id": session,
                            "decision": decision, "missing": owed}, ensure_ascii=False) + "\n")
    if decision != "refused":
        return 0
    print("🛡 Your turn cannot end yet (%d of %d, TONI-STOP-GATE-1): %s. If the work cannot be finished, write the handback "
          "with `## STATUS: STOP (<reason>)` and end." % (blocks + 1, MAX_BLOCKS, "; ".join(owed)), file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        rc = main(sys.stdin.read())
    except Exception as e:                                             # a broken hook never strands a route
        print("🛡 stop gate: not judged (%s: %s)" % (type(e).__name__, e), file=sys.stderr)
        rc = 0
    sys.exit(rc)
