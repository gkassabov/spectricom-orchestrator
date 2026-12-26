#!/usr/bin/env python3
# filename: scripts/pre_queue.py
"""[FINISH-SHORT-PATH-1] How much of a route is run before it is queued: the short path, or the full set.

Why (George 2026-12-22 18:09 ET "all recs", D-S7CORE93-02): on 2026-12-22 the lanes spent 1,400 minutes on tests that the
route gate ran again in 214. [NO-OLD-TEST-BEFORE-QUEUE-1] George 2026-12-25 09:57 ET, "q98-15 yes. Make sure u don't do full
regression tests either, right?" (D-S7CORE98-09): no older test runs before the queue, on ANY route; that replaces "a safety
or privacy route keeps the full set". Before the queue: the type check, the route's own new tests (red on main, green with
the patch) and prefire's scan, which names each older test for the route gate. One thing stays as it was: an older run prefire itself
demands of a patch (DRYWHEN: agent-write-gate-1 for src/lib, src/daemon, server) runs before the queue, and the brief says so.

  verdict(repo, patches, texts, forced=None) -> (short, why)
  goes_first(repo, patches, texts, forced=None) -> bool     a safety, privacy, access or agent route, or one not judged:
                                                            it does not wait for another lane (patch_overlap.py)

The route's own spec asks for the short path (`"pre_queue": "short"`, written by lane_bootstrap.py). This file reads the patch
and says full only when the repo is not in REPOS, a patch cannot be read or names no file, the spec says why it wants the full
set (`"full_set": "<why>"`), the switch is off, or it fails itself. What makes a route a safety, privacy, access or agent route
is said in the answer and stands in its brief:
  · a changed path is in FULL_PATHS (for the orchestrator also prefire's protected list) or on prefire's prescribing list
    (prefire_med_dosage_paths.json), is a secret or deploy file, is a
    safety test (leg_env.SAFETY_GLOBS), or its name holds one of PATH_WORDS
  · clinical-mp: a line the patch adds or removes in a file that is not a test holds one of LINE_WORDS (comments too)
  · the brief's own header lines (title, first comment, Kanban, Bug rows, Briefs) or a row file say safety, privacy, P0, P1
The route gate runs every test named for it before the merge, as before.
"""
import fnmatch
import os
import re
import sys
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import leg_env  # noqa: E402
import prefire  # noqa: E402

VAR = "FINISH_SHORT_PATH"                    # =off: every route runs the full set, said
RULING = "D-S7CORE98-09"
REPOS = ("clinical-mp", "orchestrator")
# What makes a route a safety, privacy, access or agent route (goes_first, and said in the answer).
# clinical-mp: what decides care (rules, screeners, clinical logic, what the AI writes), and what decides who may see or
# write a record (sign-in, policies, the member back end's own gate, release, consent, practices). The orchestrator: its
# protected list (the gate, the guards, the fire), and what runs or judges a lane's legs.
FULL_PATHS = {"clinical-mp": ("src/lib/cds/**", "src/lib/clinical/**", "src/lib/pros/**", "src/lib/crisis/**",
                              "src/lib/llm/**", "src/lib/agentic-*/**", "src/daemon/**",
                              "src/lib/auth/**", "src/components/auth/**", "server/auth.ts", "server/session*",
                              "server/fhir-proxy.ts", "server/allowlist*", "server/member-*guard*", "server/service-client.ts",
                              "server/assistant*", "server/tenancy/**", "src/lib/tenancy/**", "src/lib/release/**",
                              "src/lib/member-session/**", "src/lib/audit/**", "*access-policy*", "*accesspolicy*",
                              "*client-application*", "*clientapplication*", "scripts/migrat*", "docs/member-bff.md",
                              "docs/portal-read-map.md", "docs/release-result-writers.md"),
              "orchestrator": ("scripts/finish_route.py", "scripts/pre_queue.py", "scripts/leg_env.py",
                               "scripts/leg_reuse.py", "scripts/heavy_*.py", "scripts/live_git_guard.py",
                               "scripts/real_clinician_guard.py")}
OPEX_REPOS = ("orchestrator",)               # prefire's protected list counts here too; for clinical-mp it also
#                                              holds paths that decide neither care nor access (observability, the registry)
SECRETS = ("*.env*", "deploy/**", "infra/**", ".github/workflows/**")
PATH_WORDS = re.compile(r"safety|crisis|privacy|(?<![a-z])phi(?![a-z])|hipaa|redact|consent|access-?policy|allow-?list|"
                        r"read-?map|tenant|break-?glass|unauth|allerg|contraindic|interaction|overdos|hard-?stop|red-?flag|"
                        r"critical|suicid|c-?ssrs|phq|item-?9|withhold|release|(?<![a-z])hold(?![a-z])|"
                        r"member-(?:read|write|session|policy)", re.IGNORECASE)
