#!/usr/bin/env python3
# filename: scripts/pre_queue.py
"""[FINISH-SHORT-PATH-1] How much of a route is run before it is queued: the short path, or the full set.

Why (George 2026-12-22 18:09 ET "all recs", D-S7CORE93-02): on 2026-12-22 the lanes spent 1,400 minutes on tests that the
route gate ran again in 214. On synthetic data a normal route now runs the type check and the source check before the
queue, and its brief names the other tests for the gate. A safety or privacy route keeps the full set.

  verdict(repo, patches, texts, forced=None) -> (short, why)

The route's own spec asks for the short path (`"pre_queue": "short"`, written by lane_bootstrap.py). It cannot grant it:
this file reads the patch and says full when any of these holds. There is no switch that forces short.
  · the repo is not in REPOS
  · a patch cannot be read, or names no file
  · a changed path is in FULL_PATHS (for the orchestrator also prefire's protected list) or on prefire's prescribing list
    (prefire_med_dosage_paths.json), is a secret or deploy file, is a
    safety test (leg_env.SAFETY_GLOBS), or its name holds one of PATH_WORDS
  · clinical-mp: a line the patch adds or removes in a file that is not a test holds one of LINE_WORDS (comments too)
  · the brief's own header lines (title, first comment, Kanban, Bug rows, Briefs) or a row file say safety, privacy, P0, P1
  · the spec says why it wants the full set (`"full_set": "<why>"`)
Any error here is the full set. A wrong "full" costs minutes; a wrong "short" moves a test from before the queue to the
route gate, which still runs before the merge.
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
RULING = "D-S7CORE93-02"
REPOS = ("clinical-mp", "orchestrator")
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
OPEX_REPOS = ("orchestrator",)               # prefire's protected list is a full-set list here; for clinical-mp it also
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
    """Why this path keeps the full set; '' when it does not."""
    opex = prefire.opex_paths("protected", repo) if repo in OPEX_REPOS else []
    dose = [g for g in prefire._med_config()["prescribing"].get(repo) or [] if isinstance(g, str)]
    listed = prefire._named([path], opex + list(FULL_PATHS.get(repo, ())) + dose + list(SECRETS))
    if listed:
        return listed[0]
    if any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(path.rsplit("/", 1)[-1], g) for g in leg_env.SAFETY_GLOBS):
        return "%s (a safety test)" % path
    m = PATH_WORDS.search(path)
    return "%s (its name holds '%s')" % (path, m.group(0)) if m else ""


def verdict(repo: Optional[str], patches: list, texts: list, forced: Optional[str] = None) -> tuple:
    """(True, what was checked) for the short path, else (False, the first reasons for the full set). Never raises."""
    try:
        if off():
            return False, "%s=off" % VAR
        if forced:
            return False, "the spec asks for the full set: %s" % str(forced)[:160]
        if repo not in REPOS:
            return False, "repo %s is not one the short path covers" % (repo or "(none)")
        paths, lines = [], []
        for p in patches:
            got = read_patch(Path(os.path.expanduser(str(p))).read_text(encoding="utf-8", errors="replace"))
            if not got[0]:
                return False, "patch %s names no changed file" % p
            paths += got[0]
            lines += got[1]
        if not paths:
            return False, "no patch"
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
        why = list(dict.fromkeys(why))
        if why:
            return False, "; ".join(why[:3]) + (" (+%d more)" % (len(why) - 3) if len(why) > 3 else "")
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