LINE_WORDS = {"clinical-mp": re.compile(
    r"crisis|suicid|self-?harm|\b988\b|allerg|contraindic|drug interaction|hard.?stop|red.?flag|overdos|withhold|"
    r"access.?policy|released?ToPatient|withdrawFromPatient|clinicianHold|consent|redact|\bPHI\b|break.?glass|privacy|"
    r"patient safety", re.IGNORECASE)}
TEXT_WORDS = re.compile(r"\bsafety\b|\bprivacy\b|\bP[01]\b", re.IGNORECASE)
_HEADER = re.compile(r"^(?:# .*|<!--.*|##[ \t]*(?:Kanban|Bug rows|Briefs)\b.*)$", re.MULTILINE)
_DIFF = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_TEST = re.compile(r"(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(?:test|spec)\.[cm]?[jt]sx?)$")


def off() -> bool:
    return os.environ.get(VAR, "").strip().lower() == "off"


def read_patch(text: str) -> tuple:
    """(paths on either side, [(path, changed line)] outside test files) of a git patch."""
    paths, lines, here, hunk = [], [], "", False
    for raw in text.splitlines():
        m = _DIFF.match(raw)
        if m:
            paths += [p for p in m.groups() if p not in paths]
            here, hunk = m.group(2), False
        elif raw.startswith("@@"):
            hunk = True
        elif hunk and raw[:1] in "+-" and raw[1:].strip() and not _TEST.search(here):
            lines.append((here, raw[1:].strip()))
    return paths, lines


def path_reason(repo: str, path: str) -> str:
    """Why this path makes a safety, privacy, access or agent route; '' when it does not."""
    opex = prefire.opex_paths("protected", repo) if repo in OPEX_REPOS else []
    dose = [g for g in prefire._med_config()["prescribing"].get(repo) or [] if isinstance(g, str)]
    listed = prefire._named([path], opex + list(FULL_PATHS.get(repo, ())) + dose + list(SECRETS))
    if listed:
        return listed[0]
    if any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(path.rsplit("/", 1)[-1], g) for g in leg_env.SAFETY_GLOBS):
        return "%s (a safety test)" % path
    m = PATH_WORDS.search(path)
    return "%s (its name holds '%s')" % (path, m.group(0)) if m else ""


def _read(patches: list) -> tuple:
    """(paths, changed lines) of all patches; raises ValueError when one names no file or there is none."""
    paths, lines = [], []
    for p in patches:
        got = read_patch(Path(os.path.expanduser(str(p))).read_text(encoding="utf-8", errors="replace"))
        if not got[0]:
            raise ValueError("patch %s names no changed file" % p)
        paths += got[0]
        lines += got[1]
    if not paths:
        raise ValueError("no patch")
    return paths, lines


def _guarded(repo: str, paths: list, lines: list, texts: list) -> list:
    """The reasons, once each, why this is a safety, privacy, access or agent route."""
    words = LINE_WORDS.get(repo)
    why = [w for w in (path_reason(repo, p) for p in dict.fromkeys(paths)) if w]
    for path, line in lines:
        m = words.search(line) if words else None
        if m:
            why.append("%s changes a line with '%s'" % (path, m.group(0)))
    for t in texts:
        for head in _HEADER.findall(t) if "\n#" in "\n" + t else [t]:
            m = TEXT_WORDS.search(head)
            if m:
                why.append("the brief or a row says '%s'" % m.group(0))
    return list(dict.fromkeys(why))


def goes_first(repo: Optional[str], patches: list, texts: list, forced: Optional[str] = None) -> bool:
    """A safety, privacy, access or agent route, or one that is not judged. Never raises."""
    try:
        return bool(off() or forced or repo not in REPOS or _guarded(repo, *_read(patches), texts))
    except Exception:                                        # noqa: BLE001 — not judged goes first
        return True


def verdict(repo: Optional[str], patches: list, texts: list, forced: Optional[str] = None) -> tuple:
    """(True, what was read) for the short path, else (False, why the full set). Never raises."""
    try:
        if off():
            return False, "%s=off" % VAR
        if forced:
            return False, "the spec asks for the full set: %s" % str(forced)[:160]
        if repo not in REPOS:
            return False, "repo %s is not one the short path covers" % (repo or "(none)")
        paths, lines = _read(patches)
        why = _guarded(repo, paths, lines, texts)
        if why:
            return True, "%d changed file(s); a safety, privacy, access or agent route: %s" % (
                len(set(paths)), "; ".join(why[:3]) + (" (+%d more)" % (len(why) - 3) if len(why) > 3 else ""))
        return True, "%d changed file(s), none on a safety, privacy, access or agent list" % len(set(paths))
    except Exception as e:                                   # noqa: BLE001 — not judged is the full set
        return False, "not judged (%s: %s)" % (type(e).__name__, str(e)[:120])


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="which pre-queue path a patch may take (read-only)")
    ap.add_argument("repo")
    ap.add_argument("patch", nargs="+")
    a = ap.parse_args(argv)
    short, why = verdict(a.repo, a.patch, [])
    print("%s — %s" % ("SHORT" if short else "FULL", why))
    return 0


if __name__ == "__main__":
    sys.exit(main())
