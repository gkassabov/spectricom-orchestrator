"""Pre-fire assertions — machine-checkable subset of the SESSION-BOOT
PRE-FIRE ASSERTION BLOCK (A1-A9).  [HOOK-1, D-S7CORE4-03]

Origin: S7-CORE-4. Gemma_System_Prompt 5.19.3 (brief sizing floor) was loaded in
full at boot and violated twice the same session (ORCH-1 12.4 min, L-11 18.7 min)
while F-15, which was written as an assertion checked at the moment of action,
fired correctly and unprompted twice.  D-S7CORE4-02: a rule that cannot be phrased
as an assertion checked at a decidable moment is not a rule.

The decidable moment for a brief is the fire.  These run inside approval_gate().

ENFORCED:
  A1  Kanban READY  — '## Kanban: <family> row <N>' must be declared, <family> one of
                      `kanban_families` in config/repos.yaml (default SCP_Kanban, Yorsie_Kanban), and row N
                      of the newest <family>_v*.md in the canon dir (`kanban_dir` in
                      config/repos.yaml): the State cell's first word is READY (markdown aside) and it
                      carries no MERGED / COMPLETE / CUT. [ORCH-PREFIRE-PARSE-HAZARDS-1] a READY anywhere
                      in the cell ('DONE … · was: READY', 'SUPERSEDED … · was READY') is not READY.
                      [ORCH-CONTROL-SCOPE-1] S7-CORE-18 L-49: five routes (99-103) were enqueued
                      with no Kanban row; "not decidable from the brief file" was true, and the
                      brief file now names the row that decides it.
  A2  sizing floor  — '## Estimated runtime:' must be declared and its lower bound
                      must be >= 30 min, unless '## Micro-fire trigger:' names a
                      P0-infra or P1-safety trigger (System Prompt 5.9): its value begins with P0 / P1
                      (markdown aside) and does not negate it ('P1-safety: none', 'P1 — n/a'); a P0/P1
                      later in the line ('none — no P1 trigger') is no trigger, and the A2 SIZING
                      failure says so.  [ORCH-PREFIRE-PARSE-HAZARDS-1]
                      [ORCH-PREFIRE-RUNTIME-1] L-102: the line is also the route timeout
                      (orchestrator.parse_brief_timeout reads this module's parse, upper bound
                      × 1.25), so a line that gives no upper bound fails, micro-fire or not, and
                      the pass line names the timeout the route will run under.
  A8  no skip-sit   — 'skip-sit' must not appear in a feature brief (5.5).
  A9  test scope    — exactly one '## Test scope: targeted (D-S7CORE30-05)' or
                      '## Test scope: full — D-S7CORE<n>-<n>' (the George decision that ordered full
                      suites for that brief) header line.  [ORCH-PREFIRE-TEST-SCOPE-1] D-S7CORE30-05.
  A10 no full suite — a targeted brief has no line instructing a suite the pre-merge gate already runs
                      (`npm test` without ' -- <path or pattern>', `sit:gate`, a merge-base baseline,
                      `pytest` without a path — staged off, A10_BARE_PYTEST) unless that line negates
                      it (do not / don't / never / not run).
  A11 depends-on    — every route a '## Depends-on: <brief-stem>[@<repo>][, …]' line names (default repo: the
                      brief's `#!queue … repo=`) is on its repo's merge target — canon_assert.route_merged, the
                      predicate B6 asks. The failure names each unmet stem and where its brief sits; a line that
                      cannot be read is a refusal. No line, no dependency.  [ORCH-DEPENDS-ON-1] F-289: 309b ran
                      on top of a STOPPED 309a. queue_daemon orders the queue by the same answer (D4).
  OPX-1 operability — a brief on Kanban row >= 393 has '## Operability & safety' with a non-empty Telemetry: /
                      Failure mode…: / Rollback…: / Agent permissions…: / PHI…: line ('none'/'n/a' only with a
                      reason of >= 3 words); rows below are grandfathered.  [ORCH-OPEX-PREFIRE-1] D-S7CORE33-20.
  OPX-2 agent policy — ALLOWED FILES naming an agent-runtime path (prefire_opex_paths.json `agent_runtime`) ⇒ the
                      brief cites an AP-… id the newest SCP_Agent_Inventory_v*.md in the canon folder lists. No
                      inventory file ⇒ a refusal (fail closed; OC-4, D-S7CORE51-20). A citation is an id on a
                      '## Agent policy:' / '## Agent policies:' / '## Agent policy (…):' line or in the Operability
                      Agent permissions answer — an id named anywhere else ('## Not in this route:', the body) is
                      not credited, and the refusal names it.  [ORCH-PREFIRE-PARSE-HAZARDS-1]
  OPX-3 George go   — ALLOWED FILES naming a never-autonomous path (prefire_opex_paths.json `protected`) ⇒ a
                      '## George go:' line, or a '## Briefs:' / '## Spec reference:' line saying George … go / agreed.
                      A go line that is a placeholder (OWED, pending, TBD, …), empty, or carries no ruling id / go word /
                      timed quote is no go; words in quotes are George's.  [ORCH-PREFIRE-GO-TYPED-1] D-S7CORE50-27.
                      OPX-2/-3 refuse a brief on row >= 393 with no ALLOWED FILES section (fail closed). An
                      ALLOWED FILES heading is read at any depth, ## … ######; its section runs to the next heading
                      of its depth or shallower.  [ORCH-PREFIRE-ALLOWED-H3-MISSED-1] D-S7CORE53-09.
  ISODEPS           — a brief whose patch or ALLOWED FILES change a package.json or a lockfile (package-lock.json,
                      npm-shrinkwrap.json, pnpm-lock.yaml, yarn.lock) carries '## Isolated deps: true' in its first
                      6000 characters, so its route and unit-baseline worktrees build their own dependency trees
                      instead of linking the main checkout's (BUG-S7CORE22-Y02; PREFIRE_ISODEPS=off skips it, said)
  TESTGUARD         — a brief whose readable patch removes an assertion line from an existing test file (a widened
                      matcher said with it), adds a skip / todo / only / xfail to one, or deletes one, carries a
                      re-pin for that file under '## RULE #8': a rule8_grants GRANT (GRANT + 'Granted: George') OR a
                      declared re-pin line naming the file (testguard_declared: path or file name, a re-pin word or
                      id, no 'not affected' / unchanged / not-yet word); only an undeclared loosening is refused
                      (HX-3, PREFIRE-TEST-GUARD-1, George 2026-12-14 20:09 ET "all recs"; PREFIRE_TESTGUARD=off
                      skips it, said)
  DEPCHANGE         — each '## Dependency change: <pkg>@<exact version> (dev|prod) — George go "<George's words>"'
                      line names an npm package, an exact version (no range, tag or URL) and a go whose quoted words
                      pass OPX-3's go grammar; a bad line, or two for one package, is a refusal. The fire hands the
                      good entries to the executor's npm hook as TONI_DEP_CHANGES: the one install it allows.
                      [ORCH-NPM-FROZEN-1] OC-3, D-S7CORE51-18.
  HDR header window — a header line a reader reads only in the brief's first N chars — Kanban, Estimated runtime,
                      Test scope, Depends-on, Micro-fire trigger, Re-gate of (this module, _HEADER_CHARS = 6000);
                      '## TONI_TIMEOUT_MIN:' and a '## Fire mechanism: … TONI_TIMEOUT_MIN=' line
                      (admission.parse_brief_timeout, ADMISSION_HEADER_CHARS = 4000) — that ends past it is a refusal
                      naming the line, its reader and the window: past it the line reads as absent. Lines inside a
                      code fence are not judged. George go, Dependency change, ALLOWED FILES and Operability & safety
                      are read in the whole file.  [ORCH-PREFIRE-PARSE-HAZARDS-1]

  DRY dry run      — a brief whose Kanban row reads READY (A1 passed), and every brief queue_daemon.py enqueue copies,
                      has a '## DRY RUN (pasted)' block outside a code fence holding a run result (an exit code or a
                      count), no unfilled v1-5 placeholder and no NOT READY.  [ORCH-PREFIRE-DRYRUN-GATE-1] Kanban 727,
                      D-S7CORE54-63 (3), SD-6(a); retro fix 1.
  VERIFY            — each report a '## Verify report: <path>[, …]' header line names exists, and a claim that a test
                      holds / is unchanged / keep-green / green has a run result in its paragraph; a report claiming
                      any run has a command + exit/count line. CLI: `python3 prefire.py --verify-report <file>…`.
                      [ORCH-PREFIRE-DRYRUN-GATE-1] retro fix 7.
  INPUTS            — every `~/_eos/…` path the brief names exists; every 'sha256 <hex>' is 64 hex and matches the
                      file a path on its line names. Code fences, placeholders and globs aside.
                      [ORCH-PREFIRE-DRYRUN-GATE-1] retro fix 6. All three judge when config/repos.yaml has
                      `prefire_dryrun: required` (the live config does; a drift test pins it); PREFIRE_DRYRUN=off skips
                      them, said on every fire.
  MED               — a brief on a repo prefire_med_dosage_paths.json lists (clinical-mp), on Kanban row >= its
                      from_row, whose ALLOWED FILES name a prescribing path (a listed glob, or a file whose text at the
                      merge target writes MedicationRequest dosage) carries '## Med-dosage truth test: <test file>[, …]'
                      naming a test (added by the brief's patch, or on the merge target) whose text names doseAndRate,
                      timing, route and the Sig — else "MED ❌ MED-DOSAGE-TRUTH — …". PREFIRE_MED_DOSAGE=off skips it,
                      said on every fire.  [MED-DOSAGE-TRUTH-1] George 2026-12-10 15:55 ET G-1, SAF-1 escape.
  DRYREQ            — at enqueue, a brief on a repo whose repos.yaml block has `dry_required_runs` (clinical-mp: `tsc -p
                      server`) shows each named run passing in its '## DRY RUN (pasted)' block (a line matching the
                      run's pattern, then exit 0 / rc 0 / 0 errors) — else "DRYREQ ❌ PREFIRE-DRY-TSC-SERVER — …".
                      PREFIRE_DRY_REQUIRED=off skips it, said.  [PREFIRE-DRY-TSC-SERVER-1] dream DR-2026-12-13-1.
  PIN bodies        — PREFIRE-PIN-GREP also reads the exported symbol (or top-level python def / class) whose BODY a
                      changed line sits in, not only a changed declaration line. PREFIRE_PIN_BODIES=off drops the
                      body terms only, said.  [PREFIRE-SYMBOL-PIN-GREP-1] dream DR-2026-12-13-2.

  Re-gate          — a brief whose header has '## Re-gate of: <route branch> <sha>' is a gates-only route
                      (orchestrator ORCH-REGATE-GATE-ONLY-1: no executor runs): A2's sizing floor is waived and the
                      pass line says so; a malformed line is a refusal. Every other check, OPX lines included, holds.

  APPLY            — a brief whose header has '## Apply patch: <path> <sha256>' lands that saved patch with no executor
                      (orchestrator ORCH-APPLY-PATCH-1, SD-1 trial: George 2026-11-16 17:40 "approved", conditions
                      17:52 "Yes"): A2's sizing floor is waived. Refused: a malformed line; a patch carrying the
                      route's own handback or brief copy; a patch that is missing, under /tmp, /var/tmp, /dev/shm or
                      $TMPDIR, of another sha256, binary, or unreadable as `diff --git` blocks (a `---`/`+++`/`@@`
                      header outside a git block's header included); a patch path outside
                      ALLOWED FILES or on the never-autonomous list (OPX-3 `protected`: protected areas join later,
                      with George's go by name); a change to an existing test file, or any change to a conftest.py,
                      a runner config, a setup file (by name, or what a runner config names in `setupFiles` /
                      `globalSetup`), a snapshot, a fixture, a sit/ file or package.json, that no
                      GRANT line under the brief's '## RULE #8' (outside an HTML note) carrying
                      'Granted: George' names (condition 2; a new test file is not a change to a test); no
                      '## Patch author:' line; and no '## Verify report:' report that names the patch's sha256, a
                      'Verifier:' other than the author, 'Wrote any of this change: no' and a READY verdict
                      (condition 1, G-17), or any report on the patch that says NOT READY, or a report with a run
                      claim and no run (727's check). The orchestrator asks the same question again at the fire
                      (--force does not skip it), and refuses a brief whose repo is not the fire's.

NOT enforced here: A3-A7, nor SESSION-BOOT's own A9 (System Prompt v5-38) — this A9 is not that one.
OPX-1/-2/-3 were labelled A12-A14 until ORCH-PREFIRE-RENAME-1: SESSION-BOOT's A12 and A13 are other checks.

Bypass: orchestrator --force, which already means "ALL safety checks bypassed"
and logs a warning.  The one narrower override is PREFIRE_OPEX=off, which skips OPX-1/-2/-3 only and says so on
every fire (D-S7CORE33-20's kill switch); there is deliberately no quiet one.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import yaml

import canon_assert   # A11: route_merged, read off the module at call time
from canon_assert import QueueRepo, disk_family, queue_header

# System Prompt 5.19.3 — briefs target >= 30 min Toni, ideally 45-90.
SIZING_FLOOR_MIN = 30

# [ORCH-CONTROL-SCOPE-1] C3 · A1. The canon dir is `kanban_dir` in config/repos.yaml, else this.
REPOS_CONFIG = Path(__file__).resolve().parent / "config" / "repos.yaml"
KANBAN_DIR_DEFAULT = Path("/mnt/c/Users/gkass/OneDrive/Documents/Spectricom")
# [ORCH-LANE-1] O4 · route 104 handback item 2: the families A1 accepts are `kanban_families` in
# config/repos.yaml; this is the default when the key is absent or not a list of family names.
KANBAN_FAMILIES = ("SCP_Kanban", "Yorsie_Kanban")
_FAMILY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
KANBAN_READY = "READY"
KANBAN_DONE = ("MERGED", "COMPLETE", "CUT")      # any of these in the State cell ⇒ not READY
# [ORCH-PREFIRE-PARSE-HAZARDS-1] (i): READY is the cell's first word ('READY-REFIRE' and 'Ready' are not READY).
_READY_FIRST = re.compile(r"^[^A-Za-z0-9]*" + KANBAN_READY + r"(?![\w-])")

# How much of the brief header to scan for the declarations.
_HEADER_CHARS = 6000
# [ORCH-PREFIRE-PARSE-HAZARDS-1] (iv): admission.parse_brief_timeout's header window and its two override lines. This
# module owns them (one copy — tests/test_admission_parser.py pins it) so that HDR judges the lines admission reads.
ADMISSION_HEADER_CHARS = 4000
TIMEOUT_MIN_LINE = re.compile(r'^## TONI_TIMEOUT_MIN:\s*(\d+)', re.MULTILINE)
FIRE_MECHANISM_TIMEOUT_LINE = re.compile(r'^## Fire mechanism:.*TONI_TIMEOUT_MIN=(\d+)', re.MULTILINE)


def _read(filepath: Path) -> str:
    try:
        return filepath.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


_RUNTIME_LINE = re.compile(r'^##\s*Estimated runtime:\s*(.+)$', re.MULTILINE)
# A unit may touch its number ('2-3h', '90min'); it may not sit inside a word ('admin', 'with').
_MINUTES = re.compile(r'(?<![a-z])m(in(ute)?s?)?\b', re.IGNORECASE)
_HOURS = re.compile(r'(?<![a-z])h(ours?|rs?)?\b', re.IGNORECASE)
# [ORCH-PREFIRE-RUNTIME-1] D1: the route timeout a runtime line asks for is its upper bound × this.
RUNTIME_TIMEOUT_FACTOR = 1.25


def _runtime_line(filepath: Path) -> Optional[re.Match]:
    return _RUNTIME_LINE.search(_read(filepath)[:_HEADER_CHARS])


def parse_declared_runtime(filepath: Path) -> Optional[tuple[int, int]]:
    """(lower, upper) of the brief's '## Estimated runtime:' line, in minutes — the ONE parse of it.

    [ORCH-PREFIRE-RUNTIME-1] D1 · L-102: the sizing floor (parse_declared_estimate) reads the lower
    bound and the route timeout (orchestrator.parse_brief_timeout) the upper. Route 225's '2-3 h'
    was 120 min to this grammar and nothing to the timeout's own, so it ran under the 45-min default.

    None when the line is absent, or gives no number. A single value is both bounds.

    '75-95 min'  -> (75, 95)      '90 min'   -> (90, 90)
    '45-90 min (HIGH-substrate bundle)' -> (45, 90)   (parentheticals stripped first)
    '1.5h' / '2-3 hours' -> (90, 90) / (120, 180)
    """
    m = _runtime_line(filepath)
    if not m:
        return None

    line = re.sub(r'\([^)]*\)', ' ', m.group(1))          # drop parentheticals
    line = line.replace('–', '-').replace('—', '-')  # en/em dash -> hyphen
    nums = [float(n) for n in re.findall(r'\d+(?:\.\d+)?', line)]
    if not nums:
        return None

    if _HOURS.search(line) and not _MINUTES.search(line):
        nums = [n * 60 for n in nums]

    return int(min(nums)), int(max(nums))


def parse_declared_estimate(filepath: Path) -> Optional[int]:
    """Lower bound of the brief's '## Estimated runtime:' line, in minutes.

    Returns None when the line is absent — which is itself an A2 failure, and is
    exactly what happened on both S7-CORE-4 routes: neither brief declared one.
    """
    runtime = parse_declared_runtime(filepath)
    return runtime[0] if runtime else None


def runtime_timeout(filepath: Path) -> Optional[int]:
    """The route timeout the '## Estimated runtime:' line asks for: its upper bound × 1.25, in minutes.
    None when it gives none. orchestrator.parse_brief_timeout returns this unless a TONI_TIMEOUT_MIN
    header or Fire mechanism override comes first."""
    runtime = parse_declared_runtime(filepath)
    return int(runtime[1] * RUNTIME_TIMEOUT_FACTOR) if runtime else None


# [ORCH-REGATE-GATE-ONLY-1] `## Re-gate of: <route branch> <sha>` — the orchestrator re-runs the gates on that
# branch and fires no executor. Read here and by orchestrator.py (one parser).
_REGATE_LINE = re.compile(r'^##[ \t]*Re-gate of:[ \t]*(.*?)[ \t]*$', re.MULTILINE)
_REGATE_VALUE = re.compile(r'^`?(\S+?)`?\s+`?([0-9a-fA-F]{7,40})`?$')


def regate_line(filepath: Path) -> Optional[str]:
    """The `## Re-gate of:` value as written, or None when the brief has no such line."""
    m = _REGATE_LINE.search(_read(filepath)[:_HEADER_CHARS])
    return m.group(1) if m else None


def parse_regate(filepath: Path) -> Optional[tuple[str, str]]:
    """(route branch, sha) from a well-formed `## Re-gate of:` line; None when absent or malformed."""
    raw = regate_line(filepath)
    m = _REGATE_VALUE.match(raw.strip()) if raw is not None else None
    return (m.group(1), m.group(2).lower()) if m else None


# [ORCH-APPLY-PATCH-1] SD-1 trial (George 2026-11-16 17:40 "approved"; conditions 17:52 "Yes"): `## Apply patch: <path>
# <sha256>` — the orchestrator applies that exact saved patch to a branch cut from the merge target, fires no executor,
# runs the normal gate and lands it. Read here and by orchestrator.py (one parser); apply_patch_problems is the one judge.
_APPLY_LINE = re.compile(r'^##[ \t]*Apply patch:[ \t]*(.*?)[ \t]*$', re.MULTILINE)
_APPLY_VALUE = re.compile(r'^`?(\S+?)`?\s+`?([0-9a-fA-F]{64})`?$')
_AUTHOR_LINE = re.compile(r'^##[ \t]*Patch author:[ \t]*(.*?)[ \t]*$', re.MULTILINE)
_DIFF_GIT = re.compile(r'^diff --git a/(\S+) b/(\S+)$')
_HUNK = re.compile(r'^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@')
# a test file or test harness, by path: a tests/ / __tests__/ / __mocks__/ / e2e/ / test-utils/ directory, or a test-named
# file (test_*.py, *_test.py, conftest.py, *.test.ts, *.spec.tsx, vitest/jest/playwright config); r3 (S7-CORE-56, C2-a):
# a __snapshots__/ / __fixtures__/ / fixtures/ / sit/ directory, a *.snap file or a *.fixture(s).* file — a snapshot IS an
# assertion, a fixture is what the assertion reads, and sit/ is clinical-mp's SIT tree (invariants, harness, runner)
_TEST_PATH = re.compile(r'(?:^|/)(?:tests?|__tests__|__mocks__|__snapshots__|__fixtures__|fixtures|sit|e2e'
                        r'|test[-_]?utils?|testing)/'
                        r'|(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py|conftest\.py|[^/]*\.(?:test|spec)\.[cm]?[jt]sx?'
                        r'|[^/]*\.snap|[^/]*\.fixtures?\.[^/]*|(?:vitest|jest|playwright)\.[^/]*)$', re.IGNORECASE)
# r2 (verifier m-1): what decides how EVERY existing test runs — a conftest.py, a runner's config or the package scripts.
# Added or changed, it needs a grant in the trial. r4 (VERIFY-r3 M-1): `.pytest.ini` too — pytest reads it as it reads
# `pytest.ini` (_pytest/config/findpaths.py), so a new one could set `addopts = -k "not …"`; r5 (VERIFY-r4 M-1r):
# `pytest.toml` / `.pytest.toml` too — pytest 9 reads them before `pytest.ini` in every folder.
_RUNNER_PATH = re.compile(r'(?:^|/)(?:conftest\.py|\.?pytest\.(?:ini|toml)|pyproject\.toml|setup\.cfg|tox\.ini|package\.json'
                          r'|(?:vitest|vite|jest|playwright)(?:\.[^/]+)?\.config\.[^/]*|[^/]*\.setup\.[cm]?[jt]sx?'
                          r'|setupTests\.[cm]?[jt]sx?)$', re.IGNORECASE)
# r3 (n-2): what a repo's runner config names in `setupFiles` runs before every test, whatever its name; S7-CORE-56 (C2-b):
# every vite / vitest / jest / playwright config at the root or one folder down (`server/vitest.config.ts`,
# `vitest.sit.config.ts`, `playwright.config.ts`), and `setupFilesAfterEnv`, `globalSetup`, `globalTeardown` too
_RUNNER_CONFIG_NAME = re.compile(r'^(?:vitest|vite|jest|playwright)(?:\.[^/]+)?\.config\.[cm]?[jt]s$', re.IGNORECASE)
_SETUP_FILES = re.compile(r'\b(?:setupFiles(?:AfterEnv)?|globalSetup|globalTeardown)\s*:\s*'
                          r'(\[[^\]]*\]|["\'][^"\']+["\'])')
# r4 (VERIFY-r3 M-1): a NEW file the runner loads on its own — a `__mocks__/` neighbour (vitest/jest load it for every
# bare `vi.mock('…')` / `jest.mock('…')` of the module beside it) or an `__init__.py` under a test directory (it
# changes how pytest names and imports every test beside it) — changes existing tests without touching them
_MOCKS_DIR = re.compile(r'(?:^|/)__mocks__/', re.IGNORECASE)
_INIT_PY = re.compile(r'(?:^|/)__init__\.py$', re.IGNORECASE)
# r4 (VERIFY-r3 m-1): every header line git reads a rename or copy path from — `rename old` / `rename new` are git's
# older spellings of `rename from` / `rename to` and git still applies them
_RENAME_LINE = re.compile(r'^(?:rename (from|to|old|new)|copy (from|to)) (.*)$')
# r4 (VERIFY-r3 m-3): a line indented 4+ columns is an indented code block (or a nested item) — never a grant
_INDENTED = re.compile(r'^(?: {0,3}\t| {4})')
# r5 (VERIFY-r4 m-1): a fence line is indented 0-3 spaces (CommonMark); a ``` indented 4+ inside a fence is content.
# Used by the grant reader only — the shared `_FENCE` is read by the daemon's in-memory allowed_paths /
# dependency_status, and is left as it is (no daemon restart owed).
_GRANT_FENCE = re.compile(r'^ {0,3}(?:```|~~~)')
_ZERO_WIDTH = re.compile('[\u200b-\u200f\u2060\ufeff]')
_HTML_NOTE = re.compile(r'<!--.*?(?:-->|\Z)', re.DOTALL)    # S7-CORE-56 (C2-c): an unclosed note runs to the end
_RULE8_HEADING = re.compile(r'^##\s*RULE\s*#\s*8\b', re.IGNORECASE)
_GRANT_WORD = re.compile(r'\bGRANT\b')                       # upper case: '**Grants:** none' is not a grant line
# r2 (verifier M-1): a grant counts only on a line that says it was given — `Granted: George` — an allow-list, not a
# deny-list; the deny words still refuse beside it, and a `Searches:` line never grants.
_GRANT_GIVEN = re.compile(r'\bGranted:\s*George\b')
_GRANT_NOT_YET = re.compile(r'\b(?:ASKED|OPEN|PENDING|TBD|OWED|REFUSED|DENIED|NOT\s+GRANTED)\b', re.IGNORECASE)
_SEARCH_LINE = re.compile(r'^[\s>*_`-]*Searches?\b', re.IGNORECASE)
_SPAN = re.compile(r'`([^`\n]+)`')
_STAMP = re.compile(r'^[\s>*_`-]*(Patch sha256|Verifier|Wrote any of this change|Verdict)[*_`]*\s*:[*_`\s]*(.*?)[*_`\s]*$',
                    re.IGNORECASE)
_WROTE_NO = re.compile(r'no[.!]?', re.IGNORECASE)            # r2 (m-3): exactly `no`, markdown and a full stop aside
APPLY_TEMP_ROOTS = ("/tmp/", "/var/tmp/", "/dev/shm/")   # G-1: never a temporary folder; $TMPDIR too (tests patch these)
APPLY_TMPDIR_ENV = "TMPDIR"
APPLY_PREFIX = "APPLY ❌ "
APPLY_RULING = "SD-1 trial, George 2026-11-16 17:40 / 17:52 (ORCH-APPLY-PATCH-1)"


def apply_line(filepath: Path) -> Optional[str]:
    """The `## Apply patch:` value as written, or None when the brief has no such line."""
    m = _APPLY_LINE.search(_read(filepath)[:_HEADER_CHARS])
    return m.group(1) if m else None


def parse_apply(filepath: Path) -> Optional[tuple[Path, str]]:
    """(patch path, ~ expanded; sha256, lower case) from a well-formed `## Apply patch:` line; None when absent or
    malformed."""
    raw = apply_line(filepath)
    m = _APPLY_VALUE.match(raw.strip()) if raw is not None else None
    return (Path(os.path.expanduser(m.group(1))), m.group(2).lower()) if m else None


def patch_author(filepath: Path) -> Optional[str]:
    """The `## Patch author:` value (markdown stripped), or None when absent or empty."""
    m = _AUTHOR_LINE.search(_read(filepath)[:_HEADER_CHARS])
    text = _MD.sub("", m.group(1)).strip() if m else ""
    return text or None


def _who(name: str) -> str:
    """An agent name as compared: markdown, case, spacing, punctuation, hyphens and zero-width characters aside (r3,
    n-3: 'Brief-author worker s55-a.' is 'brief author worker s55 a')."""
    return re.sub(r"[\W_]+", "", _ZERO_WIDTH.sub("", name).lower())


def is_test_path(path: str) -> bool:
    return bool(_TEST_PATH.search(path))


def is_runner_config(path: str, setup: tuple = ()) -> bool:
    """r2 (m-1): a conftest.py, a test runner's config or package.json — it changes how every existing test runs; r3
    (n-2): a `*.setup.*` / `setupTests.*` file, or any file in `setup` (the repo's own `setupFiles`)."""
    return bool(_RUNNER_PATH.search(path)) or path in setup


def needs_grant(path: str, kind: str, setup: tuple = ()) -> bool:
    """Condition 2: a change to an existing test file (modified, deleted, renamed away), or any change — new ones too —
    to a conftest.py / runner config / setup file / package.json. r4 (VERIFY-r3 M-1): a NEW file under a `__mocks__/`
    directory, or a new `__init__.py` under a test directory, too — the runner loads each on its own."""
    if is_runner_config(path, setup):
        return True
    if kind != "added":
        return is_test_path(path)
    return bool(_MOCKS_DIR.search(path)) or (bool(_INIT_PY.search(path)) and is_test_path(path))


def _repo_entry(repo: Optional[str]) -> dict:
    """config/repos.yaml `repos.<repo>`, or {} (unread, unnamed, or not there)."""
    repos = _config_value("repos")
    entry = repos.get(repo) if isinstance(repos, dict) and repo else None
    return entry if isinstance(entry, dict) else {}


def _runner_configs(project: Path) -> list[Path]:
    """The vite / vitest / jest / playwright configs at the project root and one folder down (dot-folders and
    node_modules aside), sorted by path."""
    out: list[Path] = []
    try:
        top = sorted(Path(project).iterdir())
    except OSError:
        return out
    for e in top:
        if e.is_file() and _RUNNER_CONFIG_NAME.match(e.name):
            out.append(e)
    for d in top:
        if not d.is_dir() or d.name.startswith(".") or d.name == "node_modules":
            continue
        try:
            out += [e for e in sorted(d.iterdir()) if e.is_file() and _RUNNER_CONFIG_NAME.match(e.name)]
        except OSError:
            continue
    return out


def setup_files(project: Optional[Path]) -> tuple:
    """r3 (n-2): every path a runner config of the repo names in `setupFiles`, repo-relative ('./' dropped); () when
    there is no such config or project. S7-CORE-56 (C2-b): `setupFilesAfterEnv`, `globalSetup`, `globalTeardown`
    too, in every config `_runner_configs` finds; a path in a config one folder down is listed both relative to that
    folder and to the root (fails closed: either may be how the runner resolves it). Read-only."""
    if project is None:
        return ()
    found: list[str] = []
    for cfg in _runner_configs(Path(project)):
        try:
            text = cfg.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        sub_dir = cfg.parent.relative_to(Path(project)).as_posix()
        for m in _SETUP_FILES.finditer(text):
            for q in re.findall(r'["\']([^"\']+)["\']', m.group(1)):
                q = q[2:] if q.startswith("./") else q.lstrip("/")
                cands = [q] if sub_dir in ("", ".") else [posixpath.normpath(sub_dir + "/" + q), q]
                for c in cands:
                    if c and not c.startswith("..") and c not in found:
                        found.append(c)
    return tuple(found)


def temp_roots() -> list[str]:
    """APPLY_TEMP_ROOTS and $TMPDIR, each as its real path with a trailing '/'."""
    roots = list(APPLY_TEMP_ROOTS)
    extra = os.environ.get(APPLY_TMPDIR_ENV, "").strip() if APPLY_TMPDIR_ENV else ""
    if extra:
        roots.append(extra)
    return [os.path.realpath(r).rstrip("/") + "/" for r in roots if r]


def patch_files(text: str) -> tuple[list[tuple[str, str]], Optional[str]]:
    """([(path, kind)], None) — every path a `git diff` patch touches, kind 'added' | 'deleted' | 'modified' (a rename
    is its old path 'deleted' and its new path 'added'; a copy, the new path 'added'); ([], why) when the patch cannot
    be judged: no `diff --git` block, a quoted or spaced path (a quoted `rename`/`copy` value too, r4), a binary
    patch, a/b paths that differ with no rename, or
    (r2, verifier m-2) a `--- ` / `+++ ` / `@@` header outside a `diff --git` block's own header — hunks are counted by
    their line numbers, so a traditional block git would also apply cannot hide after a git one."""
    out: list[tuple[str, str]] = []
    cur = None                                    # [a, b, kind, rename_from, rename_to, copy_to] of the open block
    header = False
    old_left = new_left = 0                       # lines still owed by the open hunk

    def close() -> Optional[str]:
        if cur is None:
            return None
        a, b, kind, rfrom, rto, copy = cur
        if rfrom or rto:
            if not (rfrom and rto):
                return "a rename without both of its paths (%s)" % a
            out.extend([(rfrom, "deleted"), (rto, "added")])
        elif copy:
            out.append((copy, "added"))             # r4: the path git creates is `copy to`'s, not the b/ path
        elif a != b:
            return "a block whose a/ and b/ paths differ with no rename (%s, %s)" % (a, b)
        else:
            out.append((a, kind))
        return None

    for raw in text.splitlines():
        if old_left > 0 or new_left > 0:          # inside a hunk: its body, whatever it says
            tag = raw[:1]
            if tag == "\\":
                continue
            if tag not in (" ", "-", "+", ""):
                return [], "a hunk shorter than its header says (%s)" % raw[:80]
            if tag in (" ", ""):
                old_left, new_left = old_left - 1, new_left - 1
            elif tag == "-":
                old_left -= 1
            else:
                new_left -= 1
            if old_left < 0 or new_left < 0:
                return [], "a hunk longer than its header says (%s)" % raw[:80]
            continue
        if raw.startswith("diff --git "):
            why = close()
            if why:
                return [], why
            m = _DIFF_GIT.match(raw)
            if not m:
                return [], "a quoted or spaced path is not judged: %s" % raw[:120]
            cur, header = [m.group(1), m.group(2), "modified", None, None, None], True
            continue
        if raw.startswith(("GIT binary patch", "Binary files ")):
            return [], "a binary patch is not judged"
        h = _HUNK.match(raw)
        if h:
            if cur is None:
                return [], "a hunk outside a `diff --git` block is not judged: %s" % raw[:80]
            header = False
            old_left = int(h.group(1)) if h.group(1) is not None else 1
            new_left = int(h.group(2)) if h.group(2) is not None else 1
            continue
        if raw.startswith(("--- ", "+++ ")):
            if cur is None or not header:
                return [], "a `%s` header outside a `diff --git` block's header is not judged" % raw[:60]
            continue
        if cur is None or not header:
            continue
        if raw.startswith("new file mode"):
            cur[2] = "added"
        elif raw.startswith("deleted file mode"):
            cur[2] = "deleted"
        elif _RENAME_LINE.match(raw):
            rm = _RENAME_LINE.match(raw)
            val = rm.group(3)
            if val.startswith('"'):                 # r4 (VERIFY-r3 m-1): git un-quotes it; the judge would not
                return [], "a quoted path is not judged: %s" % raw[:120]
            if rm.group(1) in ("from", "old"):
                cur[3] = val
            elif rm.group(1) in ("to", "new"):
                cur[4] = val
            elif rm.group(2) == "to":
                cur[5] = val
    if old_left > 0 or new_left > 0:
        return [], "the patch ends inside a hunk"
    why = close()
    if why:
        return [], why
    if not out:
        return [], "no `diff --git` block — not a git patch"
    return out, None


def _grant_words(raw: str) -> str:
    """[PREFIRE-GRANT-DENYWORD-1] (1304) a grant line with every path word of its `code spans` (a word with a '/' or a
    file extension — what rule8_grants grants) removed: the deny words judge the grant's own words, never the names of
    the files it grants (1277: `labs-grid-order-open-hides-1.test.tsx` read as OPEN). Every other word stays (`OPEN`)."""
    def is_path(w: str) -> bool:
        w = re.sub(r":\d[\d,\-–]*$", "", w.strip("\"'“”‘’,;").rstrip(".:"))
        return "/" in w or re.search(r"\.[A-Za-z]\w{0,5}$", w) is not None

    return _SPAN.sub(lambda m: " " + " ".join(w for w in m.group(1).split() if not is_path(w)) + " ", raw)


def rule8_grants(filepath: Path) -> tuple[list[str], list[str]]:
    """(granted paths, lines not counted). A grant is a line under the brief's `## RULE #8` heading(s), outside a code
    fence and not indented 4+ columns (r4, VERIFY-r3 m-3: an indented code block), carrying the upper-case word GRANT AND
    `Granted: George` (r2, verifier M-1: an allow-list), and none of
    ASKED / OPEN / PENDING / TBD / OWED / REFUSED / DENIED / NOT GRANTED; a `Searches:` line never grants. Each `code
    span` on a grant line with a '/' or a file extension is a granted path (a `:<lines>` suffix dropped). A GRANT line
    not counted is returned in the second list, so a refusal can name it."""
    # r3 (n-1): an HTML note is not the brief — a GRANT (or a `Granted: George`) inside `<!-- … -->` does not count
    text = _HTML_NOTE.sub(lambda m: "\n" * m.group(0).count("\n"), _read(filepath))
    lines = _section(text, _RULE8_HEADING, every=True, fence=_GRANT_FENCE) or []
    granted: list[str] = []
    pending: list[str] = []
    fenced = False
    for raw in lines:
        if _GRANT_FENCE.match(raw):
            fenced = not fenced
            continue
        if fenced or not _GRANT_WORD.search(raw) or _SEARCH_LINE.match(raw):
            continue
        if _INDENTED.match(raw):                    # r4 (VERIFY-r3 m-3): an indented code block is not the brief
            pending.append("(indented 4+ columns, not counted) " + raw.strip()[:100])
            continue
        if not _GRANT_GIVEN.search(_MD.sub("", raw).replace("_", "")) or _GRANT_NOT_YET.search(_grant_words(raw)):
            pending.append(raw.strip()[:120])
            continue
        words = []
        for span in _SPAN.findall(raw):
            for w in span.split():
                w = re.sub(r":\d[\d,\-–]*$", "", w.strip("\"'“”‘’,;").rstrip(".:"))
                w = w[2:] if w.startswith("./") else w
                if w and ("/" in w or re.search(r"\.[A-Za-z]\w{0,5}$", w)) and w not in granted:
                    words.append(w)
        if _E1_STANDING.search(raw):                    # [PREFIRE-ASK-NOT-GO-1] (b) the never-list is never granted
            try:
                never = e1_standing_never(words)
            except ValueError as e:
                never = ["(the protected list cannot be read: %s)" % e]
            if never:
                pending.append("(the E1 standing go does not cover %s — George's go by name) %s" % (_list(never), raw.strip()[:100]))
                continue
        granted.extend(w for w in words if w not in granted)
    return granted, pending


def verify_stamp(report: Path) -> dict[str, str]:
    """The trial stamp of a verifier report: the first 'Patch sha256:' / 'Verifier:' / 'Wrote any of this change:' /
    'Verdict:' line of each (markdown and a bullet aside), keyed in lower case; outside code fences."""
    stamp: dict[str, str] = {}
    try:
        text = report.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return stamp
    for _, raw in _unfenced(text):
        m = _STAMP.match(raw)
        if m and m.group(1).lower() not in stamp:
            stamp[m.group(1).lower()] = m.group(2).strip()
    return stamp


def _stamp_names(stamp: dict[str, str], sha: str) -> bool:
    return sha in [h.lower() for h in re.findall(r"[0-9a-fA-F]{64}", stamp.get("patch sha256", ""))]


def _stamp_problem(stamp: dict[str, str], sha: str, author: Optional[str]) -> Optional[str]:
    """Why a report does not clear the patch, or None."""
    if not _stamp_names(stamp, sha):
        return "names no 'Patch sha256: %s…' (the 64 hex of this patch)" % sha[:12]
    who = stamp.get("verifier", "")
    if not _who(who):
        return "names no 'Verifier:'"
    if author and _who(who) == _who(author):
        return "its verifier '%s' is the patch author — condition 1: a fresh verifier reviews it (G-17)" % who[:60]
    wrote = _MD.sub("", stamp.get("wrote any of this change", "")).strip()
    if wrote.lower().startswith("yes"):
        return ("its verifier '%s' wrote part of this change — condition 1: a fresh verifier reviews it (G-17)"
                % who[:60])
    if not _WROTE_NO.fullmatch(wrote):
        return "has no 'Wrote any of this change: no' line (it says '%s'; exactly `no`)" % wrote[:60]
    verdict = _MD.sub("", stamp.get("verdict", "")).strip().upper()
    if not verdict.startswith("READY"):
        return "its verdict is '%s', not READY" % (stamp.get("verdict", "") or "none")[:60]
    return None


def apply_patch_problems(filepath: Path, data: Optional[bytes] = None, project: Optional[Path] = None,
                         briefs_subdir: Optional[str] = None) -> list[str]:
    """APPLY. [] when the brief is not an apply-patch brief, or when its `## Apply patch:` patch may land with no
    executor; else one 'APPLY ❌ …' refusal per fault (fails closed: what cannot be judged is refused). `data`: the
    patch bytes the caller will apply (r2, m-6: judged and applied from one read); read from the path when None.
    `project` / `briefs_subdir`: the fire's checkout and briefs folder; from config/repos.yaml for the brief's repo
    when None (r3, n-2 / n-4)."""
    raw = apply_line(filepath)
    if raw is None:
        return []
    named = parse_apply(filepath)
    if named is None:
        return [APPLY_PREFIX + "'## Apply patch: %s' is not '<path> <sha256 (64 hex)>' (%s)" % (raw[:120], APPLY_RULING)]
    patch, sha = named
    if not patch.is_absolute():
        return [APPLY_PREFIX + "the patch path %s is not absolute (write ~/_eos/… or /home/…)" % patch]
    real = os.path.realpath(patch)
    hit = next((t for t in temp_roots() if (real + "/").startswith(t)), None)
    if hit:
        return [APPLY_PREFIX + "the patch %s is under /tmp (%s) — a saved change lives in a durable folder, never a "
                "temporary one (G-1)" % (patch, hit)]
    if data is None:
        try:
            data = patch.read_bytes()
        except OSError as e:
            return [APPLY_PREFIX + "the patch %s cannot be read (%s)" % (patch, e.strerror or e)]
    got = _sha256_bytes(data)
    if got != sha:
        return [APPLY_PREFIX + "the patch %s has sha256 %s…, the brief names %s… — not the patch that was verified"
                % (patch.name, got[:12], sha[:12])]
    files, why = patch_files(data.decode("utf-8", errors="replace"))
    if why:
        return [APPLY_PREFIX + "the patch %s cannot be judged: %s" % (patch.name, why)]
    out: list[str] = []
    paths = [p for p, _ in files]
    repo = queue_header(filepath).get("repo")
    entry = _repo_entry(repo)
    if project is None and entry.get("project_dir"):
        project = Path(os.path.expanduser(str(entry["project_dir"])))
    briefs = (briefs_subdir or entry.get("briefs_subdir") or "briefs").strip("/")
    own = [p for p in paths if p in ("%s/%s.handback.md" % (briefs, filepath.stem), "%s/%s" % (briefs, filepath.name))]
    if own:
        out.append(APPLY_PREFIX + "the patch carries %s — the route's handback and brief copy are the orchestrator's to "
                   "write; an apply-patch patch may not carry them (take them out of the patch)" % _list(own))
    setup = setup_files(project)
    try:
        protected = _named(paths, opex_paths("protected", repo))
    except ValueError as e:
        protected = None
        out.append(APPLY_PREFIX + "the protected path list cannot be read: %s (fails closed)" % e)
    if protected:
        out.append(APPLY_PREFIX + "the patch touches never-autonomous path(s) %s — protected areas are not in the "
                   "trial; they join later, with George's go by name (SD-1)" % _list(protected))
    allowed = allowed_paths(filepath)
    if allowed is None:
        out.append(APPLY_PREFIX + "the brief has no ALLOWED FILES section — a patch path cannot be checked against it")
    else:
        outside = [p for p in paths if not any(path_matches(p, a) for a in allowed)]
        if outside:
            out.append(APPLY_PREFIX + "the patch touches path(s) outside ALLOWED FILES: %s" % _list(outside))
    granted, pending = rule8_grants(filepath)
    edited = ["%s (%s)" % (p, k) for p, k in files if needs_grant(p, k, setup) and p not in granted]
    if edited:
        out.append(APPLY_PREFIX + "the patch changes test file(s) %s that no GRANT line under '## RULE #8' with "
                   "'Granted: George' names — condition 2: a test not granted in the brief is not changed%s"
                   % (_list(edited), "; GRANT line(s) not given: %s" % " | ".join(pending[:2]) if pending else ""))
    author = patch_author(filepath)
    if author is None:
        out.append(APPLY_PREFIX + "no '## Patch author:' line — the verifier cannot be shown to be someone else")
    reports, bad = verify_reports(filepath)
    out += [APPLY_PREFIX + b[len("VERIFY ❌ — "):] if b.startswith("VERIFY ❌ — ") else APPLY_PREFIX + b for b in bad]
    if not reports:
        out.append(APPLY_PREFIX + "no '## Verify report:' line — SD-1 lands only a change an independent verifier "
                   "checked")
    else:
        whys, clears = [], False
        for r in reports:
            if not r.is_file():
                whys.append("%s does not exist" % r.name)
                continue
            stamp = verify_stamp(r)
            # r2 (m-4): any report on this patch that says NOT READY refuses, whatever another one says
            if _stamp_names(stamp, sha) and "NOT READY" in _MD.sub("", stamp.get("verdict", "")).upper():
                out.append(APPLY_PREFIX + "%s says NOT READY on this patch (%s) — a READY report beside it does not "
                           "outvote it" % (r.name, stamp.get("verdict", "")[:60]))
            # r2 (m-8): 727's run-claim check at the fire too (--force and PREFIRE_DRYRUN=off skip prefire's)
            out += [APPLY_PREFIX + v[len("VERIFY ❌ — "):] if v.startswith("VERIFY ❌ — ") else APPLY_PREFIX + v
                    for v in verify_report_problems(r)]
            why = _stamp_problem(stamp, sha, author)
            if why is None:
                clears = True
            else:
                whys.append("%s %s" % (r.name, why))
        if not clears:
            out.append(APPLY_PREFIX + "no verifier report clears this patch: %s" % " | ".join(whys[:3]))
    return out


def apply_patch_summary(filepath: Path) -> str:
    """The pass line's detail for a clean apply-patch brief."""
    patch, sha = parse_apply(filepath)
    files, _ = patch_files(patch.read_text(encoding="utf-8", errors="replace"))
    entry = _repo_entry(queue_header(filepath).get("repo"))
    setup = setup_files(Path(os.path.expanduser(str(entry["project_dir"]))) if entry.get("project_dir") else None)
    edits = [p for p, k in files if needs_grant(p, k, setup)]
    who = next((verify_stamp(r).get("verifier", "") for r in verify_reports(filepath)[0]
                if r.is_file() and _stamp_problem(verify_stamp(r), sha, patch_author(filepath)) is None), "")
    return ("%s sha256 %s… — %d file(s), none protected, all in ALLOWED FILES; %d test edit(s), each granted; verifier "
            "'%s' ≠ author '%s'" % (patch.name, sha[:12], len(files), len(edits), who[:40],
                                    (patch_author(filepath) or "")[:40]))


def _sha256_bytes(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


_MICROFIRE_LINE = re.compile(r'^##\s*Micro-fire trigger:\s*(.+)$', re.MULTILINE)
# [ORCH-PREFIRE-PARSE-HAZARDS-1] (ii): the value begins with the P0/P1 token (and any '-qualifier'), and what follows it
# — past ':', dashes and spaces — is not a negation ('P1-safety: none', 'P1 — n/a').
_MICROFIRE_TOKEN = re.compile(r'P[01](?![0-9A-Za-z])(?:-\w+)*', re.IGNORECASE)
_MICROFIRE_NEGATED = re.compile(r'[\s:—–-]*(?:none|n/a|na|no|not|never)\b', re.IGNORECASE)
MICROFIRE_NOT_A_TRIGGER = ("The '## Micro-fire trigger:' line is not a trigger: it must begin with P0 or P1 and not "
                           "negate it (ORCH-PREFIRE-PARSE-HAZARDS-1).")


def microfire_line(filepath: Path) -> Optional[str]:
    """The '## Micro-fire trigger:' value as written (stripped), trigger or not; None when the brief has no such line."""
    m = _MICROFIRE_LINE.search(_read(filepath)[:_HEADER_CHARS])
    return m.group(1).strip() if m else None


def parse_microfire_trigger(filepath: Path) -> Optional[str]:
    """'## Micro-fire trigger:' line, if it names a P0-infra or P1-safety trigger.

    System Prompt 5.9 / A2: under the sizing floor is permitted only when the
    micro-fire trigger is named IN WRITING. A bare line does not satisfy it.
    [ORCH-PREFIRE-PARSE-HAZARDS-1] (ii): named means the value (`*` and backticks aside) BEGINS with P0 / P1 and does
    not negate it — 'none — no P1-safety trigger', 'not P0', 'P1-safety: none', 'P1 — n/a' are no trigger.
    """
    text = microfire_line(filepath)
    if text is None:
        return None
    m = _MICROFIRE_TOKEN.match(_MD.sub("", text).strip())
    if not m or _MICROFIRE_NEGATED.match(m.string, m.end()):
        return None
    return text


# A line that NEGATES the flag ("No --skip-sit", "never --skip-sit", "without
# --skip-sit") is a compliance note, not an invocation. Matching the bare
# substring false-positived on exactly that shape in the S7-CORE-3 bundle.
_NEGATION = re.compile(
    r"\b(no|not|never|without|avoid|omit|remove[ds]?|absent|don'?t|do not)\b",
    re.IGNORECASE)


def find_skip_sit(filepath: Path) -> list[str]:
    """A8 / System Prompt 5.5 — '--skip-sit' never belongs in a feature brief.

    Returns the offending lines (invocations only; negated mentions are allowed).
    """
    hits: list[str] = []
    for raw in _read(filepath).splitlines():
        idx = raw.find('skip-sit')
        if idx < 0:
            continue
        if _NEGATION.search(raw[:idx]):
            continue          # "No `--skip-sit`: ..." — a compliance note
        hits.append(raw.strip()[:160])
    return hits


# ── A9 / A10: the test scope ─────────────────────────────────────────────────
# [ORCH-PREFIRE-TEST-SCOPE-1] D-S7CORE30-05 (George 2026-10-16 14:43: no duplicate regression runs). The
# pre-merge gate runs the full suites right after the executor, and nightly + before every tester session;
# a brief that has the executor run one too pays for it twice. Nothing checked the gates paragraph existed.
_TEST_SCOPE_LINE = re.compile(r'^##\s*Test scope\s*:(?P<text>.*)$', re.MULTILINE)
_TEST_SCOPE_TARGETED = re.compile(r'targeted\s*\(D-S7CORE30-05\)')
_TEST_SCOPE_FULL = re.compile(r'full\s*[—–-]\s*D-S7CORE\d+-\d+')      # full — <the George decision>
A9_REFUSAL = ("A9 TEST-SCOPE — the brief does not declare its test scope "
              "(`## Test scope: targeted (D-S7CORE30-05)`)")

# A10. The gates paragraph says the opposite on the same line ("Do NOT run the full `npm test`, a merge-base
# baseline, or `npm run sit:gate`"), so a line that negates is allowed — anywhere on it, unlike A8's.
_A10_NEGATION = re.compile(r"\b(?:do\s+not|don['’]t|never|not\s+run)\b", re.IGNORECASE)
_A10_SUITES = (
    # `npm test` / `npm run test` not given ` -- <path or pattern>` (flags after the `--` are not one)
    re.compile(r"\bnpm\s+(?:run\s+)?test(?![\w:-])(?!\s+--\s+(?:-\S*\s+)*[^\s`-])", re.IGNORECASE),
    re.compile(r"\bsit:gate\b", re.IGNORECASE),
    re.compile(r"\bmerge-base\s+baseline\b", re.IGNORECASE),
)
_PYTEST = re.compile(r"\bpytest(?![\w-]|\.\w)", re.IGNORECASE)        # not pytest.ini, pytest-xdist, _pytest
# STOP (b) of route 283's brief: ON, this clause refuses brief 286, queued at the time, on its gates line
# (:48 "Gates: `pytest` on the changed/new test files only" — no path, no negation). Staged OFF; turn it on
# once no queued brief has such a line (283 handback, found-and-left). The other three clauses are on.
A10_BARE_PYTEST = False
_PATH_ARG = re.compile(r"/|\.py\b|::|^<")                                 # tests/x.py, x.py::t, <changed paths>


def _bare_pytest(raw: str) -> bool:
    """A `pytest` given no path: the first word after it that is not a flag, up to the code span's end (or
    the line's), is not a path. '`pytest -q`', '`pytest` on the changed files' are bare; '`pytest
    tests/test_prefire.py`', 'pytest -q <changed paths>' are not."""
    for m in _PYTEST.finditer(raw):
        words = [w for w in raw[m.end():].split("`", 1)[0].replace("*", " ").split() if not w.startswith("-")]
        if not words or not _PATH_ARG.search(words[0]):
            return True
    return False


def parse_test_scope(filepath: Path) -> tuple[Optional[str], str]:
    """A9. ('targeted' | 'full', the header line) when the brief carries exactly one '## Test scope:' line
    and it is `targeted (D-S7CORE30-05)` or `full — D-S7CORE<n>-<n>`; (None, what is wrong) otherwise —
    '' when there is no such line."""
    lines = [(m.group(0).strip(), m.group("text").strip())
             for m in _TEST_SCOPE_LINE.finditer(_read(filepath)[:_HEADER_CHARS])]
    if not lines:
        return None, ""
    if len(lines) > 1:
        return None, "%d '## Test scope:' lines, exactly one: %s" % (len(lines), " | ".join(l for l, _ in lines))
    line, text = lines[0]
    if _TEST_SCOPE_TARGETED.fullmatch(text):
        return "targeted", line
    if _TEST_SCOPE_FULL.fullmatch(text):
        return "full", line
    # [ORCH-QUEUE-LOOSEN-1] (4) D-S7CORE58: any other `targeted…` line is read as targeted with a warning — unless it
    # names a full suite on the same line (A10's patterns), which stays a refusal. 11-20: 791 / 792's
    # "targeted (one file)" refused the brief and paused the queue for a label.
    if text.lower().startswith("targeted") and not any(p.search(text) for p in _A10_SUITES):
        return "targeted", "%s — ⚠️ A9 read as `targeted (D-S7CORE30-05)`; write that exact text" % line
    return None, "'%s' is neither that nor `full — <D-S7COREnn-nn>`" % line


def find_full_suite_instructions(filepath: Path) -> list[str]:
    """A10. 'line N: <text>' for every line that instructs a suite the gate runs — `npm test` with no
    ` -- <path or pattern>`, `sit:gate`, a merge-base baseline, `pytest` with no path (A10_BARE_PYTEST) —
    and does not also negate it. Applied to a `targeted` brief only."""
    hits: list[str] = []
    for n, raw in enumerate(_read(filepath).splitlines(), 1):
        if not (any(p.search(raw) for p in _A10_SUITES) or (A10_BARE_PYTEST and _bare_pytest(raw))):
            continue
        if _A10_NEGATION.search(raw):
            continue          # "**Do NOT run the full `npm test`** …" — the gates paragraph
        hits.append("line %d: %s" % (n, raw.strip()[:160]))
    return hits


# ── A1: the Kanban row ───────────────────────────────────────────────────────
_KANBAN_HEADER = re.compile(r'^##\s*Kanban:\s*(?P<family>\S+)\s+row\s+(?P<row>[A-Za-z]*\d+)\b', re.MULTILINE)
_KANBAN_HEADER_ANY = re.compile(r'^##\s*Kanban:\s*(?P<text>.*?)\s*$', re.MULTILINE)
_MD = re.compile(r'[*`]')


def _config_value(key: str):
    """One top-level key of config/repos.yaml, or None. Read per call: tests patch REPOS_CONFIG."""
    try:
        return (yaml.safe_load(REPOS_CONFIG.read_text(encoding="utf-8")) or {}).get(key)
    except Exception:
        return None


def kanban_dir() -> Path:
    """`kanban_dir` in config/repos.yaml, else KANBAN_DIR_DEFAULT."""
    named = _config_value("kanban_dir")
    return Path(named) if named else KANBAN_DIR_DEFAULT


def kanban_families() -> tuple:
    """[ORCH-LANE-1] O4: `kanban_families` in config/repos.yaml, else KANBAN_FAMILIES. A value that is not
    a non-empty list of family names (`X_Kanban`) is not guessed at: the default stands, and a family it
    does not name is refused as before."""
    named = _config_value("kanban_families")
    if (isinstance(named, list) and named
            and all(isinstance(f, str) and _FAMILY_NAME.fullmatch(f) for f in named)):
        return tuple(named)
    return KANBAN_FAMILIES


def parse_kanban_header(filepath: Path) -> Optional[tuple[str, str]]:
    """(family, row) from the brief's '## Kanban: <family> row <N>' line; None when there is none."""
    m = _KANBAN_HEADER.search(_read(filepath)[:_HEADER_CHARS])
    return (m.group("family"), m.group("row")) if m else None


def _cells(line: str) -> list[str]:
    """A table row's cells. [KANBAN-WRITE-ESCAPE-1] an escaped backslash-pipe (kanban_write.py) stays inside its cell."""
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def kanban_states(text: str, row: str) -> list[str]:
    """The State cell of every table row whose first cell is `row`, markdown stripped. A table's
    State column is its first header cell naming `state` ("State", "Runtime state", "State at EOS");
    a table with none is not a Kanban table and is not read."""
    states, table = [], []
    for line in text.splitlines() + [""]:
        if line.lstrip().startswith("|"):
            table.append(line)
            continue
        if len(table) >= 2:
            head = [_MD.sub("", c).lower() for c in _cells(table[0])]
            col = next((i for i, h in enumerate(head) if re.search(r"\bstate\b", h)), None)
            for body in table[2:] if col is not None else []:
                cells = [_MD.sub("", c).strip() for c in _cells(body)]
                if cells and cells[0] == row and col < len(cells):
                    states.append(cells[col])
        table = []
    return states


def _state_word(state: str) -> str:
    """What a non-READY State cell says, in one word where it has one: a done token, else its
    first capitalised status word (BACKLOG, LIVE, RETIRED, DONE, SUPERSEDED), else the cell itself, quoted
    (first 60 chars). [ORCH-PREFIRE-PARSE-HAZARDS-1] never READY: a cell whose first such word is READY
    ('superseded — was READY') is quoted."""
    done = [t for t in KANBAN_DONE if re.search(rf"\b{t}\b", state)]
    if done:
        return done[0]
    word = re.search(r"\b[A-Z][A-Z_-]{2,}\b", state)
    if word and word.group(0) != KANBAN_READY:
        return word.group(0)
    return "'%s'" % state[:60] if state else "empty"


# [BOARD-READ-RETRY-1] (S7-CORE-92 Lane OE6; route 000000mb1 refused 2026-12-21 20:24:00 "no SCP_Kanban_v*.md in …"
# while kanban_write.py moved v0-2559 to Old/ after writing v0-2560). A board that is absent from an existing canon folder,
# or cannot be read, is read again after each of BOARD_READ_WAITS_S; still so ⇒ the same refusal, word for word. A board
# that was read is judged at once: a row missing or not READY never waits. PREFIRE_BOARD_RETRY=off: one read.
BOARD_RETRY_ENV = "PREFIRE_BOARD_RETRY"
BOARD_READ_WAITS_S = (0.5, 1.5, 3.0)


def _read_board_once(canon: Path, family: str) -> tuple:
    newest = disk_family(canon, re.escape(family), family).newest
    if newest is None:
        return None, None
    try:
        return newest, (canon / newest[1]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return newest, None


def read_board(canon: Path, family: str) -> tuple:
    """(newest (version, filename) or None, its text or None) of the family's board in `canon`."""
    newest, text = _read_board_once(canon, family)
    if text is not None or os.environ.get(BOARD_RETRY_ENV, "").strip().lower() == "off" or not canon.is_dir():
        return newest, text
    for n, wait in enumerate(BOARD_READ_WAITS_S, 1):
        print("  · A1: %s — read again in %g s (%d of %d; BOARD-READ-RETRY-1)"
              % ("%s could not be read" % newest[1] if newest else "no %s board listed" % family, wait, n,
                 len(BOARD_READ_WAITS_S)), file=sys.stderr)
        time.sleep(wait)
        newest, text = _read_board_once(canon, family)
        if text is not None:
            break
    return newest, text


def check_kanban(filepath: Path) -> tuple[Optional[str], str]:
    """A1. (failure line, "") or (None, the row it passed on). Never a silent pass: no header, no
    file, no row ⇒ a failure that says which."""
    header = parse_kanban_header(filepath)
    families = kanban_families()
    if header is None:
        named = _KANBAN_HEADER_ANY.search(_read(filepath)[:_HEADER_CHARS])
        if named:
            return (f"A1 KANBAN — '## Kanban: {named.group('text')}' names no Kanban row "
                    f"('<{'|'.join(families)}> row <N>'), not READY"), ""
        return (f"A1 KANBAN — no '## Kanban: <{'|'.join(families)}> row <N>' header; a brief "
                f"fires only from a READY Kanban row"), ""
    family, row = header
    if family not in families:
        return (f"A1 KANBAN — '## Kanban: {family} row {row}' names no Kanban family "
                f"({' or '.join(families)}), not READY"), ""
    canon = kanban_dir()
    newest, text = read_board(canon, family)
    if text is None:
        where = f"{newest[1]} unreadable in {canon}" if newest else f"no {family}_v*.md in {canon}"
        return f"A1 KANBAN — {family} row {row} is unreadable ({where}), not READY", ""
    states = kanban_states(text, row)
    if not states:
        return f"A1 KANBAN — {family} row {row} is missing from {newest[1]}, not READY", ""
    for state in states:
        if not _READY_FIRST.match(state) or any(re.search(rf"\b{t}\b", state) for t in KANBAN_DONE):
            return f"A1 KANBAN — {family} row {row} is {_state_word(state)}, not READY", ""
    return None, f"{family} row {row} READY ({newest[1]})"


# ── KROWS: every row a bundle's '## Kanban:' line names is read, and READY (KANBAN-LINE-EVERY-ROW-1) ──────────────
# [KANBAN-LINE-EVERY-ROW-1] (S7-CORE-83 Lane B 2026-12-13; RA-3: only adds a check). DRY-FLOOR-2's line "row 1593 … also
# carries rows 1594 PREFIRE-…, 1595 PREFIRE-…, 1596 PREFIRE-…" was read as 1593, 1594: the daemon's auto-close
# (queue_daemon.kanban_rows_of) and kanban_rows above read only the number right after "row(s)", so the merged route
# closed two of its four rows and 1595 / 1596 stayed READY (closed by hand, SCP_Kanban_v0-2122); A1 judges only the
# first row. At enqueue: (i) a 3–5 digit number on the line that kanban_rows does not read is refused — write `row N`
# before each; (ii) every other row it reads, except one written "backlog row N", must be READY on the board, as A1
# asks of the first. PREFIRE_KANBAN_ROWS=off skips it.
KROWS_ENV = "PREFIRE_KANBAN_ROWS"
KROWS_RULE = "KANBAN-LINE-EVERY-ROW-1"
_KROWS_NUM = re.compile(r"(?<![\w.:/-])(\d{3,5})(?![\w:/-]|\.\d)")
_KROWS_BACKLOG = re.compile(r"\bbacklog\s+rows?\s+(\d{3,5})\b")


def kanban_line_problems(filepath: Path) -> list[str]:
    """KROWS lines for the brief's '## Kanban:' line at enqueue; [] when clean, off, or there is no line (A1 says so)."""
    if os.environ.get(KROWS_ENV, "").strip().lower() == "off":
        return []
    m = _KANBAN_ROWS_LINE.search(_read(filepath)[:_HEADER_CHARS])
    if not m:
        return []
    line = m.group("text")
    read = kanban_rows(filepath)
    out: list[str] = []
    missed = kanban_line_unread(line)                                    # [KANBAN-LINE-ROW-LIST-1] the one reader
    if missed:
        out.append("KROWS ❌ %s — '## Kanban:' names %s, but the daemon's auto-close and prefire read only %s (`row N` "
                   "and the comma / 'and' list after it): write `row N` before each, e.g. 'row 1593 … row 1594 …', and "
                   "`backlog row N` for a backlog row the bundle authors (%s=off skips it)"
                   % (KROWS_RULE, ", ".join(missed), ", ".join(read) or "no row", KROWS_ENV))
    header = parse_kanban_header(filepath)
    if header is None:
        return out
    family, first = header
    backlog = set(_KROWS_BACKLOG.findall(line))
    others = [r for r in read if r != first and r not in backlog]
    if not others:
        return out
    canon = kanban_dir()
    newest, text = read_board(canon, family) if family in kanban_families() else (None, None)
    if text is None:
        return out + ["KROWS ❌ %s — %s rows %s: the board is unreadable, not READY" % (KROWS_RULE, family,
                                                                                    ", ".join(others))]
    for r in others:
        states = kanban_states(text, r)
        if not states:
            out.append("KROWS ❌ %s — %s row %s is missing from %s, not READY" % (KROWS_RULE, family, r, newest[1]))
            continue
        for state in states:
            if not _READY_FIRST.match(state) or any(re.search(rf"\b{t}\b", state) for t in KANBAN_DONE):
                out.append("KROWS ❌ %s — %s row %s is %s, not READY (every row a bundle names is minted READY first, "
                           "rule #10)" % (KROWS_RULE, family, r, _state_word(state)))
                break
    return out


# ── A11: the routes a brief depends on ───────────────────────────────────────
# [ORCH-DEPENDS-ON-1] PDLC v0-34 F-289 · L-184: filename order is not dependency order — 309b ran on top of a
# STOPPED 309a. A brief that needs another route's code names it, and fires only once that route is on its repo's
# merge target. queue_daemon reads the same dependency_status to order the queue (D4).
QUEUE_DIR = Path(__file__).resolve().parent / "queue"      # where a dependency's brief is looked for; tests patch it
_DEPENDS_ON_LINE = re.compile(r'^##\s*Depends[- ]on\s*:(?P<text>.*)$', re.MULTILINE | re.IGNORECASE)
_DEPENDENCY = re.compile(r'(?P<stem>[A-Za-z0-9][A-Za-z0-9_-]*)(?:@(?P<repo>[A-Za-z0-9][A-Za-z0-9_-]*))?')
A11_GRAMMAR = "'## Depends-on: <brief-stem>[@<repo>][, …]' (a queue filename without .md)"
QUEUED = "queue/"
DEPENDS_PRODUCT_ENV = "ORCH_DEPENDS_PRODUCT"   # =off ⇒ merged is route_merged alone (a handback-only merge meets it)


@dataclass(frozen=True)
class Dependency:
    """One declared dependency, judged: the repo it must be merged on, whether it is, and where its brief sits."""
    stem: str
    target: str                  # '<repo>/<merge target>'
    merged: Optional[str]        # '<sha8> [<evidence>]' when its route is on the merge target, else None
    where: tuple = ()            # the trays holding <stem>.md, when not merged: 'queue/', 'queue/failed/', …
    # [ORCH-RELIABILITY-1] F3.2: the route IS on the merge target but is not met — `merged handback only (briefs/)`,
    # or what it brought cannot be read. Never queued: the queue will not merge that route again.
    landed_unmet: Optional[str] = None

    @property
    def queued(self) -> bool:
        """Still in queue/ itself — the queue may yet merge it."""
        return QUEUED in self.where and not self.landed_unmet

    def __str__(self) -> str:
        if self.landed_unmet:
            return f"{self.stem}: {self.landed_unmet} — not met on {self.target}"
        if self.merged:
            return f"{self.stem} merged on {self.target} ({self.merged})"
        where = " + ".join(self.where) or "nowhere — not in queue/, queue/failed/, queue/held/ or queue/done/"
        return f"{self.stem} (not merged on {self.target}; {where})"


def parse_depends_on(filepath: Path) -> tuple[list[tuple[str, Optional[str]]], Optional[str]]:
    """D1. ([(stem, repo or None)], None) from the brief's one '## Depends-on:' line, [] when it has none; ([], what
    is wrong) when one is there and cannot be read — no stem, an entry that is not `<stem>[@<repo>]` (markdown `*`
    and backticks stripped), the brief itself, more than one such line. Never a silent pass."""
    lines = [m.group(0).strip() for m in _DEPENDS_ON_LINE.finditer(_read(filepath)[:_HEADER_CHARS])]
    if not lines:
        return [], None
    if len(lines) > 1:
        return [], "%d '## Depends-on:' lines, exactly one: %s" % (len(lines), " | ".join(lines))
    entries = [e.strip() for e in _MD.sub("", lines[0].split(":", 1)[1]).split(",")]
    if entries == [""]:
        return [], "'%s' names no brief" % lines[0]
    out: list[tuple[str, Optional[str]]] = []
    for entry in entries:
        m = _DEPENDENCY.fullmatch(entry)
        if not m:
            return [], ("'%s' is not a brief stem[@repo]" % entry if entry else "an empty entry in '%s'" % lines[0])
        if m.group("stem") == filepath.stem:
            return [], "'%s' is this brief itself" % entry
        if (m.group("stem"), m.group("repo")) not in out:
            out.append((m.group("stem"), m.group("repo")))
    return out, None


def queue_repo(name: str) -> Optional[QueueRepo]:
    """A11: a repo name → what canon_assert.route_merged needs, from `repos:` in config/repos.yaml (the keys and
    defaults queue_daemon.repo_route reads); None when no such repo is configured."""
    repos = _config_value("repos")
    r = repos.get(name) if isinstance(repos, dict) else None
    if not isinstance(r, dict) or not r.get("project_dir"):
        return None
    return QueueRepo(name=name, path=Path(r["project_dir"]), merge_target=r.get("merge_target", "main"),
                     branch_prefix=r.get("branch_prefix", "orch"))


def dependency_trays(queue_dir: Path, stem: str) -> tuple:
    """Where `<stem>.md` sits: 'queue/', 'queue/failed/', 'queue/held/<sub>/', 'queue/done/' — every one it is in."""
    name, queue_dir = f"{stem}.md", Path(queue_dir)
    found = [QUEUED] if (queue_dir / name).is_file() else []
    if (queue_dir / "failed" / name).is_file():
        found.append("queue/failed/")
    held = queue_dir / "held"
    if held.is_dir():
        found += ["queue/%s/" % p.parent.relative_to(queue_dir).as_posix()
                  for p in sorted(held.rglob(name)) if p.is_file()]
    if (queue_dir / "done" / name).is_file():
        found.append("queue/done/")
    return tuple(found)


_DEP_ROW = re.compile(r'^(?P<row>\d+)(?=[-_])')


def successor_stems(repo: QueueRepo, stem: str) -> list[str]:
    """[ORCH-DEPENDS-SUCCESSOR-1] (Kanban 956, L-538, D-S7CORE62-14) The r-successors of `stem` on `repo`: route
    branches `<prefix>-<row>r[<n>]-…` of the same row number (`000000906-x` → `000000906r-…`, `000000906r-3-recheck`,
    `0000000950r3-…`), as stems, oldest name first. A re-cut route lands under its successor's name, so a brief that
    depends on the original must not wait for a branch that will never merge. [] when the stem has no leading row
    number or git cannot list the branches. Never a different row: `906` never matches `9060r-…`."""
    m = _DEP_ROW.match(stem)
    if not m:
        return []
    row, pre = m.group("row"), f"{repo.branch_prefix}-"
    out = canon_assert.git(repo.path, "for-each-ref", "--format=%(refname:short)", f"refs/heads/{pre}{row}r*") or ""
    succ = re.compile(rf'^{re.escape(row)}r\d*[-_]')
    return sorted({b[len(pre):] for b in out.splitlines()
                   if b.startswith(pre) and succ.match(b[len(pre):]) and b[len(pre):] != stem})


def successor_queued(queue_dir: Path, stem: str) -> list[str]:
    """[ORCH-DEPENDS-SUCCESSOR-1] The r-successors of `stem` whose brief sits in queue/ itself (not a tray)."""
    m = _DEP_ROW.match(stem)
    if not m:
        return []
    succ = re.compile(rf'^{re.escape(m.group("row"))}r\d*[-_]')
    return sorted(p.stem for p in Path(queue_dir).glob("*.md") if succ.match(p.stem))


def dependency_status(filepath: Path, queue_dir: Path,
                      resolve: Callable[[str], Optional[QueueRepo]]) -> tuple[list[Dependency], Optional[str]]:
    """D3 / D4. Every dependency the brief declares, judged — or ([], why its line cannot be read). `resolve` maps a
    repo name to its QueueRepo (None: not configured): A11 passes queue_repo, the daemon its repo_route. Merged is
    canon_assert.route_merged's answer and nobody else's (A13). No line ⇒ ([], None), and nothing is asked."""
    declared, why = parse_depends_on(filepath)
    if why or not declared:
        return [], why
    own = queue_header(filepath).get("repo")
    judged: list[Dependency] = []
    for stem, named in declared:
        if not (named or own):
            return [], "'%s' names no repo and the brief has no `#!queue … repo=` — write %s@<repo>" % (stem, stem)
        repo = resolve(named or own)
        if repo is None:
            return [], "'%s' is looked for on repo '%s', which config/repos.yaml does not name" % (stem, named or own)
        why: list = []
        repos = _config_value("repos")
        cfg = repos.get(repo.name) if isinstance(repos, dict) and isinstance(repos.get(repo.name), dict) else {}
        if os.environ.get(DEPENDS_PRODUCT_ENV, "").strip().lower() == "off":
            landed = canon_assert.route_merged(repo, stem)
        else:   # [ORCH-RELIABILITY-1] F3.2: merged = merged product files, judged in canon_assert (A13)
            landed = canon_assert.route_landed_product(repo, stem, cfg.get("briefs_subdir") or "briefs", why)
        if not landed:
            # [ORCH-DEPENDS-SUCCESSOR-1] the route did not land under its own name: an r-successor that landed its
            # product meets it (a successor that landed handback-only does not; its why is not kept).
            for succ in successor_stems(repo, stem):
                if os.environ.get(DEPENDS_PRODUCT_ENV, "").strip().lower() == "off":
                    s_landed = canon_assert.route_merged(repo, succ)
                else:
                    s_landed = canon_assert.route_landed_product(repo, succ, cfg.get("briefs_subdir") or "briefs", [])
                if s_landed:
                    judged.append(Dependency(stem, f"{repo.name}/{repo.merge_target}",
                                             f"{s_landed[0][:8]} [{s_landed[2]}; as successor {succ}]"))
                    break
            else:
                s_landed = None
            if s_landed:
                continue
        where = () if landed else dependency_trays(queue_dir, stem)
        if not landed and QUEUED not in where:
            # [ORCH-DEPENDS-SUCCESSOR-1] a successor still in queue/ may yet land: wait for it, do not park.
            queued = [s for s in successor_queued(queue_dir, stem) if s != stem]
            if queued:
                where, why = where + (QUEUED, f"(successor {queued[0]} queued)"), []
        judged.append(Dependency(stem, f"{repo.name}/{repo.merge_target}",
                                 f"{landed[0][:8]} [{landed[2]}]" if landed else None,
                                 where, why[0] if why else None))
    return judged, None


# [A11-QUEUED-ENQUEUE-1] (BUNDLE-AS-ROUTE, L-756 / L-748; George 2026-12-09 19:18 ET "Yes to P1–P5"):
# the daemon already holds a brief whose dependency is still in queue/ and fires it only after that route merges (D4,
# _next_brief) — but A11 refused it at enqueue, so every chain needed a session waiter script (1e3a→1e3b idle 44 min,
# L-748). `prefire.py --enqueue <brief>` judges A11 as the daemon does: a dependency whose brief sits in queue/ itself is
# a wait, not a refusal. At the fire (no --enqueue) A11 is unchanged.
def a11_queued_waits(filepath: Path) -> list[Dependency]:
    """The declared dependencies not merged whose brief is still in queue/ itself (the daemon waits on those)."""
    deps, why = dependency_status(filepath, QUEUE_DIR, queue_repo)
    return [] if why else [d for d in deps if not d.merged and d.queued]


def a11_queued_note(filepath: Path, waits: list[Dependency]) -> list[str]:
    """The lines `--enqueue` prints for the waits: one ⏳ line, and a BUNDLE note when a wait is on the brief's own
    repo (an A11 chain of 1-brief routes on one repo is not a bundle — rule -18, L-756)."""
    if not waits:
        return []
    own = queue_header(filepath).get("repo")
    out = ["A11 ⏳ enqueued to wait: %s — the daemon fires this brief only after it merges (D4)"
           % "; ".join(map(str, waits))]
    if any(d.target.split("/", 1)[0] == own for d in waits):
        out.append("BUNDLE ⚠ an A11 chain of 1-brief routes on repo %s is not a bundle (rule -18, L-756): bundle them "
                   "into one route unless the order is a real merge dependency" % own)
    return out


def other_repo_hints(filepath: Path, unmet: list[Dependency]) -> dict[str, str]:
    """[PREFIRE-TRAPS-1] (c) stem → what to write, for each unmet dependency the brief names WITHOUT `@<repo>` (so it
    was looked for on the brief's own repo) whose route IS merged on another configured repo: "`<stem>` IS merged on
    <repo>/<target> (<sha8>) — a route on another repo is named `<stem>@<repo>`". A hint only: the dependency stays
    unmet until the line names the repo (one owner of where a route lives: the author's line, A13). {} when nothing
    applies; a repo that cannot be read gives no hint, never an error."""
    declared, why = parse_depends_on(filepath)
    if why or not unmet:
        return {}
    own = queue_header(filepath).get("repo")
    repos = _config_value("repos")
    names = [n for n in repos if n != own] if isinstance(repos, dict) else []
    out: dict[str, str] = {}
    for d in unmet:
        if d.landed_unmet or (d.stem, None) not in declared:
            continue
        for name in names:
            try:
                repo = queue_repo(name)
                landed = canon_assert.route_merged(repo, d.stem) if repo is not None else None
            except Exception:
                landed = None
            if landed:
                out[d.stem] = ("`%s` IS merged on %s/%s (%s) — a route on another repo is named `%s@%s`"
                               % (d.stem, repo.name, repo.merge_target, landed[0][:8], d.stem, repo.name))
                break
    return out


# ── OPX-1/-2/-3: the OpEx pre-checks ─────────────────────────────────────────
# [ORCH-OPEX-PREFIRE-1] D-S7CORE33-20 (Codex v2-57, George go 10-23 18:15): SCP adopts five OpEx controls as
# MANDATORY — absence must block something. OPX-1: the brief says how its change is seen, degrades, is turned
# off, what agent reach it grants and whether it touches PHI or a protected path (Toni_Brief_Authoring_Template_v1-2
# `## Operability & safety`). OPX-2: agent-runtime code changes under a cited Agent Policy. OPX-3: a
# never-autonomous path changes only on George's go. The path lists are data: prefire_opex_paths.json.
OPEX_PATHS = Path(__file__).resolve().parent / "prefire_opex_paths.json"     # tests patch it
OPEX_ENV = "PREFIRE_OPEX"                 # =off skips OPX-1/-2/-3, said on every fire
OPEX_FROM_ROW = 393                       # OPX-1: rows below were written before it — grandfathered
OPEX_LABELS = ("Telemetry", "Failure mode", "Rollback", "Agent permissions", "PHI")
AGENT_INVENTORY = "SCP_Agent_Inventory"   # <canon>/SCP_Agent_Inventory_v*.md, the newest
_OPEX_HEADING = re.compile(r'^##\s*Operability\s*(?:&|and)\s*safety\b', re.IGNORECASE)
_ALLOWED_HEADING = re.compile(r'^#{2,6}\s.*\bALLOWED\s+FILES\b', re.IGNORECASE)   # any depth ## … ######
# [PREFIRE-TRAPS-1] (a) a `## Key: value` header line whose value says "ALLOWED FILES" — "## Agent policy: none — no
# agent-runtime path in ALLOWED FILES", "## Predecessor: … 702's ALLOWED FILES" (280 such lines in 1,570 briefs) — is a
# header, never the section: it opened one, and whatever stood under it up to the next heading (a `> note` naming
# `.env`, say) was judged as the brief's ALLOWED paths by OPX-2/-3. The key is the text before the first `: `, and it
# never itself holds "ALLOWED FILES" ("## A2 · ALLOWED FILES (src/x.ts:12)" stays a section).
_HEADER_KEY_LINE = re.compile(r'^#{2,6}[ \t]+(?:(?!ALLOWED[ \t]+FILES)[^\n:]){1,60}:[ \t]', re.IGNORECASE)
_HEADING = re.compile(r'^(#{1,6})(?:\s|$)')
_SECTION_END = re.compile(r'^#{1,2}(?:\s|$)')
_FENCE = re.compile(r'^\s*(?:```|~~~)')
_BULLET = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s+')
_NONE = re.compile(r'^(?:none|n/a|n\.a\.?|na|not applicable)(?![\w/])', re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z0-9][\w'’/.-]*")
_NOT_EDITED = re.compile(r'\*{0,2}read[- ]only\*{0,2}\s*:|\*\*not\*\*', re.IGNORECASE)   # rest of the line names no edit
_PATH_WORD = re.compile(r'`(?P<span>[^`\n]+)`|(?P<word>[^\s`,;()\[\]]+)')   # a code span, or a bare word
_POLICY_ID = re.compile(r'(?<![A-Za-z0-9-])AP-[A-Z0-9]+(?:-[A-Z0-9]+)*')
_GEORGE_GO_LINE = re.compile(r'^##\s*George go\s*:(?P<text>.*)$', re.MULTILINE | re.IGNORECASE)   # empty text too
_GO_HEADERS = re.compile(r'^##\s*(?:Briefs|Spec reference)\s*:.*$', re.MULTILINE)
_GEORGE_GO = re.compile(r'George[^\n]{0,80}\b(go|GO|agreed|Agree)\b')
# [ORCH-PREFIRE-GO-TYPED-1] D-S7CORE50-27 "any non-go text reads as no go": what a go text may not carry outside George's
# quoted words and cited code spans, and the evidence it must carry somewhere.
GO_PLACEHOLDERS = ("OWED", "PENDING", "TBD", "TBC", "TODO", "AWAITING", "NOT YET", "TO BE ASKED", "TO ASK", "PLACEHOLDER")
GO_EMPTY_ALONE = ("?", "…", "...", "n/a", "none", "-")
GO_WORDS = ("go", "approve", "approved", "approves", "agree", "agreed", "agrees", "yes", "grant", "granted", "ok")
_GO_PLACEHOLDER = re.compile(r'\b(?:%s)\b' % "|".join(
    r"\s+".join(map(re.escape, w.split())) for w in sorted(GO_PLACEHOLDERS, key=len, reverse=True)), re.IGNORECASE)
_GO_TEMPLATE = re.compile(r'<[^<>\n]*>|\{[^{}\n]*\}')
# [GO-LINE-HOLD-1] (list row 136; George 2026-12-26 17:33 ET, D-S7CORE100-04 "refuse any build whose approval line says "hold""; S7-CORE-99
# Lane OR101, S7-CORE-102 Lane WV108; only adds a refusal): "HOLD — D-S7CORE93-14 …" passed as a go for its ruling id, and a build that
# touches no protected path was never asked at all. Now a hold in the approval line refuses every build. It says "hold" when HOLD, HELD
# or ON HOLD stands in capitals anywhere; or, in any letters, hold, held or on hold is the state of the line: at its head, or right after
# a dash, comma, full stop, bracket or the like (with now, but, put, is … between) and followed by the end, a mark, a number, or until,
# for, since, pending … A sentence about a hold is none ("A hold on Sign is added", "The hold is lifted", "a value on hold waits too"),
# nor is an id that carries the word (LAB-HOLD-1), nor what stands in quotes or code marks: George's own words and names.
_GO_HOLD = re.compile(
    r"(?<![\w-])(?:HOLD|HELD|HOLDING|ON[ -]HOLD)(?![\w-])"
    r"|(?i:(?:\A|[—–·,;:(.!|/]\s?|\s-\s)[\s*_]*(?:(?:now|currently|put|is|this is|this|but|still|and|to be|please|again)\s+)*"
    r"(?:on[ -]?hold|hold|held)\b(?=[\s*_]*(?:\Z|[—–·,;:.!?)|/-]|\d|(?:until|till|for|pending|because|since|while|awaiting|it|this)\b)))")
# [PREFIRE-ASK-NOT-GO-1] Kanban 1052, L-584, rule (p): an ask is not a go — "ASK OPX3-MN … Rec: go" passed 1050's prefire.
# Outside George's quoted words, code spans and ids, an ask word refuses a go text that carries no timed quote of George;
# a go that quotes George with a time ("… 12:38 "go on 690", in reply to Gemma's ask …") still passes.
GO_ASK_WORDS = ("ASK", "ASKED", "ASKING", "NOT GIVEN")
_GO_ASK = re.compile(r'\b(?:%s)\b' % "|".join(
    r"\s+".join(map(re.escape, w.split())) for w in sorted(GO_ASK_WORDS, key=len, reverse=True)), re.IGNORECASE)
# An upper-case hyphenated id (PREFIRE-ASK-NOT-GO-1, OPX3-MN, a date) names a thing; an ask word inside it is no ask.
_GO_ID = re.compile(r'(?<![\w-])[A-Z0-9]+(?:-[A-Z0-9]+)+(?![\w-])')
# [PREFIRE-ASK-NOT-GO-1] (b) George 2026-11-28 10:13 ET "yes on ra 1-8": on E1 the standing go (D-S7CORE57-01) covers
# OPX-3 paths and RULE #8 grants without a per-route go. A go line or grant line is a standing go when it says
# "E1 standing go", cites D-S7CORE57-01 or quotes the ruling. It never covers the never-list — real-patient data,
# Dr K's stack (:3002 / :8112, Practitioner/824403cc, her ~/scp-review/ worktrees), promotion out of E1 and
# irreversible steps (secrets, deploy / IaC: the protected '*' globs), the live member AccessPolicy apply — so a
# standing go naming one is refused (George's go by name), and an OPX-3 standing go must quote George with a time.
_E1_STANDING = re.compile(r'\bE1\s+standing\s+go\b|\bD-S7CORE57-01\b|"yes on ra 1-8"', re.IGNORECASE)
E1_STANDING_NEVER = ("scp-review/**", "*824403cc*", "*:3002*", "*:8112*", "*real-patient*", "*real_patient*",
                     "scripts/ensure-member-access-policy*")
_E1_NEVER_TEXT = re.compile(r':3002\b|:8112\b|824403cc|\breal[- ]patient', re.IGNORECASE)
_E1_STAMP = re.compile(r'George[^\n]{0,40}?(?:\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d[\dx]\b)')   # George + a date or a time
_GO_QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”')
_GO_SPAN = re.compile(r'`[^`\n]*`|"[^"\n]*"|“[^”\n]*”')        # a code span or a double-quoted span
_GO_RULING_ID = re.compile(r'\bD-[A-Z0-9]+(?:-\d+)+\b')
_GO_WORD = re.compile(r'\b(?:%s)\b' % "|".join(GO_WORDS), re.IGNORECASE)
_GO_TIME = re.compile(r'\b\d{1,2}:\d[\dx]\b')


@dataclass(frozen=True)
class OpexVerdict:
    """One of OPX-1/-2/-3 on one brief: `line` is what prefire prints ('OPX-1 ✅ …', 'OPX-1 ❌ …', 'OPX-2 ⚠ …',
    'OPX-1 — …')."""
    ok: bool
    line: str


def opex_off() -> bool:
    """PREFIRE_OPEX=off (any case) — the kill switch. Anything else, or unset, is on."""
    return os.environ.get(OPEX_ENV, "").strip().lower() == "off"


def _section(text: str, heading: re.Pattern, every: bool = False, fence: Optional[re.Pattern] = None
             ) -> Optional[list[str]]:
    """The lines under the first `##` heading `heading` matches (every one's, when `every`), up to the next `#`/`##`
    heading outside a code fence; None when there is no such heading. `fence` (default `_FENCE`) is what opens and
    closes a fence (r5: `rule8_grants` passes `_GRANT_FENCE`)."""
    fence = fence or _FENCE
    out: Optional[list[str]] = None
    inside = fenced = False
    for raw in text.splitlines():
        if fence.match(raw):
            fenced = not fenced
        elif not fenced and _SECTION_END.match(raw):
            inside = bool(heading.match(raw)) and (every or out is None)
            if inside:
                out = out if out is not None else []
            continue
        if inside:
            out.append(raw)
    return out


def _allowed_section(text: str) -> Optional[list[str]]:
    """[ORCH-PREFIRE-ALLOWED-H3-MISSED-1] The lines under every ALLOWED FILES heading at any depth (## … ######), each
    up to the next heading of its own depth or shallower outside a code fence — so a `##` section ends exactly where
    `_section` ends it, and a deeper heading inside one (an ALLOWED FILES one too) is part of it. Fence lines are
    content. None when there is no such heading."""
    out: Optional[list[str]] = None
    depth = 0                                      # the open section's heading depth; 0 = none open
    fenced = False
    for raw in text.splitlines():
        if _FENCE.match(raw):
            fenced = not fenced
        elif not fenced and _HEADING.match(raw):
            d = len(_HEADING.match(raw).group(1))
            if depth and d <= depth:
                depth = 0
            if not depth:
                if _ALLOWED_HEADING.match(raw) and not _HEADER_KEY_LINE.match(raw):
                    depth = d
                    out = out if out is not None else []
                continue
        if depth:
            out.append(raw)
    return out


def _kanban_row_number(filepath: Path) -> Optional[int]:
    header = parse_kanban_header(filepath)
    digits = re.search(r'\d+', header[1]) if header else None
    return int(digits.group(0)) if digits else None


def operability_answers(filepath: Path) -> Optional[dict[str, str]]:
    """{label: its answer} for each of OPEX_LABELS the `## Operability & safety` section has a `<label>…:` line for
    (markdown and the bullet stripped; a line that is not itself a label or a new bullet continues the answer above
    it); None when there is no such section. The first line for a label is its answer."""
    lines = _section(_read(filepath), _OPEX_HEADING)
    if lines is None:
        return None
    answers: dict[str, str] = {}
    current: Optional[str] = None
    for raw in lines:
        bullet = bool(_BULLET.match(raw))
        line = _MD.sub("", _BULLET.sub("", raw, count=1)).strip()
        label, colon, value = line.partition(":")
        named = next((l for l in OPEX_LABELS if colon and re.match(re.escape(l) + r"\b", label.strip(), re.I)), None)
        if named:
            current = named if named not in answers else None
            if current:
                answers[current] = value.strip()
        elif bullet or not line:
            current = None
        elif current:
            answers[current] = (answers[current] + " " + line).strip()
    return answers


# [PREFIRE-OPX1-BARE-LINE-1] (1312) a bare 'none' / 'n/a' answer is the recurring authoring miss (1299, 1302: "Telemetry:
# none new."): the refusal names the fix, not only the rule.
OPEX_NONE_FIX = (". FIX: write >= 3 words of reason after none/n/a on that line, e.g. 'Telemetry: none new — the "
                 "existing report already names each step' ('none new.' alone is one word, not a reason)")


def _answer_problem(answer: str) -> Optional[str]:
    """Why an Operability answer does not count, or None. Empty, or 'none'/'n/a' with fewer than three words after."""
    if not _WORD.search(answer):
        return "empty"
    lead = _NONE.match(answer)
    if lead and len(_WORD.findall(answer[lead.end():])) < 3:
        return "'%s' with no reason (≥ 3 words after it)" % answer.strip()[:60]
    return None


def check_operability(filepath: Path) -> OpexVerdict:
    """OPX-1. A brief whose Kanban row is ≥ OPEX_FROM_ROW carries `## Operability & safety` with a non-empty
    Telemetry: / Failure mode…: / Rollback…: / Agent permissions…: / PHI…: line, 'none'/'n/a' only with a reason.
    Rows below are grandfathered. No row: not judged here — A1 already refuses a brief that names none."""
    row = _kanban_row_number(filepath)
    if row is None:
        return OpexVerdict(True, "OPX-1 — not judged: no Kanban row number (A1 refuses the brief)")
    if row < OPEX_FROM_ROW:
        return OpexVerdict(True, "OPX-1 — grandfathered (row %d < %d)" % (row, OPEX_FROM_ROW))
    answers = operability_answers(filepath)
    if answers is None:
        wrong = "has no '## Operability & safety' section"
    else:
        missing = [l for l in OPEX_LABELS if l not in answers]
        bad = ["%s: %s" % (l, why) for l in OPEX_LABELS if l in answers for why in [_answer_problem(answers[l])] if why]
        wrong = "; ".join((["'## Operability & safety' has no %s line" % ", ".join(missing)] if missing else []) + bad)
        if not wrong:
            return OpexVerdict(True, "OPX-1 ✅ Operability & safety — Telemetry · Failure mode · Rollback · Agent "
                                     "permissions · PHI answered (row %d ≥ %d)" % (row, OPEX_FROM_ROW))
    bare = answers is not None and any(l in answers and _NONE.match(answers[l]) and _answer_problem(answers[l])
                                       for l in OPEX_LABELS)
    return OpexVerdict(False, "OPX-1 ❌ OPERABILITY — row %d ≥ %d (D-S7CORE33-20) and the brief %s. Five non-empty "
                              "lines are required — Telemetry: · Failure mode + degraded path: · Rollback / kill switch: · "
                              "Agent permissions (Rule of Two): · PHI & protected paths: — 'none' / 'n/a' only with a "
                              "reason" % (row, OPEX_FROM_ROW, wrong if answers is None else "is not complete: " + wrong)
                       + (OPEX_NONE_FIX if bare else ""))


def allowed_paths(filepath: Path) -> Optional[list[str]]:
    """Every path the brief's ALLOWED FILES section(s) name, in order, once each: each word of a `code span`, and each
    bare word with a '/' or a file extension. What a line says after 'Read only:' or '**Not**' is not an edit and is
    not read. A `:<line>` suffix is dropped. None when the brief has no ALLOWED FILES section. A section's heading may
    be at any depth, ## … ###### (_allowed_section, ORCH-PREFIRE-ALLOWED-H3-MISSED-1)."""
    lines = _allowed_section(_read(filepath))
    if lines is None:
        return None
    words: list[str] = []
    for raw in lines:
        cut = _NOT_EDITED.search(raw)
        for m in _PATH_WORD.finditer(raw[:cut.start()] if cut else raw):
            if m.group("span"):
                words += m.group("span").split()
            elif "/" in m.group("word") or re.search(r"\.[A-Za-z]\w{0,5}$", m.group("word").rstrip(".:")):
                words.append(m.group("word"))
    paths: list[str] = []
    for w in words:
        p = re.sub(r":\d+(?:[-–,]\d+)*$", "", w.strip("\"'“”‘’,;").rstrip(".:"))
        p = p[2:] if p.startswith("./") else p
        if p and p not in paths:
            paths.append(p)
    return paths


def _glob_rx(glob: str) -> re.Pattern:
    """A prefire_opex_paths.json glob as a case-insensitive regex (that file's `_about` says the grammar)."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("/**", i) and i + 3 == len(glob):
            out, i = out + "(?:/.*)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        else:
            out, i = out + {"*": "[^/]*", "?": "[^/]"}.get(glob[i], re.escape(glob[i])), i + 1
    return re.compile(out, re.IGNORECASE)


def path_matches(path: str, pattern: str) -> bool:
    """Does `path` (as ALLOWED FILES writes it) name `pattern`'s files? A pattern with no '/' matches any one name in
    the path; one with a '/' matches the path or a directory it sits under; a glob path also matches when it reaches
    into the pattern's tree (`src/**` names `src/lib/cds/**`)."""
    rx, parts = _glob_rx(pattern), [p for p in path.split("/") if p]
    if "/" not in pattern.strip("/"):
        return any(rx.fullmatch(p) for p in parts)
    if any(rx.fullmatch("/".join(parts[:n])) for n in range(len(parts), 0, -1)):
        return True
    if any(c in path for c in "*?"):
        sample = re.sub(r"\*\*/", "", re.sub(r"/\*\*$", "/x", pattern)).replace("**", "x").replace("*", "x").replace("?", "x")
        return bool(_glob_rx(path.strip("/")).fullmatch(sample.strip("/")))
    return False


def opex_paths(kind: str, repo: Optional[str]) -> list[str]:
    """The `kind` ('agent_runtime' | 'protected') globs of prefire_opex_paths.json that apply to `repo`: '*' and the
    repo's own; every repo's when `repo` is None. Raises ValueError naming what is wrong with the file — the caller
    fails closed."""
    try:
        data = json.loads(OPEX_PATHS.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError("%s unreadable (%s)" % (OPEX_PATHS.name, e)) from None
    lists = data.get(kind) if isinstance(data, dict) else None
    if not isinstance(lists, dict):
        raise ValueError("%s has no '%s' object" % (OPEX_PATHS.name, kind))
    lists = {k: v for k, v in lists.items() if not k.startswith("_")}
    if not all(isinstance(v, list) and all(isinstance(g, str) and g for g in v) for v in lists.values()):
        raise ValueError("%s '%s' is not lists of globs" % (OPEX_PATHS.name, kind))
    keys = ["*", repo] if repo else list(lists)
    return [g for k in keys for g in lists.get(k, [])]


def e1_standing_never(paths: list[str]) -> list[str]:
    """[PREFIRE-ASK-NOT-GO-1] (b) '<path> (<glob>)' for each path the E1 standing go never covers: the protected '*'
    globs (secrets, deploy, IaC) and E1_STANDING_NEVER. Raises ValueError as opex_paths does (the caller fails closed)."""
    return _named(paths, opex_paths("protected", "_e1-standing-never") + list(E1_STANDING_NEVER))


def _named(paths: list[str], globs: list[str]) -> list[str]:
    """'<path> (<glob>)' for each path that names one of `globs` — the first glob it names."""
    return ["%s (%s)" % (p, g) for p in paths for g in [next((g for g in globs if path_matches(p, g)), None)] if g]


def _list(items: list[str], n: int = 5) -> str:
    return ", ".join(items[:n]) + (" (+%d more)" % (len(items) - n) if len(items) > n else "")


def _bare_note(paths: list[str]) -> str:
    """OPX-2/-3's clean line says how many paths carried no directory: `negation.ts` is matched by its name only, so a
    directory pattern (`src/lib/clinical/**`) cannot see it."""
    bare = [p for p in paths if "/" not in p and re.search(r"\.[A-Za-z]\w{0,5}$", p)]
    return " (%d named without a directory — matched by file name only)" % len(bare) if bare else ""


def _unjudged(tag: str, filepath: Path, paths: Optional[list[str]]) -> Optional[OpexVerdict]:
    """OPX-2/-3 before their own question: no ALLOWED FILES section is a refusal from row OPEX_FROM_ROW on (they cannot
    read their input — fail closed), a note below it, and left to A1 when the brief names no row. None: go on."""
    if paths is None:
        row = _kanban_row_number(filepath)
        if row is not None and row < OPEX_FROM_ROW:
            return OpexVerdict(True, "%s — no ALLOWED FILES section, nothing to judge (row %d < %d)" % (tag, row, OPEX_FROM_ROW))
        if row is None:
            return OpexVerdict(True, "%s — not judged: no ALLOWED FILES section and no Kanban row number (A1 refuses "
                                     "the brief)" % tag)
        return OpexVerdict(False, "%s ❌ — the brief has no ALLOWED FILES section, so what it may touch cannot be judged "
                                  "(row %d ≥ %d; fails closed)" % (tag, row, OPEX_FROM_ROW))
    return None


_AGENT_POLICY_LINE = re.compile(r'^##\s*Agent polic(?:y|ies)\b[^:\n]*:.*$', re.MULTILINE)


def cited_policy_ids(filepath: Path) -> list[str]:
    """[ORCH-PREFIRE-PARSE-HAZARDS-1] (iii): the AP-… ids the brief cites as its own, in order, once each — those on
    every '## Agent policy:' / '## Agent policies:' / '## Agent policy (…):' line, then those in the Operability
    `Agent permissions` answer. An id named anywhere else (`## Not in this route:`, the body) is not a citation."""
    ids = [i for m in _AGENT_POLICY_LINE.finditer(_read(filepath)) for i in _POLICY_ID.findall(m.group(0))]
    ids += _POLICY_ID.findall((operability_answers(filepath) or {}).get("Agent permissions", ""))
    return list(dict.fromkeys(ids))


def check_agent_policy(filepath: Path, paths: Optional[list[str]]) -> OpexVerdict:
    """OPX-2. ALLOWED FILES naming an agent-runtime path ⇒ the brief cites an Agent Policy id (AP-…) that the
    newest SCP_Agent_Inventory_v*.md in the canon folder lists. No inventory file ⇒ a refusal (fail closed; OC-4,
    D-S7CORE51-20); the canon folder or the inventory unreadable ⇒ a refusal. A citation is what cited_policy_ids
    reads; a listed id the brief names only elsewhere is named in the refusal, not credited."""
    early = _unjudged("OPX-2", filepath, paths)
    if early:
        return early
    try:
        named = _named(paths, opex_paths("agent_runtime", queue_header(filepath).get("repo")))
    except ValueError as e:
        return OpexVerdict(False, "OPX-2 ❌ AGENT-POLICY — the agent-runtime path list cannot be read: %s (fails closed)" % e)
    if not named:
        return OpexVerdict(True, "OPX-2 ✅ no agent-runtime path in ALLOWED FILES" + _bare_note(paths))
    canon = kanban_dir()
    if not canon.is_dir():
        return OpexVerdict(False, "OPX-2 ❌ AGENT-POLICY — ALLOWED FILES name agent-runtime path(s) %s and the canon folder "
                                  "%s is unreadable, so no policy id can be checked (fails closed)" % (_list(named), canon))
    newest = disk_family(canon, re.escape(AGENT_INVENTORY), AGENT_INVENTORY).newest
    if newest is None:
        return OpexVerdict(False, "OPX-2 ❌ AGENT-POLICY — ALLOWED FILES name agent-runtime path(s) %s and there is no "
                                  "%s_v*.md in %s, so no policy id can be checked (fails closed; OC-4, D-S7CORE51-20)"
                                  % (_list(named), AGENT_INVENTORY, canon))
    try:
        listed = set(_POLICY_ID.findall((canon / newest[1]).read_text(encoding="utf-8", errors="replace")))
    except OSError as e:
        return OpexVerdict(False, "OPX-2 ❌ AGENT-POLICY — %s unreadable (%s), so no policy id can be checked (fails "
                                  "closed)" % (newest[1], e))
    cited = cited_policy_ids(filepath)
    good = [c for c in cited if c in listed]
    if good:
        return OpexVerdict(True, "OPX-2 ✅ agent-runtime path(s) %s under %s (%s)" % (_list(named), ", ".join(good), newest[1]))
    elsewhere = [i for i in dict.fromkeys(_POLICY_ID.findall(_read(filepath))) if i in listed and i not in cited]
    return OpexVerdict(False, "OPX-2 ❌ AGENT-POLICY — ALLOWED FILES name agent-runtime path(s) %s and the brief cites no "
                              "Agent Policy id that %s lists (%s)%s%s. Cite one, e.g. '## Agent policy: AP-…' "
                              "(D-S7CORE33-20)" % (_list(named), newest[1], ", ".join(sorted(listed)) or "none",
                                                         "; cited but not listed: %s" % ", ".join(cited) if cited else "",
                                                         "; named only outside '## Agent policy:' and Agent permissions "
                                                         "(not credited): %s" % ", ".join(elsewhere) if elsewhere else ""))


def _go_text_problem(text: str) -> Optional[str]:
    """[ORCH-PREFIRE-GO-TYPED-1] G-B3: None when `text` is a go — no placeholder or template marker outside its
    double-quoted spans (George's words) and code spans (cited paths), and a ruling id, a go word, or a time with a
    quoted span somewhere in it. Else why not: 'empty', "placeholder '<token>'", "template marker '<marker>'", or 'no
    ruling id, go word or timed quote'."""
    t = text.strip()
    if not t:
        return "empty"
    if t.lower() in GO_EMPTY_ALONE:
        return "placeholder '%s'" % t
    rest = _GO_SPAN.sub(" ", t)
    m = _GO_PLACEHOLDER.search(rest)
    if m:
        return "placeholder '%s'" % m.group(0)
    m = _GO_TEMPLATE.search(rest)
    if m:
        return "template marker '%s'" % m.group(0)
    held = _hold_said(text)                                             # [GO-LINE-HOLD-1]
    if held:
        return "it says '%s'" % held
    m = _GO_ASK.search(_GO_ID.sub(" ", rest))
    if m and not (_GO_TIME.search(t) and _GO_QUOTED.search(t)):
        return "placeholder '%s'" % m.group(0)
    if _GO_RULING_ID.search(t) or _GO_WORD.search(t) or (_GO_TIME.search(t) and _GO_QUOTED.search(t)):
        return None
    return "no ruling id, go word or timed quote"


def _go_clause(line: str, start: int, end: int) -> str:
    """G-B2: the fallback's judged span — from the George … go match at line[start:end] to the end of its clause: the
    first ';', '**' or '. ' after the match, outside a quoted or code span, else the line's end (')' ends nothing)."""
    closer, i = None, start
    while i < len(line):
        c = line[i]
        if closer:
            closer = None if c == closer else closer
        elif c in '`"“':
            closer = {"`": "`", '"': '"', "“": "”"}[c]
        elif i >= end and (c == ";" or line.startswith("**", i) or line.startswith(". ", i)):
            return line[start:i]
        i += 1
    return line[start:]


def _hold_said(text: str) -> Optional[str]:
    """[GO-LINE-HOLD-1] the word by which an approval line says that the build is held, or None."""
    rest = _GO_SPAN.sub(" ", text or "")
    m = _GO_HOLD.search(rest) or _GO_HOLD.search(_GO_ID.sub(" ", rest))
    return m.group(0).strip(" \t*_:;,.()·|/!–—-") if m else None


def go_line_hold(filepath: Path) -> Optional[tuple[str, str]]:
    """[GO-LINE-HOLD-1] (the approval line that says hold, the word), or None. Every '## George go:' line; when there is none, the clause of the
    '## Briefs:' / '## Spec reference:' line that is read as his go (_judge_george_go)."""
    text = _read(filepath)
    lines = [(m.group(0).strip(), m.group("text")) for m in _GEORGE_GO_LINE.finditer(text)]
    if not lines:
        for line in _GO_HEADERS.finditer(text):
            g = _GEORGE_GO.search(line.group(0))
            if g:
                span = _go_clause(line.group(0), g.start(), g.end())
                lines = [(span.strip(), span)]
                break
    return next(((line, word) for line, said in lines for word in [_hold_said(said)] if word), None)


def _judge_george_go(filepath: Path) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """(go_text, judged_text, why_not) — G-B2: every '## George go:' line decides when there is one (all must pass; the
    first that fails is named); else the first '## Briefs:' / '## Spec reference:' line George … go matches, judged on
    that clause. (None, None, None) when the brief has no go text at all."""
    text = _read(filepath)
    lines = list(_GEORGE_GO_LINE.finditer(text))
    if lines:
        for m in lines:
            why = _go_text_problem(m.group("text"))
            if why:
                return None, m.group(0).strip(), why
        return lines[0].group(0).strip(), lines[0].group(0).strip(), None
    for line in _GO_HEADERS.finditer(text):
        g = _GEORGE_GO.search(line.group(0))
        if g:
            span = _go_clause(line.group(0), g.start(), g.end())
            why = _go_text_problem(span)
            return (None if why else g.group(0)), span, why
    return None, None, None


def george_go_verdict(filepath: Path) -> tuple[Optional[str], Optional[str]]:
    """[ORCH-PREFIRE-GO-TYPED-1] OPX-3's one judge of a go text: (go_text, None) for a go; (None, why_not) for a go line
    (or George … go fallback clause) that is not one — a placeholder, empty, or no go evidence (D-S7CORE50-27: any
    non-go text reads as no go); (None, None) when the brief carries no go text at all."""
    go, _judged, why = _judge_george_go(filepath)
    return go, why


def george_go(filepath: Path) -> Optional[str]:
    """OPX-3: the brief's George go — a `## George go: …` line, else the first `## Briefs:` / `## Spec reference:` line
    matching George[^\\n]{0,80}\\b(go|GO|agreed|Agree)\\b — as the text that says it; None when there is none or when
    it is not a go (george_go_verdict)."""
    return george_go_verdict(filepath)[0]


def check_george_go(filepath: Path, paths: Optional[list[str]]) -> OpexVerdict:
    """OPX-3. ALLOWED FILES naming a never-autonomous path ⇒ the brief carries a George go. [GO-LINE-HOLD-1] Before that, whatever the
    paths: a brief whose approval line says hold is refused."""
    held = go_line_hold(filepath)
    if held:
        return OpexVerdict(False, "OPX-3 ❌ GO-LINE-HOLD — the approval line says '%s': '%s'; a build that is held does not go "
                                  "(D-S7CORE100-04). When it may go, the line says so without that word" % (held[1], held[0][:100]))
    early = _unjudged("OPX-3", filepath, paths)
    if early:
        return early
    try:
        named = _named(paths, opex_paths("protected", queue_header(filepath).get("repo")))
    except ValueError as e:
        return OpexVerdict(False, "OPX-3 ❌ NEVER-AUTONOMOUS — the protected path list cannot be read: %s (fails closed)" % e)
    if not named:
        return OpexVerdict(True, "OPX-3 ✅ no never-autonomous path in ALLOWED FILES" + _bare_note(paths))
    go, judged, why = _judge_george_go(filepath)
    if go:
        standing = [m.group("text") for m in _GEORGE_GO_LINE.finditer(_read(filepath)) if _E1_STANDING.search(m.group("text"))]
        if standing:                                    # [PREFIRE-ASK-NOT-GO-1] (b) the E1 standing go
            bare = [t for t in standing if not _E1_STAMP.search(t)]
            if bare:
                return OpexVerdict(False, "OPX-3 ❌ NEVER-AUTONOMOUS — ALLOWED FILES name protected path(s) %s and the E1 "
                                          "standing go line carries no George time stamp: '%s' (write George's date / time "
                                          "and words, e.g. 'George 2026-11-28 10:13 ET \"yes on ra 1-8\"')" % (_list(named), bare[0].strip()[:80]))
            try:
                never = e1_standing_never(paths or [])
            except ValueError as e:
                return OpexVerdict(False, "OPX-3 ❌ NEVER-AUTONOMOUS — the protected path list cannot be read: %s (fails "
                                          "closed)" % e)
            never += ["the go line names %s" % m.group(0) for t in standing for m in _E1_NEVER_TEXT.finditer(t)]
            if never:
                return OpexVerdict(False, "OPX-3 ❌ NEVER-AUTONOMOUS — the E1 standing go (D-S7CORE57-01) does not cover %s: "
                                          "real-patient data, Dr K's stack, promotion out of E1, secrets / deploy and the "
                                          "live member AccessPolicy apply need George's go by name" % _list(never))
        return OpexVerdict(True, "OPX-3 ✅ never-autonomous path(s) %s — George go: '%s'" % (_list(named), go[:100]))
    if why:
        return OpexVerdict(False, "OPX-3 ❌ NEVER-AUTONOMOUS — ALLOWED FILES name protected path(s) %s and the brief's "
                                  "George go is not a go: '%s' (%s) — any non-go text reads as no go (D-S7CORE50-27)"
                                  % (_list(named), judged[:80], why))
    return OpexVerdict(False, "OPX-3 ❌ NEVER-AUTONOMOUS — ALLOWED FILES name protected path(s) %s and the brief carries "
                              "no George go: a '## George go:' line, or a '## Briefs:' / '## Spec reference:' line saying "
                              "George … go / agreed (D-S7CORE33-20)" % _list(named))


def check_opex(filepath: Path) -> list[OpexVerdict]:
    """OPX-1, OPX-2, OPX-3 — [] when PREFIRE_OPEX=off (report() says so, loudly)."""
    if opex_off():
        return []
    paths = allowed_paths(filepath)
    return [check_operability(filepath), check_agent_policy(filepath, paths), check_george_go(filepath, paths)]


# ── DEPCHANGE: a George-approved exact dependency (ORCH-NPM-FROZEN-1 G-N3; OC-3, D-S7CORE51-18) ──────────────────
# Routes install only with `npm ci`; the executor's npm hook (executor/hooks/npm_frozen.py) allows `npm install` only
# for an entry this returns, handed over by fire_toni as TONI_DEP_CHANGES. This is the one owner of the grammar.
DEP_CHANGE_PKG = re.compile(r'(@[a-z0-9-~][a-z0-9-._~]*/)?[a-z0-9-~][a-z0-9-._~]*')
DEP_CHANGE_VERSION = re.compile(r'\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?')
DEP_CHANGE_KINDS = ("dev", "prod")
_DEP_CHANGE_LINE = re.compile(r'^##\s*Dependency change\s*:(?P<text>.*)$', re.IGNORECASE)
_DEP_CHANGE_SHAPE = re.compile(r'\s*(?P<spec>\S+)\s+\((?P<kind>[^()]*)\)\s*[—–-]+\s*(?P<go>George go\b.*)$')
_DEP_CHANGE_QUOTE = re.compile(r'"(?P<words>[^"\n]*)"(?P<after>.*)$')


def _dep_change_problem(text: str) -> tuple[Optional[dict], str, Optional[str]]:
    """One line's text after 'Dependency change:' → (entry, George's quoted words, None) or (None, '', why not)."""
    m = _DEP_CHANGE_SHAPE.match(text)
    if not m:
        return None, "", "not '<pkg>@<exact version> (dev|prod) — George go \"<George's words>\"'"
    spec, kind = m.group("spec"), m.group("kind").strip()
    at = spec.find("@", 1)
    if at < 0:
        return None, "", "no version in '%s'" % spec
    pkg, version = spec[:at], spec[at + 1:]
    if not DEP_CHANGE_PKG.fullmatch(pkg):
        return None, "", "'%s' is not an npm package name" % pkg
    if not DEP_CHANGE_VERSION.fullmatch(version):
        return None, "", "'%s' is not an exact version (no range, tag, URL or alias)" % version
    if kind not in DEP_CHANGE_KINDS:
        return None, "", "the kind is '%s', not dev or prod" % kind
    q = _DEP_CHANGE_QUOTE.search(m.group("go"))
    if not q or not q.group("words").strip():
        return None, "", "no George's words in quotes after 'George go'"
    why = _go_text_problem(q.group("words") + " " + q.group("after"))
    if why:
        return None, "", "the go is not a go: %s" % why
    return {"pkg": pkg, "version": version, "kind": kind}, q.group("words").strip(), None


def _dependency_lines(filepath: Path) -> tuple[list[tuple[dict, str]], list[str]]:
    good: list[tuple[dict, str]] = []
    problems: list[str] = []
    fenced = False
    for raw in _read(filepath).splitlines():
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        m = None if fenced else _DEP_CHANGE_LINE.match(raw)
        if not m:
            continue
        entry, quote, why = _dep_change_problem(m.group("text"))
        if entry and any(e["pkg"] == entry["pkg"] for e, _ in good):
            entry, why = None, "a second line for %s" % entry["pkg"]
        if why:
            shown = raw.strip()
            problems.append("DEPCHANGE ❌ — '%s' is not a George-approved exact dependency: %s (OC-3, D-S7CORE51-18)"
                            % (shown if len(shown) <= 80 else shown[:79] + "…", why))
        else:
            good.append((entry, quote))
    return good, problems


def dependency_changes(filepath: Path) -> tuple[list[dict], list[str]]:
    """[ORCH-NPM-FROZEN-1] G-N3: the brief's `## Dependency change:` lines as ([{"pkg", "version", "kind"}, …], the
    DEPCHANGE ❌ refusals). ([], []) for a brief with no such line or one that cannot be read. Lines inside a code fence
    are not read."""
    good, problems = _dependency_lines(filepath)
    return [e for e, _ in good], problems


# ── ISODEPS: a dependency route builds its own trees (PREFIRE-ISOLATED-DEPS-REQUIRED-1; BUG-S7CORE22-Y02) ─────────────
# Y02 (S7-CORE-22, Yorsie registry): a route worktree links the main checkout's node_modules (`_link_unit_deps`,
# UNIT_BASELINE_LINK_PATHS), so a route that changes a manifest or a lockfile would install into the tree the dev
# server runs from, and its gates would run on the main checkout's packages. 5aa1c54 (ORCH-PREFIRE-RUNTIME-1 D3) gave
# a route the opt-in — '## Isolated deps: true' builds its own trees (`npm ci`) — but nothing made a dependency route
# use it. This refuses one that does not: every path the brief's readable patch(es) touch (brief_patch_paths) and every
# path its ALLOWED FILES name (allowed_paths), whose file name is a manifest or lockfile below, in any repo or folder.
# The header is read the way orchestrator.parse_isolated_deps reads it (same pattern, first 6000 characters, '*' and
# '`' stripped, 'true' only). A brief that changes none of those files is not judged and prints nothing.
ISODEPS_ENV = "PREFIRE_ISODEPS"
ISODEPS_RULE = "PREFIRE-ISOLATED-DEPS-REQUIRED-1"
ISODEPS_FILES = ("package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock")
ISODEPS_WINDOW = 6000                           # orchestrator.parse_isolated_deps reads this much of the brief
_ISODEPS_HEADER = re.compile(r'^##[ \t]*Isolated deps:[ \t]*(.*?)[ \t]*$', re.MULTILINE)   # = orchestrator's


def isodeps_off() -> bool:
    return os.environ.get(ISODEPS_ENV, "").strip().lower() == "off"


def isolated_deps_declared(filepath: Path) -> bool:
    """True iff the brief's first ISODEPS_WINDOW characters hold '## Isolated deps: true' — what the orchestrator acts on."""
    m = _ISODEPS_HEADER.search(_read(filepath)[:ISODEPS_WINDOW])
    return bool(m) and re.sub(r"[*`]", "", m.group(1)).strip().lower() == "true"


def dependency_manifest_paths(filepath: Path) -> list[str]:
    """The manifest / lockfile paths the brief changes: from its readable patch(es) and its ALLOWED FILES, sorted."""
    paths = set(brief_patch_paths(filepath)) | set(allowed_paths(filepath) or [])
    return sorted(p for p in paths if p.rstrip("/").rsplit("/", 1)[-1] in ISODEPS_FILES)


def isodeps_problems(filepath: Path) -> list[str]:
    """ISODEPS. [] when off, when the brief changes no manifest or lockfile, or when it declares isolated deps."""
    if isodeps_off():
        return []
    changed = dependency_manifest_paths(filepath)
    if not changed or isolated_deps_declared(filepath):
        return []
    return ["ISODEPS ❌ %s — the brief changes %s, but its route worktree would link the main checkout's dependency "
            "trees (BUG-S7CORE22-Y02). FIX: add the header line '## Isolated deps: true' (within the brief's first %d "
            "characters) so the route and its unit baseline build their own"
            % (ISODEPS_RULE, ", ".join(changed), ISODEPS_WINDOW)]


# ── TESTGUARD: a removed or loosened assertion needs a re-pin GRANT (PREFIRE-TEST-GUARD-1; HX-3) ───────────────────────
# HX-3 (claude/harness-engineering-x-post-review-2026-12-13.md; the test-weakening guard): rule #8 says an existing
# assertion changes only under a named re-pin, but nothing read the patch's OWN test edits: PIN-GREP (PREFIRE-SYMBOL-
# PIN-GREP-1, dream DR-2) and GUARD / CALLS (PSC1) name tests the patch could reach and drop the files the patch itself
# edits (`hits - in_patch`); ISODEPS (ISD1) reads dependency manifests; APPLY's condition 2 grants test edits only on an
# '## Apply patch:' brief. Two S7-CORE-80…84 briefs said "no existing assertion is edited" while their patches removed
# one (00000rx1: tests/test_orch_resume_guard_1.py; 000000nw1: reported-already-taking-1.test.ts). This reads every
# readable patch the brief names (the one the executor applies verbatim) and, for each EXISTING test file (is_test_path;
# a new file cannot loosen what was not there), finds:
#   removed   an assertion line the patch removes and does not add back verbatim (a move / re-indent is not a removal):
#             expect( / expect. / a matcher line `.toX(` / `.not.toX(` / `.resolves.` / `.rejects.` / assert /
#             self.assertX( / pytest.raises( / .assert_x( — comment lines aside
#   widened   an added line holding a looser matcher (expect.anything / expect.any / objectContaining / arrayContaining /
#             stringContaining / stringMatching / toMatchObject / toBeDefined / toBeTruthy / toBeFalsy /
#             toHaveBeenCalled() / not.toBeNull / not.toBeUndefined) the file did not hold on a removed line, in a file
#             that also lost an assertion — the replacement of a stricter matcher (a new loose assertion alone is an
#             addition, not judged)
#   skipped   an added skip / only: it|test|describe .skip / .todo / .skipIf / .runIf / .only / .fails, xit / xtest /
#             xdescribe / fit / fdescribe / ftest, @pytest.mark.skip|skipif|xfail, pytest.skip(, @unittest.skip…,
#             self.skipTest( — one the patch also removed aside
#   deleted   the file's deletion (a rename's old path included)
# Each such file must be covered under '## RULE #8' by EITHER (a) a re-pin GRANT that rule8_grants counts (GRANT +
# `Granted: George …` — the E1 standing go words count, D-S7CORE57-01 — the file in a code span, by path, folder or
# name) OR (b) a declared re-pin line (testguard_declared): a line naming the file by repo path or file name that
# declares the re-pin — a re-pin word (GRANT / grant / re-pin / MOVE(D) / change / becomes / → / ->) no 'no / not …'
# negates, or a named re-pin id (K6-G1) — with no 'not affected', no 'unchanged / unedited / no assertion' right
# after the file's name and no not-yet word (ASKED / OPEN / PENDING … in capitals, 'not granted', 'grant pending').
# George 2026-12-14 20:09 ET "all recs": the 30 of 32 S7-CORE-80…84 refusals that declared their re-pin in another
# form ("MOVED", "Named grant K6-G1 (George …)", a GRANT without `Granted: George`, an `old → new` line) pass; the
# two silent loosenings (00000rx1, 000000nw1 — the file named nowhere under RULE #8) are still refused. Else one
# refusal per file. No readable patch: not judged.
TESTGUARD_ENV = "PREFIRE_TESTGUARD"
TESTGUARD_RULE = "PREFIRE-TEST-GUARD-1"
_TG_ASSERT = re.compile(r"\bexpect\s*[(.]|^\s*\.(?:not\.)?(?:resolves\.|rejects\.)?to[A-Z]\w*\s*\(|\bassert\b"
                        r"|\bself\.assert\w+\s*\(|\bpytest\.raises\s*\(|\.assert_\w+\s*\(")
_TG_SKIP = re.compile(r"\b(?:it|test|describe)\.(?:skip|todo|skipIf|runIf|only|fails)\b"
                      r"|\b(?:xit|xtest|xdescribe|fit|fdescribe|ftest)\s*\("
                      r"|@pytest\.mark\.(?:skip|skipif|xfail)\b|\bpytest\.skip\s*\(|@unittest\.skip|\bself\.skipTest\s*\(")
_TG_WIDE = re.compile(r"\bexpect\.(?:anything|any|objectContaining|arrayContaining|stringContaining|stringMatching)\s*\("
                      r"|\.toMatchObject\s*\(|\.toBeDefined\s*\(|\.toBeTruthy\s*\(|\.toBeFalsy\s*\("
                      r"|\.toHaveBeenCalled\s*\(\s*\)|\.not\.toBeNull\s*\(|\.not\.toBeUndefined\s*\(")
_TG_COMMENT = re.compile(r"^\s*(?://|#|\*|/\*)")
TESTGUARD_SHOWN = 90                            # characters of the first removed / added line quoted in a refusal


def testguard_off() -> bool:
    return os.environ.get(TESTGUARD_ENV, "").strip().lower() == "off"


def testguard_changes(text: str) -> dict:
    """{path: {"kind": added | deleted | modified, "minus": [removed lines], "plus": [added lines]}} of a git patch,
    each line stripped; a rename's old path is 'deleted'."""
    out: dict = {}
    cur = None
    for line in text.splitlines():
        m = _DIFF_GIT.match(line)
        if m:
            cur = out.setdefault(m.group(2), {"kind": "modified", "minus": [], "plus": []})
            continue
        if cur is None:
            continue
        if line.startswith("new file mode"):
            cur["kind"] = "added"
        elif line.startswith("deleted file mode"):
            cur["kind"] = "deleted"
        elif line.startswith("rename from "):
            out.setdefault(line[len("rename from "):].strip(), {"kind": "deleted", "minus": [], "plus": []})
        elif line.startswith(("--- ", "+++ ", "@@")):
            continue
        elif line.startswith("-"):
            cur["minus"].append(line[1:].strip())
        elif line.startswith("+"):
            cur["plus"].append(line[1:].strip())
    return out


def _tg_code(lines: list) -> list:
    return [l for l in lines if l and not _TG_COMMENT.match(l)]


def testguard_findings(filepath: Path) -> list[tuple]:
    """[(path, kind, removed, widened, skipped)] for every existing test file the brief's readable patch(es) delete,
    remove an assertion from, or skip / only; [] when none (or no readable patch). See the block comment."""
    out: list = []
    seen: set = set()
    for text in _pin_patch_texts(filepath):
        for path, c in sorted(testguard_changes(text).items()):
            if path in seen or c["kind"] == "added" or not is_test_path(path):
                continue
            plus, minus = _tg_code(c["plus"]), _tg_code(c["minus"])
            removed = [l for l in minus if l not in set(plus) and _TG_ASSERT.search(l)]
            skipped = [l for l in plus if l not in set(minus) and _TG_SKIP.search(l)]
            was_wide = {m.group(0) for l in minus for m in _TG_WIDE.finditer(l)}
            widened = [l for l in plus if removed and l not in set(minus)
                       and any(m.group(0) not in was_wide for m in _TG_WIDE.finditer(l))]
            if c["kind"] == "deleted" or removed or skipped:
                seen.add(path)
                out.append((path, c["kind"], removed, widened, skipped))
    return out


# cover (b), George 2026-12-14 20:09 ET "all recs": a re-pin the brief declares in its own words.
_TG_DECLARE = re.compile(r"\bgrant(?:ed|s)?\b|\bre-?pin(?:s|ned|ning)?\b|\bmove[sd]?\b|\bchang(?:e|es|ed|ing)\b"
                         r"|\bbecomes?\b|\bbecame\b|→|->", re.IGNORECASE)
_TG_GRANT_ID = re.compile(r"\b[A-Z][A-Z0-9]*-G\d+[a-z]?\b")       # DM1-G1, K6-G1, SR1-G2, VD-G3 …: a named re-pin
_TG_NEGATED = re.compile(r"\b(?:no|not|nothing|never|none|without)\b(?:\W+\w+){0,3}?\W*$", re.IGNORECASE)
_TG_NOT_YET = re.compile(r"\b(?:ASKED|OPEN|PENDING|TBD|OWED|REFUSED|DENIED)\b")   # capitals: 'Not asked in the visit' is a fixture
_TG_NOT_YET_I = re.compile(r"\bnot\s+granted\b|\b(?:grant|go|approval|re-?pin)\s+(?:is\s+|still\s+)?"
                           r"(?:asked|pending|owed|open|refused|denied|tbd)\b", re.IGNORECASE)
_TG_LEAD_DENY = re.compile(r"^[\s`*_:;,.()\[\]—–-]*(?:\d[\d,\-–]*[\s`*_:;,.()—–-]*)?(?:not\s+affected|unchanged|unedited|untouched"
                           r"|not\s+edited|ran\s+unedited|nothing\b|no\s+(?:assertion|pin|expect|change|edit)s?\b)",
                           re.IGNORECASE)


def _tg_names(path: str, raw: str) -> list:
    """Where `raw` names `path` by repo path or file name as a whole word (`other-thing-1.test.ts` does not name
    `thing-1.test.ts`; a `:<lines>` suffix is fine): the end offsets of each mention, [] when none."""
    ends = []
    for w in (path, posixpath.basename(path)):
        if w:
            ends += [m.end() for m in re.finditer(r"(?<![\w./-])" + re.escape(w) + r"(?![\w-]|\.\w)", raw)]
    return sorted(set(ends))


def _tg_declares(raw: str) -> bool:
    """A re-pin word that no 'no / not / nothing / never / none / without' (within 3 words before it) negates, or a
    named re-pin id (K6-G1). Read outside `code spans` (a quoted `no fact` → … is not a negation, nor its words a
    declaration); the id anywhere."""
    if _TG_GRANT_ID.search(raw):
        return True
    words = _SPAN.sub(" code ", raw)
    return any(not _TG_NEGATED.search(words[:m.start()]) for m in _TG_DECLARE.finditer(words))


def testguard_declared(path: str, filepath: Path) -> Optional[str]:
    """Cover (b): the first declared re-pin line under '## RULE #8' naming `path`; None when none. A line outside a
    code fence / HTML note / 4-space indent, not a `Searches:` line, that names the file by repo path or file name,
    declares a re-pin (_tg_declares), is not a 'not affected' line, does not say right after the file's name that it
    is unchanged / unedited / not affected / has no assertion change, and carries no not-yet word (ASKED / OPEN /
    PENDING / TBD / OWED / REFUSED / DENIED in capitals, 'not granted', 'grant pending' …). An E1-standing-go line never
    covers an e1_standing_never path (RA-2, as rule8_grants)."""
    text = _HTML_NOTE.sub(lambda m: "\n" * m.group(0).count("\n"), _read(filepath))
    fenced = False
    for raw in _section(text, _RULE8_HEADING, every=True, fence=_GRANT_FENCE) or []:
        if _GRANT_FENCE.match(raw):
            fenced = not fenced
            continue
        if fenced or _INDENTED.match(raw) or _SEARCH_LINE.match(raw):
            continue
        ends = _tg_names(path, raw)
        if not ends or _PIN_NOT_AFFECTED.search(raw):
            continue
        if any(_TG_LEAD_DENY.match(raw[e:]) for e in ends):
            continue
        words = _grant_words(raw)
        if _TG_NOT_YET.search(words) or _TG_NOT_YET_I.search(words) or not _tg_declares(raw):
            continue
        if _E1_STANDING.search(raw):                    # RA-2: the E1 standing go never covers a never-list path
            try:
                if e1_standing_never([path]):
                    continue
            except ValueError:
                continue
        return raw.strip()
    return None


def testguard_named(path: str, filepath: Path) -> bool:
    """A re-pin covers `path`: (a) one of rule8_grants' granted paths names it (path_matches: the path, a folder it
    sits in, or its file name), OR (b) a declared re-pin line under '## RULE #8' names it (testguard_declared).
    A 'not affected' line, a bare mention, an 'unchanged' line or a GRANT still ASKED / PENDING does not."""
    granted, _ = rule8_grants(filepath)
    if any(path_matches(path, g.rstrip("/")) for g in granted if g.rstrip("/")):
        return True
    return testguard_declared(path, filepath) is not None


def testguard_problems(filepath: Path) -> list[str]:
    """TESTGUARD. One 'TESTGUARD ❌ PREFIRE-TEST-GUARD-1 — …' line per existing test file the patch deletes, removes an
    assertion from, or skips / only-s, that no re-pin GRANT under '## RULE #8' covers; [] when off."""
    if testguard_off():
        return []
    out: list[str] = []
    for path, kind, removed, widened, skipped in testguard_findings(filepath):
        if testguard_named(path, filepath):
            continue
        what = []
        if kind == "deleted":
            what.append("deletes it")
        if removed:
            what.append("removes %d assertion line(s), first `%s`" % (len(removed), removed[0][:TESTGUARD_SHOWN]))
        if widened:
            what.append("widens a matcher, first `%s`" % widened[0][:TESTGUARD_SHOWN])
        if skipped:
            what.append("adds %d skip / only line(s), first `%s`" % (len(skipped), skipped[0][:TESTGUARD_SHOWN]))
        out.append("TESTGUARD ❌ %s — the patch %s in the existing test %s, and no re-pin under '## RULE #8' "
                   "declares it (HX-3: an undeclared loosening). FIX: keep the assertion, or declare the re-pin under "
                   "'## RULE #8': '- `%s` — MOVED: <old> → <new>, <why>' or '- GRANT `%s` — <what moves and why>. "
                   "Granted: George <time> \"<words>\"' (the E1 standing go words count, D-S7CORE57-01; weakening a "
                   "privacy / access pin needs George by name, RA-2)" % (TESTGUARD_RULE, "; ".join(what), path, path, path))
    return out


# ── DRY / VERIFY / INPUTS: the author's run, pasted (ORCH-PREFIRE-DRYRUN-GATE-1, Kanban 727) ─────────────────────
# D-S7CORE54-63 (3), SD-6(a) "now, not after T1" (George 2026-11-16 17:52). RETRO-reruns-2026-11-10-to-15 §6 fixes 1, 6
# and 7: 16 of 25 re-runs were brief errors a run before READY would have found; a verifier that only read wrote
# "holds" for a test that went red (675r); a named backup was never made (664r) and a sha256 had 63 hex (L-404).
# DRY      — a brief whose Kanban row reads READY (A1 passed), and every brief `queue_daemon.py enqueue` copies, has a
#            '## DRY RUN (pasted)' block (Toni template v1-5) outside a code fence, holding at least one run result
#            (an exit code or a count), no unfilled template placeholder, and no NOT READY (one under a condition —
#            "without G-1 → NOT READY" — is the verifier's to judge).
# VERIFY   — a '## Verify report: <path>[, <path>]' header line names the verifier's report(s); each exists, and a
#            report that says a test holds / is unchanged / keep-green / green has a run result in that claim's
#            paragraph, and one that claims any run holds at least one command + exit/count line. Also the CLI:
#            `python3 prefire.py --verify-report <file>…`.
# INPUTS   — every `~/_eos/…` input path the brief names exists (code fences, <!-- --> notes, placeholders, globs and
#            a path called an output aside); a sha256 that looks whole is 64 hex, and matches the file named before it.
# ON when config/repos.yaml says `prefire_dryrun: required` (top level) — the live config does, and
# tests/test_prefire_dryrun_gate.py pins that it does; a config without the key (every scratch config the guard tests
# build) judges as before. PREFIRE_DRYRUN=off skips all three and says so on every fire, like PREFIRE_OPEX.
DRYRUN_ENV = "PREFIRE_DRYRUN"
DRYRUN_CONFIG_KEY = "prefire_dryrun"
DRYRUN_REQUIRED = "required"
DRYRUN_RULING = "Toni template v1-5, D-S7CORE54-63 (3), SD-6(a)"
_DRY_HEADING = re.compile(r'^##[ \t]+DRY RUN \(pasted\)[ \t]*$')
_SECTION_END = re.compile(r'^#{1,2}[ \t]')              # the block runs to the next # or ## heading
# A run result: an exit code, or a count of what ran ("831 passed", "62 red", "2 files").
_RESULT = re.compile(r'\bexit(?:[ _]?code)?[ \t:=]*-?\d+\b'
                     r'|\b\d+\s+(?:passed|failed|failures?|skipped|errors?|tests?|files?|cases?|red|green|hits?)\b'
                     r'|(?<![\w/.-])\d+/\d+(?![\w/.-])',            # "224/224", "(19/19, 67/67)"
                     re.IGNORECASE)
# The v1-5 block's own placeholders, left as written.
_PLACEHOLDER = re.compile(r'<(?:repo|sha7|id|file sha256|n|f|t|x|s|u|path|files|file:line list|reason|cmd|list)>')
_NOT_READY = re.compile(r'\bNOT READY\b')
_VERIFY_LINE = re.compile(r'^##[ \t]*Verify report:[ \t]*(?P<text>.*?)[ \t]*$', re.MULTILINE)
# "named … as keep-green" is a label the template asks for, not an outcome claim
_CLAIM = re.compile(r'(?<!\bas )(?<![\w-])(?:holds|unchanged|keep-green|stays green|still green|green)\b', re.IGNORECASE)
_TEST_REF = re.compile(r'(?:[\w./-]+\.(?:test|spec)\.[cm]?[jt]sx?|\btest_\w+\.py|\btests?/[\w./-]+|\bsit/[\w./-]+)')
_RUN_CLAIM = re.compile(r'\b(?:ran|re-ran|reran|run in a copy|executed)\b', re.IGNORECASE)
_COMMAND = re.compile(r'\b(?:pytest|vitest|npx|npm|node|tsc|python3?|py_compile|git apply|bash|sh)\b')
_QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”')
_EOS_PATH = re.compile(r'(?:~|/home/[\w.-]+)/_eos/[^\s`\'"()\[\]|,;]+')
_SHA256 = re.compile(r'\bsha256\b[\s:`=]*(?:\(\w+\)[\s:`=]*)?(?P<hex>[0-9a-fA-F]{6,})(?![0-9a-fA-F])', re.IGNORECASE)
_PATH_GLOB = re.compile(r'[*?{}…<>]|\.\.\.')
_OUTPUT_WORD = re.compile(r'\b(?:outputs?|saves?|saved|saving|writes?|written|creates?|created)\b', re.IGNORECASE)
_OUTPUT_AFTER = re.compile(r'[`\'")\s]*(?:is|are)\b[^;·]*?\boutputs?\b', re.IGNORECASE)   # "… is an output"
_CONDITIONAL = re.compile(r'\b(?:without|unless|until|if|once|otherwise)\b', re.IGNORECASE)
_LINE_SUFFIX = re.compile(r':\d+(?:[-–]\d+)?$')


def dryrun_off() -> bool:
    """PREFIRE_DRYRUN=off (any case) — the kill switch. Anything else, or unset, is on."""
    return os.environ.get(DRYRUN_ENV, "").strip().lower() == "off"


def dryrun_on(config: Optional[Path] = None) -> bool:
    """DRY / VERIFY / INPUTS judge: `prefire_dryrun: required` in config/repos.yaml (or `config`, the caller's own copy
    of it — queue_daemon passes its REPOS_CONFIG), and no PREFIRE_DRYRUN=off."""
    if dryrun_off():
        return False
    if config is None:
        value = _config_value(DRYRUN_CONFIG_KEY)
    else:
        try:
            value = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get(DRYRUN_CONFIG_KEY)
        except Exception:
            value = None
    return str(value or "").strip().lower() == DRYRUN_REQUIRED


def _unfenced(text: str):
    """(line number, line) for every line outside a ``` / ~~~ fence; fence lines themselves are not given."""
    fenced = False
    for n, raw in enumerate(text.splitlines(), 1):
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        if not fenced:
            yield n, raw


def dry_run_blocks(text: str) -> list[list[tuple[int, str]]]:
    """Every '## DRY RUN (pasted)' block outside a code fence: its lines, (number, text), heading excluded."""
    blocks: list[list[tuple[int, str]]] = []
    cur: Optional[list[tuple[int, str]]] = None
    for n, raw in _unfenced(text):
        if _DRY_HEADING.match(raw):
            cur = []
            blocks.append(cur)
            continue
        if cur is not None and _SECTION_END.match(raw):
            cur = None
        if cur is not None:
            cur.append((n, raw))
    return blocks


def _dry_fenced(text: str) -> tuple[list[int], list[int]]:
    """[PREFIRE-TRAPS-1] (b) What a fence hides from DRY: (line numbers of a '## DRY RUN (pasted)' heading inside a
    ``` / ~~~ fence, line numbers of run-result lines inside a fence within a DRY RUN block that is outside one). Fenced
    text stays data — it is never read as the pasted run; these numbers only say where it is."""
    headings: list[int] = []
    results: list[int] = []
    inside = fenced = False
    for n, raw in enumerate(text.splitlines(), 1):
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        if fenced:
            if _DRY_HEADING.match(raw):
                headings.append(n)
            elif inside and _RESULT.search(raw) and not _PLACEHOLDER.search(raw):
                results.append(n)
            continue
        if _DRY_HEADING.match(raw):
            inside = True
        elif inside and _SECTION_END.match(raw):
            inside = False
    return headings, results


def _lines_said(numbers: list[int]) -> str:
    return ", ".join(map(str, numbers[:5])) + (" (+%d more)" % (len(numbers) - 5) if len(numbers) > 5 else "")


def dry_run_problems(filepath: Path) -> list[str]:
    """DRY. [] when the brief has a '## DRY RUN (pasted)' block that holds a run result, no unfilled v1-5 placeholder
    and no unconditional NOT READY; else one 'DRY ❌ …' refusal per fault. A refusal says where a fence hid the
    heading or the results ([PREFIRE-TRAPS-1] (b)); fenced lines are still never read as the run."""
    text = _read(filepath)
    blocks = dry_run_blocks(text)
    fenced_headings, fenced_results = _dry_fenced(text)
    if not blocks:
        where = ("; line %s holds the heading inside a ``` / ~~~ code fence (the template shows the block in one) — "
                 "remove the fence lines around the block: prefire reads only lines outside a fence"
                 % _lines_said(fenced_headings)) if fenced_headings else ""
        return ["DRY ❌ DRY RUN — no '## DRY RUN (pasted)' block outside a code fence: a brief is not READY, and is not "
                "enqueued, without the author's pasted run (%s)%s" % (DRYRUN_RULING, where)]
    lines = [l for b in blocks for l in b]
    out: list[str] = []
    holes = ["line %d: %s" % (n, l.strip()[:100]) for n, l in lines if _PLACEHOLDER.search(l)]
    if holes:
        out.append("DRY ❌ DRY RUN — template placeholder(s) left unfilled: %s" % " | ".join(holes[:3]))
    results = [n for n, l in lines if _RESULT.search(l) and not _PLACEHOLDER.search(l)]
    if not results:
        where = ("; line(s) %s give results inside a ``` / ~~~ code fence, which prefire does not read — paste them "
                 "as plain lines, outside any fence" % _lines_said(fenced_results)) if fenced_results else ""
        out.append("DRY ❌ DRY RUN — the block holds no run result: no line gives an exit code or a count "
                   "(a reading of the code is not a result — %s)%s" % (DRYRUN_RULING, where))
    stop = ["line %d: %s" % (n, l.strip()[:100]) for n, l in lines
            if _NOT_READY.search(l) and not _CONDITIONAL.search(l)]   # "without G-1 → NOT READY" is a condition
    if stop:
        out.append("DRY ❌ DRY RUN — the block says NOT READY: %s" % " | ".join(stop[:3]))
    return out


def dry_run_summary(filepath: Path) -> str:
    """The pass line's detail: where the block is and how many result lines it holds."""
    blocks = dry_run_blocks(_read(filepath))
    lines = [l for b in blocks for l in b]
    first = lines[0][0] - 1 if lines else 0
    return "'## DRY RUN (pasted)' at line %d — %d run-result line(s)" % (
        first, sum(1 for _, l in lines if _RESULT.search(l)))


# ── LIVE: a T1 / journey / owner script route shows one live run on its target (SCRIPT-LIVE-PROBE-1) ─────────────
# [SCRIPT-LIVE-PROBE-1] (LESSONS L-746; George 2026-12-09 19:18 ET "Yes to P1–P5"): 1280's T1 steps
# 6–9 had never run as a script before they gated a rollback → 7 pilot rollbacks in 9 h 35 m and five fix routes. A
# brief whose ALLOWED FILES name a path its repo's `live_probe_paths` (config/repos.yaml) names carries a
# '## LIVE RUN (pasted)' block outside a code fence: a `Target:` line (where it ran) and at least one run-result line
# (DRY's own reading of a result). Judged beside DRY — PREFIRE_DRYRUN=off skips it too; PREFIRE_LIVE=off alone skips
# only it. A repo with no `live_probe_paths` is not judged; test files never count.
LIVE_ENV = "PREFIRE_LIVE"
LIVE_PATHS_KEY = "live_probe_paths"
LIVE_RULING = "SCRIPT-LIVE-PROBE-1, L-746, George 2026-12-09 19:18 ET"
_LIVE_HEADING = re.compile(r'^##[ \t]+LIVE RUN \(pasted\)[ \t]*$')
_LIVE_TARGET = re.compile(r'^\s*(?:[-*]\s*)?\**Target\**[ \t]*:\**[ \t]*\S', re.IGNORECASE)


def live_off() -> bool:
    """PREFIRE_LIVE=off (any case) — LIVE's own kill switch."""
    return os.environ.get(LIVE_ENV, "").strip().lower() == "off"


def live_probe_hits(filepath: Path) -> list[str]:
    """The ALLOWED paths of the brief that a `live_probe_paths` glob of its repo names (test files never); [] when the
    repo declares none, the brief names no repo or has no ALLOWED FILES list."""
    globs = _repo_entry(queue_header(filepath).get("repo")).get(LIVE_PATHS_KEY) or []
    globs = [globs] if isinstance(globs, str) else globs
    if not isinstance(globs, list):
        return []
    globs = [str(g).strip() for g in globs if isinstance(g, str) and g.strip()]
    return [p for p in (allowed_paths(filepath) or []) if not is_test_path(p) and any(path_matches(p, g) for g in globs)]


def live_run_blocks(text: str) -> list[list[tuple[int, str]]]:
    """Every '## LIVE RUN (pasted)' block outside a code fence: its lines, (number, text), heading excluded."""
    blocks: list[list[tuple[int, str]]] = []
    cur: Optional[list[tuple[int, str]]] = None
    for n, raw in _unfenced(text):
        if _LIVE_HEADING.match(raw):
            cur = []
            blocks.append(cur)
            continue
        if cur is not None and _SECTION_END.match(raw):
            cur = None
        if cur is not None:
            cur.append((n, raw))
    return blocks


def live_run_problems(filepath: Path) -> list[str]:
    """LIVE. [] when the brief changes no live-probe path, or its '## LIVE RUN (pasted)' block names a Target and holds
    a run result; else one 'LIVE ❌ …' refusal per fault."""
    if live_off():
        return []
    hits = live_probe_hits(filepath)
    if not hits:
        return []
    said = ", ".join(hits[:4]) + (" …" if len(hits) > 4 else "")
    lines = [l for b in live_run_blocks(_read(filepath)) for l in b]
    if not lines:
        return ["LIVE ❌ LIVE RUN — the brief changes %s (a `%s` path of its repo): a T1 / journey / owner script route "
                "shows one live run on its target before READY. Paste it under '## LIVE RUN (pasted)', outside a code "
                "fence: a `Target:` line and the run's result lines (%s)" % (said, LIVE_PATHS_KEY, LIVE_RULING)]
    out: list[str] = []
    if not any(_LIVE_TARGET.match(l) for _, l in lines):
        out.append("LIVE ❌ LIVE RUN — no `Target:` line: say where the live run ran (the pilot, :3004, :8103, the "
                   "owner's machine) for %s (%s)" % (said, LIVE_RULING))
    if not any(_RESULT.search(l) and not _PLACEHOLDER.search(l) for _, l in lines):
        out.append("LIVE ❌ LIVE RUN — the block holds no run result: no line gives an exit code or a count "
                   "(%s)" % LIVE_RULING)
    return out


def live_run_summary(filepath: Path) -> Optional[str]:
    """The pass line's detail, or None when LIVE does not apply to the brief."""
    if live_off():
        return None
    hits = live_probe_hits(filepath)
    if not hits:
        return None
    lines = [l for b in live_run_blocks(_read(filepath)) for l in b]
    target = next((l.split(":", 1)[1].strip(" *`") for _, l in lines if _LIVE_TARGET.match(l)), "?")
    return "'## LIVE RUN (pasted)' at line %d — target %s; %d run-result line(s); live-probe path(s) %s" % (
        lines[0][0] - 1 if lines else 0, target[:60], sum(1 for _, l in lines if _RESULT.search(l)),
        ", ".join(hits[:3]) + (" …" if len(hits) > 3 else ""))


# ── CLAIM: a metric route pastes the prior hand count; an "agrees" / "matches" claim pastes both numbers ──────────
# [LANE-CLAIM-VERIFY-1] (Kanban 1428; retro S7-CORE-78 fix 6, LESSONS L-764; George 2026-12-10 15:55 ET "G1-5 Aligned",
# G-1): 1379's opx5.py handback said "hand count agrees" — the script gave CFR 0/34 against the hand 2/31; merged
# 0ae961f before anyone compared, fix 1381. (a) A brief whose ALLOWED FILES name a path its repo's `metric_paths`
# (config/repos.yaml) names carries a '## HAND COUNT (pasted)' block outside a code fence: a `Source:` line (the prior
# EOS hand count it is held to) and at least one line naming the hand count with two numbers on it (the script's and
# the hand's). (b) In that block and in every '## DRY RUN (pasted)' block of such a brief, a line that says agrees /
# matches / reconciles / same as carries at least two numbers. Judged beside DRY — PREFIRE_DRYRUN=off skips it too;
# PREFIRE_CLAIM=off alone skips only it. A repo with no `metric_paths` is not judged; test files never count.
CLAIM_ENV = "PREFIRE_CLAIM"
CLAIM_PATHS_KEY = "metric_paths"
CLAIM_RULING = "LANE-CLAIM-VERIFY-1, L-764, George 2026-12-10 15:55 ET G-1"
_HAND_HEADING = re.compile(r'^##[ \t]+HAND COUNT \(pasted\)[ \t]*$')
_HAND_SOURCE = re.compile(r'^\s*(?:[-*]\s*)?\**Source\**[ \t]*:\**[ \t]*\S', re.IGNORECASE)
_HAND_WORD = re.compile(r'\bhand\b', re.IGNORECASE)
_AGREE_CLAIM = re.compile(r'\b(?:agrees?|agreed|matches|matched|matching|reconciles|reconciled|same as|identical to)\b',
                          re.IGNORECASE)
_NUMBER = re.compile(r'(?<![\w.-])\d+(?:[.,:/]\d+)*%?(?![\w-])')     # not inside a sha, an id or S7-CORE-77


def claim_off() -> bool:
    """PREFIRE_CLAIM=off (any case) — CLAIM's own kill switch."""
    return os.environ.get(CLAIM_ENV, "").strip().lower() == "off"


def metric_path_hits(filepath: Path) -> list[str]:
    """The ALLOWED paths of the brief that a `metric_paths` glob of its repo names (test files never); [] when the repo
    declares none, the brief names no repo or has no ALLOWED FILES list."""
    globs = _repo_entry(queue_header(filepath).get("repo")).get(CLAIM_PATHS_KEY) or []
    globs = [globs] if isinstance(globs, str) else globs
    if not isinstance(globs, list):
        return []
    globs = [str(g).strip() for g in globs if isinstance(g, str) and g.strip()]
    return [p for p in (allowed_paths(filepath) or []) if not is_test_path(p) and any(path_matches(p, g) for g in globs)]


def _blocks(text: str, heading: re.Pattern) -> list[list[tuple[int, str]]]:
    """Every block under `heading` outside a code fence: its lines, (number, text), heading excluded."""
    blocks: list[list[tuple[int, str]]] = []
    cur: Optional[list[tuple[int, str]]] = None
    for n, raw in _unfenced(text):
        if heading.match(raw):
            cur = []
            blocks.append(cur)
            continue
        if cur is not None and _SECTION_END.match(raw):
            cur = None
        if cur is not None:
            cur.append((n, raw))
    return blocks


def numbers_on(line: str) -> list[str]:
    """The numbers a line states (counts, ratios such as 2/31, times such as 4:19:00, percentages); a hex sha or a
    word with digits in it is not a number."""
    return _NUMBER.findall(line)


def claim_problems(filepath: Path) -> list[str]:
    """CLAIM. [] when the brief changes no metric path, or its '## HAND COUNT (pasted)' block names a Source and the
    hand count with both numbers, and every agrees / matches line in it and in its DRY RUN carries two numbers; else
    one 'CLAIM ❌ …' refusal per fault."""
    if claim_off():
        return []
    hits = metric_path_hits(filepath)
    if not hits:
        return []
    said = ", ".join(hits[:4]) + (" …" if len(hits) > 4 else "")
    text = _read(filepath)
    hand = [l for b in _blocks(text, _HAND_HEADING) for l in b]
    if not hand:
        return ["CLAIM ❌ HAND COUNT — the brief changes %s (a `%s` path of its repo): a metric route pastes the prior "
                "EOS hand count it is held to under '## HAND COUNT (pasted)', outside a code fence: a `Source:` line "
                "and the script's and the hand's numbers side by side (%s)" % (said, CLAIM_PATHS_KEY, CLAIM_RULING)]
    out: list[str] = []
    if not any(_HAND_SOURCE.match(l) for _, l in hand):
        out.append("CLAIM ❌ HAND COUNT — no `Source:` line: name the prior EOS hand count (the retrospective or EOS "
                   "facts file) the script is held to for %s (%s)" % (said, CLAIM_RULING))
    if not any(_HAND_WORD.search(l) and len(numbers_on(l)) >= 2 for _, l in hand if not _HAND_SOURCE.match(l)):
        out.append("CLAIM ❌ HAND COUNT — no line names the hand count with two numbers on it (the script's and the "
                   "hand's, e.g. 'CFR script 2/31 · hand 2/31') (%s)" % CLAIM_RULING)
    dry = [l for b in dry_run_blocks(text) for l in b]
    for n, l in hand + dry:
        if _AGREE_CLAIM.search(l) and len(numbers_on(l)) < 2:
            out.append("CLAIM ❌ line %d says %r without both numbers: paste the two values it compares on the same "
                       "line (%s)" % (n, _AGREE_CLAIM.search(l).group(0), CLAIM_RULING))
    return out


def claim_summary(filepath: Path) -> Optional[str]:
    """The pass line's detail, or None when CLAIM does not apply to the brief."""
    if claim_off():
        return None
    hits = metric_path_hits(filepath)
    if not hits:
        return None
    hand = [l for b in _blocks(_read(filepath), _HAND_HEADING) for l in b]
    src = next((l.split(":", 1)[1].strip(" *`") for _, l in hand if _HAND_SOURCE.match(l)), "?")
    return "'## HAND COUNT (pasted)' at line %d — source %s; metric path(s) %s" % (
        hand[0][0] - 1 if hand else 0, src[:60], ", ".join(hits[:3]) + (" …" if len(hits) > 3 else ""))


def verify_report_problems(report: Path) -> list[str]:
    """VERIFY. [] when the verifier's report makes no test-outcome claim it did not run; else 'VERIFY ❌ …' lines.
    A claim — holds / unchanged / keep-green / green on a line that names a test file — needs a run result (exit code
    or count) in its own paragraph. A report that claims any run (or makes such a claim) needs at least one line
    with a command and a result. Words in quotes are a quotation, not a claim."""
    try:
        text = report.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return ["VERIFY ❌ — the verifier report %s cannot be read (%s)" % (report, e.strerror or e)]
    # paragraphs: split at a blank line or a bullet outside a fence; a fenced paste belongs to the paragraph it follows
    paras: list[list[tuple[int, str, bool]]] = [[]]
    fenced = False
    for n, raw in enumerate(text.splitlines(), 1):
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        if not fenced and (not raw.strip() or _BULLET.match(raw)):
            paras.append([])
        if raw.strip():
            paras[-1].append((n, raw, fenced))
    out: list[str] = []
    claims = 0
    for para in paras:
        for n, raw, in_fence in para:
            bare = _QUOTED.sub(" ", raw)
            if not in_fence and _CLAIM.search(bare) and _TEST_REF.search(bare):
                claims += 1
                if not any(_RESULT.search(l) for _, l, _ in para):
                    out.append("VERIFY ❌ — %s line %d claims a test outcome with no run result beside it: %s"
                               % (report.name, n, raw.strip()[:120]))
    ran = claims or any(_RUN_CLAIM.search(_QUOTED.sub(" ", l)) for _, l in _unfenced(text))
    evidence = any(_COMMAND.search(l) and _RESULT.search(l) for l in text.splitlines()) or any(
        any(_COMMAND.search(l) for _, l, _ in para) and any(_RESULT.search(l) for _, l, _ in para) for para in paras)
    if ran and not evidence:
        out.append("VERIFY ❌ — %s claims a run but has no command + exit/count line (verifier checklist v1-5: run it "
                   "or don't claim it)" % report.name)
    return out


def verify_reports(filepath: Path) -> tuple[list[Path], list[str]]:
    """The reports a '## Verify report:' header line names, and the refusals for a line that names none."""
    paths: list[Path] = []
    problems: list[str] = []
    for m in _VERIFY_LINE.finditer(_read(filepath)[:_HEADER_CHARS]):
        named = [p.strip(" `*") for p in re.split(r"[,\s]+", m.group("text")) if p.strip(" `*")]
        named = [p for p in named if "/" in p]
        if not named:
            problems.append("VERIFY ❌ — '%s' names no report path" % m.group(0).strip()[:80])
        paths += [Path(os.path.expanduser(p)) for p in named]
    return paths, problems


def brief_verify_problems(filepath: Path) -> list[str]:
    """VERIFY for a brief: each report its header names exists and passes verify_report_problems."""
    paths, out = verify_reports(filepath)
    for p in paths:
        if not p.is_file():
            out.append("VERIFY ❌ — the verifier report %s named on '## Verify report:' does not exist" % p)
        else:
            out += verify_report_problems(p)
    return out


VERIFY_NONE = "VERIFY — none"


def verify_line(filepath: Path) -> str:
    """[LANE-HEAVY-LEG-GUARD-1] (L-561) the pass report's VERIFY line. With a '## Verify report:' line: ✅ and the
    reports judged. Without one: `VERIFY — none …`, never a ✅ — no independent verifier ran (legal on E1,
    D-S7CORE57-02), so this exit 0 says nothing about verification. A line only: check() is unchanged, E1 is not
    blocked."""
    reports, _ = verify_reports(filepath)
    if reports:
        return "VERIFY ✅ %s — every claim has a run beside it" % ", ".join(r.name for r in reports)
    return ("%s: no '## Verify report:' line — no independent verifier report, so this exit 0 is not verification "
            "(L-561; allowed on E1, D-S7CORE57-02). Name what ran (dry run, gate), never \"verified\"" % VERIFY_NONE)


def _uncommented(text: str):
    """(line number, line) outside code fences and outside <!-- … --> author notes (fold and provenance comments)."""
    in_note = False
    for n, raw in _unfenced(text):
        if in_note:
            if "-->" in raw:
                in_note = False
            continue
        if raw.lstrip().startswith("<!--"):
            in_note = "-->" not in raw
            continue
        yield n, raw


def named_input_problems(filepath: Path) -> list[str]:
    """INPUTS. One 'INPUTS ❌ …' line per `~/_eos/…` input path that does not exist, per sha256 of 17-63 or 65+ hex
    (one that looks whole and is not 64 — L-404's 63; 16 or fewer is an abbreviation, not judged), and per 64-hex
    sha256 that does not match the existing file named just before it ("`<path>` sha256 <hex>"). Not judged: code
    fences, <!-- … --> notes, placeholders and globs, and a path the words beside it call an output ("a STOP saves
    it as …", "… is an output")."""
    out: list[str] = []
    for n, raw in _uncommented(_read(filepath)):
        found = list(_EOS_PATH.finditer(raw))
        named: list[tuple[int, Path]] = []                 # (end offset, existing file) — what a sha may name
        for i, m in enumerate(found):
            tok = _LINE_SUFFIX.sub("", m.group(0).rstrip(".:"))
            if _PATH_GLOB.search(tok):
                continue
            before = raw[max(found[i - 1].end() if i else 0, m.start() - 40):m.start()]
            after = raw[m.end():min(found[i + 1].start() if i + 1 < len(found) else len(raw), m.end() + 60)]
            p = Path(os.path.expanduser(tok))
            if p.is_file():
                named.append((m.end(), p))
            if _OUTPUT_WORD.search(before) or _OUTPUT_AFTER.match(after):
                continue
            if not p.exists():
                out.append("INPUTS ❌ — '%s' (line %d) does not exist (retro fix 6, L-404)" % (tok, n))
        for m in _SHA256.finditer(raw):
            hx = m.group("hex")
            if len(hx) <= 16:
                continue
            if len(hx) != 64:
                out.append("INPUTS ❌ — sha256 '%s…' (line %d) is %d hex, not 64 (L-404)" % (hx[:16], n, len(hx)))
                continue
            near = [f for end, f in named if end <= m.start() and m.start() - end <= 12]   # "`<path>` sha256 <hex>"
            if near and _sha256_of(near[-1]) != hx.lower():
                out.append("INPUTS ❌ — sha256 %s… (line %d) does not match %s" % (hx[:12], n, near[-1]))
    return out


def _sha256_of(path: Path) -> Optional[str]:
    import hashlib
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def named_inputs_summary(filepath: Path) -> str:
    paths = shas = 0
    for _, raw in _unfenced(_read(filepath)):
        paths += sum(1 for m in _EOS_PATH.finditer(raw) if not _PATH_GLOB.search(m.group(0)))
        shas += sum(1 for _ in _SHA256.finditer(raw))
    return "%d ~/_eos path(s) exist · %d sha256, each 64 hex and matching" % (paths, shas)


# ── QHDR / HBN · QUEUE-GUARDS-1 (Kanban 954 + 952; D-S7CORE62-04 / -03; L-535, L-536) ─────────────────────────────
# 950r2 was copied into the queue with a provenance comment on line 1 and the daemon refused it at fire time (L-535);
# 950 and 950r3 merged green but read `handback-status: none` because their briefs named a handback the orchestrator
# cannot find (`000000950-…` for stem `0000000950-…`; a stale `…r2` name on the r3 re-cut) (L-536). Both are refused at
# enqueue now, before the queue spends a fire on them. Always on — a brief's shape, not a policy switch.
_HANDBACK_HEADING = re.compile(r'^## HANDBACK\b')
_ANY_HEADING = re.compile(r'^## ')
_HANDBACK_REF = re.compile(r'briefs/([A-Za-z0-9._-]+?)\.handback\.md')


# ── TIER: the queue's fire order by a declared tier, not by leading zeros alone (STEM-TIER-ORDER-1) ───────────────
# [STEM-TIER-ORDER-1] (Kanban 1429; retro S7-CORE-78 fix 7, LESSONS L-765; George 2026-12-10 15:55 ET "G1-5 Aligned",
# G-1): the queue fired in file-name order, so a tier lived only in a stem's leading zeros — 12-09 the L stems
# "0000l…" / "0000h…" sorted after ORCH "00000…" and L priority was lost until 6-zero stems (up to 0.5 h). A brief may
# now declare `tier=<T>` on its `#!queue` header; the daemon fires by (tier rank, file name). A brief without one keeps
# its stem's tier (7 zeros SAFETY … 2 zeros O; fewer: after every tier), so today's order is unchanged. The SAFETY
# stop-on-failure stays keyed to the 7-zero stem (D-S7CORE54-74): `tier=SAFETY` needs that stem (QHDR refuses it
# otherwise). One reader: queue_daemon._scan_queue sorts with queue_order_key.
QUEUE_TIER_RANK = {"SAFETY": 0, "L": 1, "HRT": 1, "ORCH": 2, "PP": 3, "S": 4, "O": 5}
QUEUE_TIER_UNRANKED = 6
STEM_ZERO_RANK = {6: 1, 5: 2, 4: 3, 3: 4, 2: 5}          # 7 or more zeros: SAFETY (0)
TIER_RULING = "STEM-TIER-ORDER-1, L-765, George 2026-12-10 15:55 ET G-1"


def stem_zeros(filepath) -> int:
    name = Path(filepath).name
    return len(name) - len(name.lstrip("0"))


def queue_tier(filepath) -> tuple[int, str]:
    """(rank, why): the declared `tier=` when it names a queue tier, else the stem's leading zeros. Lower fires first."""
    declared = (queue_header(Path(filepath)).get("tier") or "").strip().upper()
    if declared in QUEUE_TIER_RANK:
        return QUEUE_TIER_RANK[declared], "tier=" + declared
    zeros = stem_zeros(filepath)
    return (0 if zeros >= 7 else STEM_ZERO_RANK.get(zeros, QUEUE_TIER_UNRANKED)), "stem %d zero(s)" % zeros


def queue_order_key(filepath) -> tuple[int, str]:
    """The daemon's fire-order key: (tier rank, file name)."""
    return queue_tier(filepath)[0], Path(filepath).name


# ── STEMCLASS [QUEUE-STEM-CLASS-1] dream DR-2026-12-14-3 (L-765 broken again; RA-3) ────────────────────────────────
# The queue fires by (tier rank, file name) and a brief without `tier=` takes its rank from its stem's leading zeros
# (STEM_ZERO_RANK), so a wrong count of zeros reorders the queue silently: 12-13 `0000hb24-…` (a clinical harness
# bundle at 4 zeros) sorted ahead of `000vm1-…` (S, 3 zeros), which waited 17:0x → 19:32 ("queue sort-order starvation
# (Gemma's 4-zero mistake)"). config/repos.yaml `stem_classes` maps each class of brief, as the queue uses them, to its
# zero prefix: {<class>: {zeros: "<0…>" or [..] (the first is the one printed), repos: [..], tiers?: [..] (a `tier=` on
# the `#!queue` header that names the class), default?: true (the repo's class when nothing else is said), what?: ".."}}.
# At --enqueue a brief's class is its `class=<C>` header, else the class its `tier=` names, else the class its zeros
# match among its repo's classes. [QUEUE-STEM-CLASS-1] A stem whose zeros fit no class of its repo, or not the declared
# class, is refused and the correct stem printed. [QUEUE-STEM-CLASS-NOTE-1] A stem matched only to a non-default class
# by its zeros (6 zeros on clinical-mp: L / HRT or a Dr K fix) passes with one ⚠ note: say `class=` on the header.
# [QUEUE-STEM-CLASS-CENSUS-1] `python3 prefire.py --stems [<dir> …]` prints the verdict for every brief in the dirs
# (default queue/ and queue/done/), read-only. A repo with no class is not judged (said). A malformed table fails closed.
# PREFIRE_STEM_CLASS=off skips it, said on every enqueue.
STEMCLASS_ENV, STEMCLASS_RULE, STEMCLASS_KEY = "PREFIRE_STEM_CLASS", "QUEUE-STEM-CLASS", "stem_classes"
STEMCLASS_RULING = ('dream DR-2026-12-14-3 (L-765; 12-13 0000hb24 before 000vm1, 2.5 h); RA-3 (George 2026-11-28 '
                    '10:13 ET "yes on ra 1-8")')
_STEM_ZEROS = re.compile(r'^0+$')


def stem_class_off() -> bool:
    return os.environ.get(STEMCLASS_ENV, "").strip().lower() == "off"


def stem_class_table(raw=None) -> tuple[Optional[dict], Optional[str]]:
    """(classes, error): {name: {zeros: [..], repos: [..], tiers: [..], default: bool, what: str}} from repos.yaml
    `stem_classes` (or `raw`); (None, None) when absent; (None, why) when malformed."""
    raw = _config_value(STEMCLASS_KEY) if raw is None else raw
    if raw is None:
        return None, None
    if not (isinstance(raw, dict) and raw):
        return None, "%s is not a mapping of classes (%r)" % (STEMCLASS_KEY, raw)
    out = {}
    for name, c in raw.items():
        if not (isinstance(name, str) and name.strip() and isinstance(c, dict)):
            return None, "class %r is not {zeros, repos}" % (name,)
        zeros = c.get("zeros")
        zeros = [zeros] if isinstance(zeros, str) else zeros
        repos, tiers = c.get("repos"), c.get("tiers") or []
        if not (isinstance(zeros, list) and zeros and all(isinstance(z, str) and _STEM_ZEROS.match(z) for z in zeros)
                and isinstance(repos, list) and repos and all(isinstance(r, str) and r for r in repos)
                and isinstance(tiers, list) and all(isinstance(t, str) and t for t in tiers)
                and isinstance(c.get("default", False), bool)):
            return None, "class %r is not {zeros: \"0…\" or [..], repos: [..], tiers?: [..], default?: bool}" % name
        out[name] = {"zeros": zeros, "repos": repos, "tiers": [t.upper() for t in tiers],
                     "default": c.get("default", False), "what": str(c.get("what") or name)}
    for repo in {r for c in out.values() for r in c["repos"]}:
        if sum(1 for c in out.values() if repo in c["repos"] and c["default"]) > 1:
            return None, "repo %s has more than one default class" % repo
    return out, None


def stem_class_verdict(name: str, header: dict, classes: dict) -> tuple[str, str]:
    """(verdict, line) for a brief file name and its `#!queue` header: verdict ok | note | refuse | skip."""
    repo = header.get("repo") or ""
    mine = {n: c for n, c in classes.items() if repo in c["repos"]}
    if not mine:
        return "skip", "— not judged: no stem class for repo %s" % (repo or "(none)")
    body = name.lstrip("0")
    zeros = name[:len(name) - len(body)]
    default = next((n for n, c in mine.items() if c["default"]), None)

    def stem(n: str) -> str:
        return mine[n]["zeros"][0] + body

    def others(skip: str) -> str:
        alt = ["%s for %s (class=%s)" % (stem(n), c["what"], n) for n, c in mine.items() if n != skip]
        return ("; or " + "; ".join(alt)) if alt else ""
    declared = (header.get("class") or "").strip()
    tier = (header.get("tier") or "").strip().upper()
    why = None
    if declared:
        cls = next((n for n in mine if n.lower() == declared.lower()), None)
        if cls is None:
            return "refuse", ("STEMCLASS ❌ %s — `class=%s` on the `#!queue` header is not a stem class of repo %s (%s) "
                              "(%s)" % (STEMCLASS_RULE, declared, repo, " | ".join(mine), STEMCLASS_RULING))
        why = "class=%s" % cls
    elif tier and any(tier in c["tiers"] for c in mine.values()):
        cls = next(n for n, c in mine.items() if tier in c["tiers"])
        why = "tier=%s" % tier
    else:
        hits = [n for n, c in mine.items() if zeros in c["zeros"]]
        if not hits:
            best = default or next(iter(mine))
            return "refuse", ("STEMCLASS ❌ %s — %s has %d leading zero(s), which no %s stem class uses: the queue would "
                              "rank it by its zeros (%s) and starve or jump other briefs. Correct stem: %s (%s)%s "
                              "(%s; PREFIRE_STEM_CLASS=off skips it, said)"
                              % (STEMCLASS_RULE, name, len(zeros), repo, "stem %d zero(s)" % len(zeros), stem(best),
                                 mine[best]["what"], others(best), STEMCLASS_RULING))
        if default in hits:
            return "ok", "✅ %s — %s is %s (%s, %d zero(s))" % (STEMCLASS_RULE, name, default, mine[default]["what"],
                                                               len(zeros))
        cls = " / ".join(hits)
        return "note", ("STEMCLASS ⚠ %s — %s sorts as %s (%s) by its %d zeros alone; say `class=%s` on the `#!queue` "
                        "header so the order is declared, or use %s (%s) (QUEUE-STEM-CLASS-NOTE-1)"
                        % (STEMCLASS_RULE, name, cls, " / ".join(mine[h]["what"] for h in hits), len(zeros),
                           " or class=".join(hits),
                           stem(default) if default else "the class's stem", mine[default]["what"] if default else ""))
    if zeros in mine[cls]["zeros"]:
        return "ok", "✅ %s — %s is %s (%s; %s, %d zero(s))" % (STEMCLASS_RULE, name, cls, why, mine[cls]["what"],
                                                               len(zeros))
    return "refuse", ("STEMCLASS ❌ %s — %s is %s (%s), whose stems carry %s; it has %d zero(s). Correct stem: %s "
                      "(%s; PREFIRE_STEM_CLASS=off skips it, said)"
                      % (STEMCLASS_RULE, name, cls, why, " or ".join("%d zeros" % len(z) for z in mine[cls]["zeros"]),
                         len(zeros), stem(cls), STEMCLASS_RULING))


def stem_class_judge(filepath: Path) -> tuple[list[str], Optional[str]]:
    """STEMCLASS at --enqueue. (problems, said): a refusal line, or a ✅ / ⚠ / not-judged line."""
    if stem_class_off():
        return [], None
    classes, err = stem_class_table()
    if err:
        return ["STEMCLASS ❌ %s — repos.yaml %s (fails closed; %s=off skips it, said)"
                % (STEMCLASS_RULE, err, STEMCLASS_ENV)], None
    if classes is None:
        return [], "— not judged: repos.yaml has no %s" % STEMCLASS_KEY
    verdict, line = stem_class_verdict(Path(filepath).name, queue_header(Path(filepath)), classes)
    return ([line], None) if verdict == "refuse" else ([], line)


def stem_census(dirs: list) -> list[str]:
    """[QUEUE-STEM-CLASS-CENSUS-1] one verdict line per brief in `dirs` (file-name order), read-only."""
    classes, err = stem_class_table()
    if err or classes is None:
        return ["STEMCLASS — %s" % (err or "repos.yaml has no %s" % STEMCLASS_KEY)]
    out = []
    for d in dirs:
        for f in sorted(Path(d).glob("*.md")):
            verdict, line = stem_class_verdict(f.name, queue_header(f), classes)
            out.append("%-6s %s/%s  %s" % (verdict, Path(d).name, f.name, line if verdict != "ok" else ""))
    return out


# [QUEUE-WAIT-1] S7-CORE-83 Lane B (RA-3: only adds a check — notes and lines, never a refusal, a rename or a reorder).
# 2026-12-13 `000vm1-…` (S tier) was enqueued ~17:0x and fired 19:32: higher-tier stems enqueued after it kept sorting
# ahead (Lane A log 18:46 "0000hb24 still sorts BEFORE 000vm1"), and nothing said how long it had waited. Priority
# orders the queue (rule #11), so a jump is allowed — but a wait past the floor is now said: the daemon records when each
# brief entered queue/ (state/queue-enqueued.json, QUEUE-WAIT-RECORD-1; `enqueue` keeps the author's mtime through
# copy2, so mtime is not the enqueue time); prefire --enqueue notes each queued brief the new one would fire before that
# has waited >= the floor (QUEUE-WAIT-JUMP-1); the daemon says at each fire which briefs still wait behind it past the
# floor (QUEUE-WAIT-FIRE-1); `status` names them (QUEUE-WAIT-RECORD-1). Floor ORCH_QUEUE_WAIT_MIN (default 60 min);
# PREFIRE_QUEUE_WAIT=off drops the prefire note. A brief with no record (queued before this) is not judged.
QUEUE_WAIT_ENV, QUEUE_WAIT_MIN_ENV = "PREFIRE_QUEUE_WAIT", "ORCH_QUEUE_WAIT_MIN"
QUEUE_WAIT_MIN = 60
QUEUE_ENQUEUED_NAME = "queue-enqueued.json"


def queue_wait_min() -> int:
    """[QUEUE-WAIT-1] the floor in minutes: ORCH_QUEUE_WAIT_MIN when a whole number > 0, else 60."""
    raw = os.environ.get(QUEUE_WAIT_MIN_ENV, "").strip()
    return int(raw) if raw.isdigit() and int(raw) > 0 else QUEUE_WAIT_MIN


def queue_enqueued_file(queue_dir=None) -> Path:
    """[QUEUE-WAIT-RECORD-1] <queue dir>/../state/queue-enqueued.json — follows whichever queue dir is in use."""
    return Path(queue_dir or QUEUE_DIR).parent / "state" / QUEUE_ENQUEUED_NAME


def queue_enqueued(queue_dir=None) -> dict:
    """[QUEUE-WAIT-RECORD-1] {brief file name: ISO time it entered queue/}; {} when absent or unreadable."""
    try:
        data = json.loads(queue_enqueued_file(queue_dir).read_text())
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}


def queue_waits(queue_dir=None, now: Optional[datetime] = None, min_wait: Optional[int] = None,
                skip=()) -> list[dict]:
    """[QUEUE-WAIT-1] the queued briefs, in fire order, that entered queue/ >= `min_wait` (default the floor) minutes
    before `now`, by the record: {file, enqueued_at, waited_min, tier}. `skip`: names left out (the one firing). A brief
    with no record is not judged. Never raises."""
    try:
        qd = Path(queue_dir or QUEUE_DIR)
        if not qd.is_dir():
            return []
        rec, now = queue_enqueued(qd), now or datetime.now()
        floor = queue_wait_min() if min_wait is None else min_wait
        out = []
        for f in sorted((p for p in qd.glob("*.md") if p.is_file()), key=queue_order_key):
            if f.name in skip or f.name not in rec:
                continue
            try:
                at = datetime.fromisoformat(rec[f.name])
            except ValueError:
                continue
            mins = int((now - at).total_seconds() // 60)
            if mins >= floor:
                out.append({"file": f.name, "enqueued_at": rec[f.name], "waited_min": mins, "tier": queue_tier(f)[1]})
        return out
    except Exception:
        return []


def queue_wait_jump_lines(filepath, queue_dir=None, now: Optional[datetime] = None) -> list[str]:
    """[QUEUE-WAIT-JUMP-1] at --enqueue: one QWAIT note per queued brief this one would fire before that has waited >=
    the floor. A note only — never a refusal. PREFIRE_QUEUE_WAIT=off => none."""
    if os.environ.get(QUEUE_WAIT_ENV, "").strip().lower() == "off":
        return []
    try:
        qd, name = Path(queue_dir or QUEUE_DIR), Path(filepath).name
        key = queue_order_key(filepath)
        return [f"QWAIT ⚠ {name} fires before {w['file']} ({w['tier']}), queued {w['waited_min']} min ago (floor "
                f"{queue_wait_min()} min) — a tier jump is allowed; say it to Gemma so a lower tier is not starved "
                f"silently (QUEUE-WAIT-JUMP-1)"
                for w in queue_waits(qd, now, skip=(name,)) if key < queue_order_key(qd / w["file"])]
    except Exception:
        return []


def queue_tier_problems(filepath: Path) -> list[str]:
    """QHDR tier. [] when the header names no `tier=`, or a queue tier the stem agrees with on SAFETY."""
    raw = queue_header(filepath).get("tier")
    if raw is None:
        return []
    tier = raw.strip().upper()
    if tier not in QUEUE_TIER_RANK:
        return ["QHDR ❌ `tier=%s` on the `#!queue` header is not a queue tier (%s) — the daemon would order the brief "
                "by its stem's zeros instead (%s)" % (raw, " | ".join(QUEUE_TIER_RANK), TIER_RULING)]
    if tier == "SAFETY" and stem_zeros(filepath) != 7:
        return ["QHDR ❌ `tier=SAFETY` needs the 7-zero stem: the daemon's SAFETY stop-on-failure reads the stem "
                "(D-S7CORE54-74), so the declared tier and the failure path would disagree (%s)" % TIER_RULING]
    if tier != "SAFETY" and stem_zeros(filepath) == 7:
        return ["QHDR ❌ `tier=%s` on a 7-zero (SAFETY) stem: the daemon would stop the queue on its failure as SAFETY "
                "while ordering it as %s — rename the stem or declare tier=SAFETY (%s)" % (raw, tier, TIER_RULING)]
    return []


def queue_header_problems(filepath: Path) -> list[str]:
    """QHDR. One refusal when line 1 is not `#!queue …` naming `repo=` (the daemon's own NO_REPO_REFUSAL at fire), or
    names a `tier=` the queue does not know (STEM-TIER-ORDER-1)."""
    first = _read(filepath).split("\n", 1)[0]
    if not first.startswith("#!queue"):
        return ["QHDR ❌ line 1 is not the `#!queue … repo=` header (a comment or blank line above it hides it from the "
                "daemon, which refuses the brief at fire: 950r2, L-535)"]
    if not queue_header(filepath).get("repo"):
        return ["QHDR ❌ the `#!queue` header on line 1 names no `repo=`"]
    return queue_tier_problems(filepath)


def handback_names_ok(stem: str) -> tuple[str, ...]:
    """The handback file names the orchestrator finds for a route (orchestrator.route_handback_path): the stem's own,
    and, for a zero-prefixed stem, its zero-less form."""
    exact = f"{stem}.handback.md"
    lean = re.sub(r'^0+(?=\d)', '', stem)
    return (exact,) if lean == stem else (exact, f"{lean}.handback.md")


def handback_name_problems(filepath: Path) -> list[str]:
    """HBN. One refusal per handback path named in the brief's `## HANDBACK…` section(s), outside code fences, that the
    route cannot find (handback_names_ok). A brief that names none there is not judged."""
    ok = handback_names_ok(Path(filepath).name[:-3] if Path(filepath).name.endswith(".md") else Path(filepath).stem)
    out: list[str] = []
    inside = False
    for _, raw in _unfenced(_read(filepath)):
        if _HANDBACK_HEADING.match(raw):
            inside = True
        elif _ANY_HEADING.match(raw):
            inside = False
        if not inside:
            continue
        for m in _HANDBACK_REF.finditer(raw):
            name = f"{m.group(1)}.handback.md"
            if name not in ok:
                line = f"HBN ❌ the HANDBACK section names `briefs/{name}` — the route reads only " + " or ".join(
                    f"`briefs/{o}`" for o in ok) + " (950 / 950r3 merged green with `handback-status: none`, L-536)"
                if line not in out:
                    out.append(line)
    return out


# ── REFIRE: a third fire at a row that failed twice goes to George first (REFIRE-CAP-2) ────────────────────────────
# [REFIRE-CAP-2] (H-2; George 2026-12-10 23:49 ET "h2 2 failed attempts"): a brief whose Kanban row(s) already carry 2
# failed attempts is refused, at enqueue and at the fire; Gemma takes it to George alone with the evidence (E-3). An
# attempt = another brief naming the same row on its `## Kanban:` line that sits in queue/held/parked/ (a parked product
# red) or in queue/failed/ with its newest route log's last FINAL STATUS saying FAIL(product). Not counted: a
# BLOCKED(environment) red (and its automatic re-check), a prefire refusal (queue/held/prefire/), a re-gate (a
# `## Re-gate of:` brief: gates only), anything merged, a build parked because it ran out of time ([ORCH-TIMEOUT-PARKS];
# D-S7CORE96-22, George 2026-12-24 10:01 ET: an attempt counts only when a patch was judged), a FAIL(product) whose gate run was
# ended by a signal and names no failing test ([NO-VERDICT-NO-ATTEMPT-1], George 2026-12-25 20:31 ET Q98-45; the queue stops on it
# as before, queue_daemon.KILLED_LEG). Per row, across stems (t3r1 → t3r1r → …). PREFIRE_REFIRE_CAP=off
# skips it.
# [PREDECESSOR-RETIRED-1] (S7-CORE-102, Kanban 2851): a parked red that finish_route.py moved to queue/held/_superseded, because its next
# cut lies in the queue, counts as before; its reason carries SUPERSEDED_MARK. What was put there by hand never counted and does not now.
SUPERSEDED_MARK = "SUPERSEDED by "
REFIRE_ENV = "PREFIRE_REFIRE_CAP"
REFIRE_CAP = 2
REFIRE_RULING = 'REFIRE-CAP-2 (H-2), George 2026-12-10 23:49 ET "h2 2 failed attempts"'
LOGS_DIR = Path(__file__).resolve().parent / "logs"      # the routes' logs; tests patch it
_KANBAN_ROWS_LINE = re.compile(r'^##\s*Kanban:(?P<text>.*)$', re.MULTILINE)
_KANBAN_ROW_NUM = re.compile(r'\brows?\s+(\d{3,5})\b')
_FINAL_LINE = re.compile(r'FINAL STATUS:[^\n]*')
_LOG_TAIL = re.compile(r'^\d{8}-\d{6}\.log$')
_PRODUCT_RED = "FAIL(product)"
_KILLED_RED = re.compile(r"FAIL\(product\) — \w+: exit -\d+\b")      # the failing gate's own exit is a signal's
_NAMES_A_RED = re.compile(r"\b[1-9]\d* (?:failed|failures?|errors?)\b|newly-failing|failing alone|REGRESSED|error TS\d|\bFAIL(?:ED)?\b(?!\(product\))")
TIMEOUT_PARKED = "PARKED after a timeout"        # in the .reason of such a brief (queue_daemon.TIMEOUT_PARKED_PREFIX)
TIMEOUT_REASON = re.compile(r"\S+ \S+: (?:SAFETY-tier build )?" + TIMEOUT_PARKED + r"\b")   # at its head: a quote is none


def refire_off() -> bool:
    return os.environ.get(REFIRE_ENV, "").strip().lower() == "off"


# [KANBAN-LINE-ROW-LIST-1] (S7-CORE-83 Lane B 2026-12-13; RA-3; E1 standing go D-S7CORE57-01). DRY-FLOOR-2's line "row
# 1593 PREFIRE-SIT-STRING-GREP-1 (bundle … also carries rows 1594 PREFIRE-…, 1595 PREFIRE-…, 1596 PREFIRE-…)" was read
# as 1593, 1594 only: the reading took the one number right after "row(s)", so the merged route closed two of its four
# rows (1595 / 1596 closed by hand, SCP_Kanban_v0-2122). The one reader of a `## Kanban:` line, here and in the daemon's
# auto-close (queue_daemon.kanban_rows_of): every `row(s) N`, then the list that follows it — each next number after a
# comma, "and", "&", "+" or "/" (an ID or a backticked name may sit after each number), and a range "N–M" / "N-M" / "N…M"
# of at most ROW_RANGE_MAX rows. A number after ";", inside prose, or shaped like a date, time, version or sha is not a
# row; KROWS still refuses one the reading misses.
ROW_RANGE_MAX = 12
_ROW_LIST_ID = re.compile(r"\s+(?:`[^`\n]+`|[A-Z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+)")
_ROW_LIST_NEXT = re.compile(r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*[&+/]\s*)(?:rows?\s+)?(\d{3,5})(?![\w:/-]|\.\d)")
_ROW_LIST_RANGE = re.compile(r"\s*(?:–|—|-|…|\.\.\.?)\s*(\d{3,5})(?![\w:/-]|\.\d)")


def kanban_line_rows(text: str) -> list[str]:
    """Every row number a `## Kanban:` line's text names, in order, once each — `row(s) N` and the list after it."""
    out: list[str] = []

    def add(n: str) -> None:
        if n not in out:
            out.append(n)

    for m in _KANBAN_ROW_NUM.finditer(text or ""):
        n, i = m.group(1), m.end()
        add(n)
        while True:
            r = _ROW_LIST_RANGE.match(text, i)
            if r and len(r.group(1)) == len(n) and 0 < int(r.group(1)) - int(n) <= ROW_RANGE_MAX:
                for k in range(int(n) + 1, int(r.group(1)) + 1):
                    add(str(k))
                n, i = r.group(1), r.end()
            idm = _ROW_LIST_ID.match(text, i)
            if idm:
                i = idm.end()
            nx = _ROW_LIST_NEXT.match(text, i)
            if not nx:
                break
            n, i = nx.group(1), nx.end()
            add(n)
    return out


def kanban_line_unread(text: str) -> list[str]:
    """The 3–5 digit numbers on a `## Kanban:` line that kanban_line_rows does not read, in order, once each."""
    read = kanban_line_rows(text)
    out: list[str] = []
    for n in _KROWS_NUM.findall(text or ""):
        if n not in read and n not in out:
            out.append(n)
    return out


def kanban_rows(filepath: Path) -> list[str]:
    """Every row number the brief's `## Kanban:` line names, in order, once each (the daemon's auto-close reading)."""
    m = _KANBAN_ROWS_LINE.search(_read(filepath)[:_HEADER_CHARS])
    return kanban_line_rows(m.group("text")) if m else []


def last_final_status(stem: str, repo: Optional[str]) -> tuple[Optional[str], Optional[Path]]:
    """The last FINAL STATUS line of the newest route log `logs/<repo log dir>/orch-<stem>-<YYYYmmdd-HHMMSS>.log`."""
    sub_dir = _repo_entry(repo).get("log_subdir") or repo or ""
    d = LOGS_DIR / sub_dir
    prefix = f"orch-{stem}-"
    logs = sorted(p for p in d.glob(f"{prefix}*.log") if _LOG_TAIL.match(p.name[len(prefix):])) if d.is_dir() else []
    for log in reversed(logs):
        try:
            finals = _FINAL_LINE.findall(log.read_text(encoding="utf-8", errors="replace")[-20000:])
        except OSError:
            continue
        if finals:
            return finals[-1], log
    return None, None


def _parked_out_of_time(brief: Path) -> bool:
    """[ORCH-TIMEOUT-PARKS] its `<stem>.reason` in the tray says it ran out of time; a reason that cannot be read: False."""
    try:
        return bool(TIMEOUT_REASON.match(brief.with_suffix(".reason").read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return False


def _superseded_by_next_cut(brief: Path) -> bool:
    """[PREDECESSOR-RETIRED-1] finish_route.py moved it here when its next cut was enqueued (its reason says so)."""
    try:
        text = brief.with_suffix(".reason").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return "%s: %s" % (brief.name, SUPERSEDED_MARK) in text


def failed_attempts(filepath: Path) -> dict[str, list[str]]:
    """{row: [evidence, …]} — the failed attempts at each Kanban row the brief names (see REFIRE above)."""
    rows = kanban_rows(filepath)
    out: dict[str, list[str]] = {r: [] for r in rows}
    if not rows:
        return out
    seen: set[str] = set()
    for tray, kind in ((QUEUE_DIR / "held" / "parked", "parked"), (QUEUE_DIR / "failed", "failed"),
                       (QUEUE_DIR / "held" / "_superseded", "superseded")):
        for p in sorted(tray.glob("*.md")) if tray.is_dir() else []:
            if p.name in seen or regate_line(p) is not None:
                continue
            shared = [r for r in kanban_rows(p) if r in out]
            if not shared:
                continue
            if kind == "parked":
                if _parked_out_of_time(p):
                    continue
                why = f"{p.stem} (parked red, queue/held/parked/)"
            elif kind == "superseded":                                 # [PREDECESSOR-RETIRED-1]
                if not _superseded_by_next_cut(p) or _parked_out_of_time(p):
                    continue
                why = f"{p.stem} (parked red, its next cut was queued: queue/held/_superseded/)"
            else:
                final, log = last_final_status(p.stem, queue_header(p).get("repo"))
                if not final or _PRODUCT_RED not in final:
                    continue
                if _KILLED_RED.search(final) and not _NAMES_A_RED.search(final):     # [NO-VERDICT-NO-ATTEMPT-1]
                    continue
                why = f"{p.stem} ({_PRODUCT_RED}, {log.name})"
            seen.add(p.name)
            for r in shared:
                out[r].append(why)
    return out


def refire_problems(filepath: Path) -> list[str]:
    """REFIRE. [] when no Kanban row of the brief already has REFIRE_CAP failed attempts; else one refusal line."""
    if refire_off():
        return []
    over = {r: ev for r, ev in failed_attempts(filepath).items() if len(ev) >= REFIRE_CAP}
    if not over:
        return []
    said = " · ".join(f"row {r}: {'; '.join(ev)}" for r, ev in over.items())
    line = ("REFIRE ❌ Kanban row(s) %s already have %d failed attempts — %s. A third fire goes to George first, alone, "
            "with this evidence (%s; PREFIRE_REFIRE_CAP=off skips it)" % (", ".join(over), REFIRE_CAP, said, REFIRE_RULING))
    _owner_push_refire(filepath, line)
    return [line]


def _owner_push_refire(filepath: Path, line: str) -> None:
    """[OWNER-STOP-ALERT-1] Kanban 1504 (backlog 1492, E-3): the cap's refusal reaches George at once, on its own — one
    alert per brief (owner_alert.push; its record beside the queue dir's state/). Never raises."""
    try:
        import owner_alert
        owner_alert.push("refire-cap", "%s: %s" % (Path(filepath).name, line),
                         key="refire-cap:%s" % Path(filepath).name, orch_dir=QUEUE_DIR.parent)
    except Exception:
        pass


# [ASK-LINT-1] Kanban 1506 (backlog 1494; retro 12-04→12-11 §13, rule #5, L-767 / L-772; RA-3: only adds a check): every
# ask to George a brief carries — each item of an OPEN ITEMS / ASKS section, every "Ask George" item — names the call
# and its reason (`Rec: <call> — <why>`); one without is refused at enqueue (`prefire.py --enqueue` and the daemon's
# enqueue), before it reaches George. The fire does not judge it. ask_lint.py is the one reader; ASK_LINT=off skips it.
def ask_problems(filepath: Path) -> list[str]:
    try:
        import ask_lint
    except Exception as e:                                               # fails closed
        return ["ASK ❌ ASK-LINT — ask_lint cannot be loaded (%s); ASK_LINT=off skips it" % e]
    return ask_lint.brief_problems(filepath)


# ── REGATE: a wrong re-gate is refused at enqueue, naming the recovery (REGATE-AT-ENQUEUE-1) ────────────────────────
# [REGATE-AT-ENQUEUE-1] (backlog 1495; retro 12-04→12-11 §6 fix 4 / §13 GUARDS-CLOSE; L-692, L-705, L-729; George
# 2026-12-11 "agree with recom"; RA-3: only adds a check). orchestrator.py's _regate_check refuses these three re-gates
# only at the fire — 1202 regate2 (the file named as the route), 1214r (a re-gate of a FAIL(product)), 1289r (a re-gate
# of a meta-fire route): three pauses, 0.9 h. They are refused here at enqueue (`prefire.py --enqueue` and the daemon's
# enqueue), each line naming the recovery. Read-only: config/repos.yaml and the tip's git note, through canon_assert
# (prefire's one git reader). A note git cannot read is left to the fire's own check (never refused here for it).
# The fire's check is unchanged; a malformed line stays A2 RE-GATE's. PREFIRE_REGATE_ENQUEUE=off skips it.
REGATE_ENQ_ENV = "PREFIRE_REGATE_ENQUEUE"
REGATE_ENQ_RULE = "REGATE-AT-ENQUEUE"
_REGATE_NOTE_GATE = re.compile(r'^PRE-MERGE GATE: (\S+) — ')
_REGATE_NOTE_OVERRIDE = re.compile(r'^PRE-MERGE GATE OVERRIDE: (\S+) — ')


def regate_enqueue_off() -> bool:
    return os.environ.get(REGATE_ENQ_ENV, "").strip().lower() == "off"


def regate_note_verdict(project: Path, sha: str) -> Optional[str]:
    """The gate outcome recorded on `sha` — its git note's `PRE-MERGE GATE:` line, the newest `PRE-MERGE GATE
    OVERRIDE:` winning (orchestrator._regate_check's reading) — or None (no note, no gate line, git cannot read)."""
    note = canon_assert.git(Path(project), "notes", "show", sha)
    lines = (note or "").splitlines()
    over = [m.group(1) for m in map(_REGATE_NOTE_OVERRIDE.match, lines) if m]
    if over:
        return over[-1]
    return next((m.group(1) for m in map(_REGATE_NOTE_GATE.match, lines) if m), None)


def regate_enqueue_problems(filepath: Path) -> list[str]:
    """REGATE. [] for a brief that is no re-gate (or a malformed one: A2 RE-GATE); else one 'REGATE ❌' line per wrong
    re-gate — named as the route, of a FAIL(product), of a meta-fire route — each naming its recovery."""
    if regate_enqueue_off():
        return []
    named = parse_regate(filepath)
    if named is None:
        return []
    branch, sha = named
    stem = Path(filepath).stem
    repo = queue_header(filepath).get("repo")
    entry = _repo_entry(repo)
    q = queue_repo(repo) if repo else None
    prefix = q.branch_prefix if q is not None else str(entry.get("branch_prefix") or "orch")
    route = branch[len(prefix) + 1:] if branch.startswith(prefix + "-") else branch
    head = "REGATE ❌ %s — %s re-gates %s@%s: " % (REGATE_ENQ_RULE, Path(filepath).name, branch, sha[:7])
    out: list[str] = []
    if branch == "%s-%s" % (prefix, stem):
        out.append(head + "the file's own route branch would be %s, the route itself (L-692). Recovery: rename the "
                   "file, e.g. %s-regate1.md, and enqueue that" % (branch, route))
    if entry.get("meta_fire"):
        out.append(head + "repo %s is a meta-fire route — its gate verdicts are not recorded on the branch tip, so the "
                   "fire refuses a gates-only re-gate (L-729). Recovery: re-cut the route — the brief itself again as "
                   "%sr.md (the re-fire cap counts it)" % (repo, route))
    elif q is not None and regate_note_verdict(q.path, sha) == _PRODUCT_RED:
        out.append(head + "the gate verdict recorded on that tip is %s — a re-gate clears only BLOCKED(environment) "
                   "(L-705). Recovery: re-cut the route as %sr.md with a fix that changes the product (the re-fire "
                   "cap counts it); only when the red is not the route's, `queue_daemon.py override %s %s --verdict "
                   "\"BLOCKED(environment)\" --by George|Gemma --reason …` first" % (_PRODUCT_RED, route, repo, branch))
    return out


def enqueue_problems(filepath: Path, config: Optional[Path] = None) -> list[str]:
    """What `queue_daemon.py enqueue` refuses a brief for: QHDR and HBN always (QUEUE-GUARDS-1), then DRY (SD-6(a):
    "or that is being enqueued"), switched by `config` (the daemon's config/repos.yaml) — [] from DRY when it is not on
    (dryrun_on). LIVE (SCRIPT-LIVE-PROBE-1) is judged beside DRY."""
    shape = queue_header_problems(filepath) + handback_name_problems(filepath) + ask_problems(filepath)   # [ASK-LINT-1]
    shape += regate_enqueue_problems(filepath)                          # REGATE [REGATE-AT-ENQUEUE-1]
    return shape + (dry_run_problems(filepath) + live_run_problems(filepath) + claim_problems(filepath)
                    if dryrun_on(config) else [])                       # CLAIM [LANE-CLAIM-VERIFY-1] beside LIVE


# ── HDR: a header line its reader cannot see (ORCH-PREFIRE-PARSE-HAZARDS-1 (iv)) ──────────────────────────────────
# (the reader's own regex, the window it reads, who reads it) — first matching entry names a line. A line past its
# window reads as absent, silently: 341b5a's '## Depends-on:' started at char 6495, so its five dependencies were
# never checked. George go / Dependency change / ALLOWED FILES / Operability are read whole and are not here.
HEADER_WINDOWS = (
    (_KANBAN_HEADER_ANY, _HEADER_CHARS, "prefire"),
    (_RUNTIME_LINE, _HEADER_CHARS, "prefire"),
    (_TEST_SCOPE_LINE, _HEADER_CHARS, "prefire"),
    (_DEPENDS_ON_LINE, _HEADER_CHARS, "prefire"),
    (_MICROFIRE_LINE, _HEADER_CHARS, "prefire"),
    (_REGATE_LINE, _HEADER_CHARS, "prefire"),
    (_APPLY_LINE, _HEADER_CHARS, "prefire"),
    (_AUTHOR_LINE, _HEADER_CHARS, "prefire"),
    (_VERIFY_LINE, _HEADER_CHARS, "prefire"),
    (TIMEOUT_MIN_LINE, ADMISSION_HEADER_CHARS, "admission.parse_brief_timeout"),
    (FIRE_MECHANISM_TIMEOUT_LINE, ADMISSION_HEADER_CHARS, "admission.parse_brief_timeout"),
)


def header_window_problems(filepath: Path) -> list[str]:
    """HDR. One 'HDR ❌ HEADER-WINDOW — …' refusal per header line (HEADER_WINDOWS) whose END offset is past its
    reader's window — a line the window cuts mid-way counts. Lines inside a code fence are not judged. [] when every
    header line is in its window."""
    out: list[str] = []
    end, fenced = -1, False
    for n, raw in enumerate(_read(filepath).split("\n"), 1):
        start = end + 1
        end = start + len(raw)
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        if fenced:
            continue
        for rx, window, reader in HEADER_WINDOWS:
            if end > window and rx.match(raw):
                out.append("HDR ❌ HEADER-WINDOW — '%s' (line %d) ends at char %d, past %s's %d-char header window, so "
                           "it is not read. Move it above char %d (ORCH-PREFIRE-PARSE-HAZARDS-1)"
                           % (raw.strip()[:60], n, end, reader, window, window))
                break
    return out


# [MED-DOSAGE-TRUTH-1] retro S7-CORE-78 fix 3, George 2026-12-10 15:55 ET "G1-5 Aligned" (G-1). The SAF-1 escape: the
# shared Sig parser stored "twice weekly" as once weekly and "mg/24 hr" as a dose; Lane HRT's tests asserted the order
# existed and its text, never the stored dosage, and no gate caught it (George's Edge persona did, 17:06 12-09). A
# brief whose ALLOWED FILES touch prescribing now names a test that asserts the STORED doseAndRate + timing + route
# against the Sig — `## Med-dosage truth test: <test file>[, <test file>…]` — or prefire refuses it, with the rule id.
# Data in prefire_med_dosage_paths.json (the paths, derived from the code; the writer markers; from_row). An unreadable
# file refuses (fails closed) only a brief the rule could apply to. PREFIRE_MED_DOSAGE=off skips it, said on every fire.
MED_PATHS = Path(__file__).resolve().parent / "prefire_med_dosage_paths.json"    # tests patch it
MED_ENV = "PREFIRE_MED_DOSAGE"
MED_RULE = "MED-DOSAGE-TRUTH"
MED_FAIL_CLOSED_REPOS = (None, "clinical-mp")    # an unreadable data file refuses these briefs; others are not judged
MED_RULING = "George 2026-12-10 15:55 ET \"G1-5 Aligned\" (G-1), retro S7-CORE-78 fix 3, SAF-1 escape"
_MED_LINE = re.compile(r'^##[ \t]*Med-dosage truth test:[ \t]*(?P<text>.*?)[ \t]*$', re.MULTILINE | re.IGNORECASE)
_PATCH_REF = re.compile(r'(?:~|/home/[\w.-]+)/_eos/[^\s`\'"()\[\]|,;]+?\.patch\b')


def med_off() -> bool:
    return os.environ.get(MED_ENV, "").strip().lower() == "off"


def _med_config() -> dict:
    """prefire_med_dosage_paths.json; raises ValueError naming what is wrong (the caller fails closed)."""
    try:
        data = json.loads(MED_PATHS.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError("%s unreadable (%s)" % (MED_PATHS.name, e)) from None
    if not isinstance(data, dict) or not isinstance(data.get("prescribing"), dict) \
            or not isinstance(data.get("from_row"), int):
        raise ValueError("%s has no 'prescribing' object or integer 'from_row'" % MED_PATHS.name)
    return data


def _at_target(repo: Optional[str], path: str) -> Optional[str]:
    """`path`'s text at the brief repo's merge target, or None (no repo, not there, git cannot answer)."""
    q = queue_repo(repo) if repo else None
    if q is None:
        return None
    return canon_assert.git(q.path, "show", "%s:%s" % (q.merge_target, path))


def _patch_added(filepath: Path, path: str) -> Optional[str]:
    """The lines the brief's patch adds to `path` (each `~/_eos/….patch` the brief names, and its '## Apply patch:'),
    or None when no named patch touches it."""
    text = _read(filepath)
    refs = [m.group(0) for m in _PATCH_REF.finditer(text)]
    applied = parse_apply(filepath)
    refs += [str(applied[0])] if applied else []
    for ref in refs:
        try:
            patch = Path(os.path.expanduser(ref)).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        added, inside = [], False
        for line in patch.splitlines():
            m = _DIFF_GIT.match(line)
            if m:
                inside = m.group(2) == path
            elif inside and line.startswith("+") and not line.startswith("+++"):
                added.append(line[1:])
        if added:
            return "\n".join(added)
    return None


def prescribing_paths(filepath: Path, paths: list[str], cfg: dict) -> list[str]:
    """Each ALLOWED FILES path that is prescribing: a `prescribing` glob of the brief's repo, or a non-test file whose
    text at the merge target carries a `writer_markers` regex; `skip` globs and test paths never are."""
    repo = queue_header(filepath).get("repo")
    globs = cfg["prescribing"].get(repo) or []
    skip = [g for g in cfg.get("skip") or [] if isinstance(g, str)]
    markers = [re.compile(m) for m in cfg.get("writer_markers") or [] if isinstance(m, str)]
    out = []
    for p in paths:
        if is_test_path(p) or any(path_matches(p, g) for g in skip):
            continue
        if any(path_matches(p, g) for g in globs):
            out.append(p)
            continue
        if markers and not any(c in p for c in "*?"):
            text = _at_target(repo, p)
            if text and any(m.search(text) for m in markers):
                out.append(p + " (writes MedicationRequest dosage at the merge target)")
    return out


def med_dosage_problems(filepath: Path) -> list[str]:
    """MED. [] when the rule does not apply or is met; else one 'MED ❌ MED-DOSAGE-TRUTH — …' line per problem."""
    if med_off():
        return []
    repo = queue_header(filepath).get("repo")
    try:
        cfg = _med_config()
    except ValueError as e:
        return ["MED ❌ %s — %s; the check cannot judge this brief (fails closed)" % (MED_RULE, e)] \
            if repo in MED_FAIL_CLOSED_REPOS else []
    if repo not in cfg["prescribing"]:
        return []
    row = _kanban_row_number(filepath)
    if row is None or row < cfg["from_row"]:
        return []                                                     # A1 judges a missing row; older rows grandfathered
    paths = allowed_paths(filepath) or []
    hits = prescribing_paths(filepath, paths, cfg)
    if not hits:
        return []
    named = [t.strip(" `") for m in _MED_LINE.finditer(_read(filepath))
             for t in re.split(r"[,\s]+", _MD.sub("", m.group("text"))) if t.strip(" `")]
    if not named:
        return ["MED ❌ %s — ALLOWED FILES touch prescribing (%s) and no '## Med-dosage truth test: <test file>' line "
                "names a test that asserts the STORED doseAndRate + timing + route against the Sig (%s)"
                % (MED_RULE, _list(hits), MED_RULING)]
    need = [t for t in cfg.get("required_terms") or [] if isinstance(t, str)]
    out = []
    for t in named:
        if not is_test_path(t):
            out.append("MED ❌ %s — '%s' on the Med-dosage truth test line is not a test file" % (MED_RULE, t))
            continue
        text = _patch_added(filepath, t)
        where = "the lines this route's patch adds"
        if text is None:
            text, where = _at_target(repo, t), "the merge target"
        if text is None:
            out.append("MED ❌ %s — %s is neither added by a patch the brief names nor on %s's merge target"
                       % (MED_RULE, t, repo))
            continue
        missing = [w for w in need if not (re.search(r"sig", text, re.IGNORECASE) if w.lower() == "sig"
                                           else re.search(r"\b%s\b" % re.escape(w), text))]
        if missing:
            out.append("MED ❌ %s — %s (%s) never names %s: it does not assert the stored doseAndRate + timing + "
                       "route against the Sig" % (MED_RULE, t, where, ", ".join(missing)))
    return out


def med_dosage_summary(filepath: Path) -> Optional[str]:
    """The pass line, or None when the rule did not apply."""
    if med_off():
        return None
    try:
        cfg = _med_config()
    except ValueError:
        return None
    repo = queue_header(filepath).get("repo")
    row = _kanban_row_number(filepath)
    if repo not in cfg["prescribing"] or row is None or row < cfg["from_row"]:
        return None
    hits = prescribing_paths(filepath, allowed_paths(filepath) or [], cfg)
    if not hits:
        return None
    named = [m.group("text") for m in _MED_LINE.finditer(_read(filepath))]
    return "%s — prescribing paths %s; stored-dosage test %s" % (MED_RULE, _list(hits, 3), "; ".join(named))


# ── [PREFIRE-PIN-GREP-1] rule #8's grep half as code (weekly retro 12-04 → 12-11 §6 fix 2, §13 PIN-REACH) ───────────
# The test that breaks is one the author never ran: 8 of 9 such reds this week (1220, 1276, 1302, 1306, 1287, d3, sg2,
# t3r3) sat in a test file that holds a symbol, a literal or a module path the route's patch changed, and the brief's
# RULE #8 list never named it (L-668, L-707, L-719, L-734, L-743, L-745, L-775, L-778 — eight lessons, one check). At
# enqueue (`prefire.py --enqueue`; a queued brief is never set aside by it) prefire reads the patch(es) the brief names,
# takes every exported symbol on a removed / changed line, every removed string literal (>= 16 chars; not on an import
# line, not shaped like a module specifier — the gate's literal rule), the module path of every changed or deleted
# source file and every mock / fixture / seed helper the patch touches, and `git grep`s the brief repo's merge target
# under repos.yaml `pin_grep_roots` for TEST files holding one. Each test file hit (outside the patch itself) must be
# named on a line under `## RULE #8` — a re-pin or grant, or `<file> — not affected: <reason, >= 3 words>`. It runs no
# test (P-1). A term in more than `pin_grep_max_hits` (default 50) test files is too common to be a pin: not read,
# said. A repo with no `pin_grep_roots` and a brief naming no patch are not judged (said). A git grep that fails refuses
# (fails closed). PREFIRE_PIN_GREP=off skips it, said on every enqueue.
PIN_ENV = "PREFIRE_PIN_GREP"
PIN_RULE = "PREFIRE-PIN-GREP"
PIN_RULING = ('weekly retro 12-04→12-11 §6 fix 2 / §13 PIN-REACH, George 2026-12-11 "agree with recom" (RA-3); '
              'Roadmap v2-125 §4DC')
PIN_ROOTS_KEY = "pin_grep_roots"
PIN_MAX_HITS_KEY = "pin_grep_max_hits"
PIN_MAX_HITS_DEFAULT = 50
PIN_HELPER_GLOBS_KEY = "pin_grep_helper_globs"
PIN_HELPER_GLOBS_DEFAULT = ("**/__mocks__/**", "**/__fixtures__/**", "**/fixtures/**", "*fixture*", "*mock*",
                            "*harness*", "*seed*", "test-utils*", "**/testing/**")
PIN_TERMS_MAX = 400                         # terms read per brief — a cap on the grep's argument list, said when reached
PIN_SHOWN = 10                              # refusal lines named before "(+N more)"
_PIN_TEST_FILE = re.compile(r'(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(?:test|spec)\.[cm]?[jt]sx?)$')
_PIN_SOURCE = re.compile(r'\.(?:[cm]?[jt]sx?|py)$')
# [PIN-DOC-TEXT-1] (Kanban 2651; L-865; George 2026-12-25 20:31 ET Q98-44; RA-3): a changed document (docs/release-result-writers.md)
# is pinned by the tests that read it, and those name its file. WQL1 went red on 2026-12-18 in one that no pin list had named.
_PIN_DOC = re.compile(r'\.(?:mdx?|txt|rst)$', re.IGNORECASE)
_PIN_EXPORT = re.compile(r'^\s*export\s+(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?'
                         r'(?:function\s*\*?|const|let|var|class|type|interface|enum)\s+([A-Za-z_$][\w$]*)')
_PIN_EXPORT_LIST = re.compile(r'^\s*export\s+(?:type\s+)?\{([^}]*)\}')
_PIN_PY_SYMBOL = re.compile(r'^(?:async\s+def|def|class)\s+([A-Za-z_]\w*)|^([A-Z][A-Z0-9_]{2,})\s*(?::[^=\n]*)?=(?!=)')
_PIN_LITERAL = re.compile(r"""'([^'\\\n]{16,})'|"([^"\\\n]{16,})"|`([^`\\\n$]{16,})`""")
_PIN_IMPORT_LINE = re.compile(r"^\s*(?:import\b|from\s+\S+\s+import\b|export\b[^=;]*\bfrom\b)|\brequire\s*\(|"
                              r"\bimport\s*\(")
_PIN_SPECIFIER = re.compile(r"(?:@[\w.-]+/|\.{1,2}/)\S*|[\w.-]+(?:/[\w.@-]+)+")
_PIN_IDENT = re.compile(r'[A-Za-z_$][\w$]*')
_PIN_NOT_AFFECTED = re.compile(r'\bnot\s+affected\b', re.IGNORECASE)
_pin_cache: dict = {}
_PIN_ALL = [False]          # [PIN-LIST-ALL-1] `prefire.py --pins <brief>`: every PIN problem, uncapped


def pin_off() -> bool:
    return os.environ.get(PIN_ENV, "").strip().lower() == "off"


def _pin_glob(path: str, pattern: str) -> bool:
    """A glob with no '/' matches the file name anywhere; '**/x' the name too; 'dir/**' everything under dir."""
    import fnmatch
    pat = str(pattern).strip().strip("/")
    if not pat:
        return False
    name = path.rsplit("/", 1)[-1]
    if "/" not in pat:
        return fnmatch.fnmatchcase(name, pat)
    if pat.startswith("**/") and fnmatch.fnmatchcase(name, pat[3:]):
        return True
    return fnmatch.fnmatchcase(path, pat) or (pat.endswith("/**") and path.startswith(pat[:-3] + "/"))


def _pin_patch_texts(filepath: Path) -> list[str]:
    """The text of every patch the brief names (each `~/_eos/….patch`, and its '## Apply patch:'), readable ones."""
    text = _read(filepath)
    refs = [m.group(0) for m in _PATCH_REF.finditer(text)]
    applied = parse_apply(filepath)
    refs += [str(applied[0])] if applied else []
    out, seen = [], set()
    for ref in refs:
        p = Path(os.path.expanduser(ref))
        if p in seen:
            continue
        seen.add(p)
        try:
            out.append(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
    return out


# [PREFIRE-SYMBOL-PIN-GREP-1] dream DR-2026-12-13-2 (George 2026-12-13 06:34 ET "Aligned on all DRs"): three reds in
# one day (K4 "3 related ROS-Confirm fixtures", te9 1e3h H2, agent-write-gate-1 P-B5 on red main) sat in tests that pin a
# function's BEHAVIOUR by its name while the patch changed only its body — the declaration line never changed, so the
# exported-symbol term above never fired. A changed line's enclosing symbol is the hunk header's function context or the
# last exported declaration (TS/JS) / top-level def or class (python) above it in the same hunk; a top-level closing
# line ("}" / "};") or, in python, any other top-level line ends it. Blank, comment-only and import lines name no body.
PIN_BODIES_ENV = "PREFIRE_PIN_BODIES"
PIN_BODY_MAX_HITS_KEY = "pin_grep_body_max_hits"
PIN_BODY_MAX_HITS_DEFAULT = 25              # a body term in more test files than this is too common to be a pin
_HUNK_CONTEXT = re.compile(r'^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@ ?(.*)$')
_PIN_PY_DEF = re.compile(r'^(?:async\s+def|def|class)\s+([A-Za-z_]\w*)')
_PIN_TOP_END = re.compile(r'^[}\])]+[\s;,)]*$')
_PIN_NO_BODY = re.compile(r'^\s*(?:$|//|/\*|\*|#)')


def pin_bodies_off() -> bool:
    return os.environ.get(PIN_BODIES_ENV, "").strip().lower() == "off"


def _pin_decl(body: str, py: bool) -> Optional[str]:
    """The exported TS/JS symbol (or, for python, the top-level def / class) `body` declares, else None."""
    m = (_PIN_PY_DEF if py else _PIN_EXPORT).match(body or "")
    return next((g for g in m.groups() if g), None) if m else None


def _pin_top_end(body: str, py: bool) -> bool:
    """A top-level line that ends the enclosing symbol."""
    if py:
        return bool(body) and not body[0].isspace() and not body.startswith(("#", "@", ")", "]", "}"))
    return bool(_PIN_TOP_END.match(body))


def pin_patch_changes(text: str) -> dict:
    """{path: {"kind": added | deleted | modified, "minus": [removed line bodies], "bodies": [symbols whose body a
    changed line sits in]}} of a git patch; a rename's old path is 'deleted'."""
    out: dict = {}
    cur = None
    py = False
    enclosing = None
    for line in text.splitlines():
        m = _DIFF_GIT.match(line)
        if m:
            cur = out.setdefault(m.group(2), {"kind": "modified", "minus": [], "bodies": []})
            py, enclosing = m.group(2).endswith(".py"), None
            continue
        if cur is None:
            continue
        if line.startswith("new file mode"):
            cur["kind"] = "added"
        elif line.startswith("deleted file mode"):
            cur["kind"] = "deleted"
        elif line.startswith("rename from "):
            out.setdefault(line[len("rename from "):].strip(), {"kind": "deleted", "minus": [], "bodies": []})
        elif line.startswith("@@"):
            hm = _HUNK_CONTEXT.match(line)
            enclosing = _pin_decl(hm.group(1), py) if hm else None
        elif line.startswith("---") or line.startswith("+++"):
            continue
        elif line.startswith(("-", "+", " ")):
            body = line[1:]
            if line.startswith("-"):
                cur["minus"].append(body)
            decl = _pin_decl(body, py)
            if decl is not None:
                if not line.startswith("-"):
                    enclosing = decl
                continue
            if line.startswith(" "):
                if _pin_top_end(body, py):
                    enclosing = None
                continue
            if py and _pin_top_end(body, py):
                enclosing = None
                continue
            if enclosing and not _PIN_NO_BODY.match(body) and not _PIN_IMPORT_LINE.search(body) \
                    and enclosing not in cur["bodies"]:
                cur["bodies"].append(enclosing)
            if not py and line.startswith("+") and _pin_top_end(body, py):
                enclosing = None
    return out


def pin_terms(changes: dict, helper_globs=PIN_HELPER_GLOBS_DEFAULT) -> tuple[dict, dict]:
    """({symbol: why} — read as whole words, {text: why} — read as fixed text) for `changes` (pin_patch_changes)."""
    words: dict = {}
    fixed: dict = {}
    for path, c in sorted(changes.items()):
        if _PIN_TEST_FILE.search(path):
            continue                                                  # a test the patch changes is the patch's own
        helper = any(_pin_glob(path, g) for g in helper_globs)
        if _PIN_DOC.search(path) and not helper:                      # [PIN-DOC-TEXT-1]
            if c["kind"] != "added":
                fixed.setdefault(posixpath.basename(path), "%s: document changed (a test that names it reads its text)" % path)
            continue
        if not (_PIN_SOURCE.search(path) or helper):
            continue
        py = path.endswith(".py")
        for body in c["minus"]:
            m = (_PIN_PY_SYMBOL if py else _PIN_EXPORT).match(body)
            if m:
                name = next(g for g in m.groups() if g)
                words.setdefault(name, "%s: exported symbol `%s` changed" % (path, name))
            ml = None if py else _PIN_EXPORT_LIST.match(body)
            if ml:
                for part in ml.group(1).split(","):
                    name = part.split(" as ")[-1].strip()
                    if _PIN_IDENT.fullmatch(name) and name not in ("default", "type"):
                        words.setdefault(name, "%s: exported symbol `%s` changed" % (path, name))
            if _PIN_IMPORT_LINE.search(body):
                continue
            for lm in _PIN_LITERAL.finditer(body):
                lit = next(g for g in lm.groups() if g)
                if lit.strip() and not _PIN_SPECIFIER.fullmatch(lit):
                    fixed.setdefault(lit, "%s: removed literal %r" % (path, lit[:40]))
        if c["kind"] == "added":
            continue                                                  # a new module has no reader yet
        if not pin_bodies_off():                                      # [PREFIRE-SYMBOL-PIN-GREP-1]
            for name in c.get("bodies", []):
                words.setdefault(name, "%s: body of `%s` changed" % (path, name))
        stem = posixpath.splitext(posixpath.basename(path))[0]
        parent = posixpath.basename(posixpath.dirname(path))
        if py:
            for t in ("import %s" % stem, "from %s import" % stem):
                fixed.setdefault(t, "%s: module `%s` changed (imported by name)" % (path, stem))
            continue
        if stem == "index" and parent:
            stem, parent = parent, posixpath.basename(posixpath.dirname(posixpath.dirname(path)))
        tail = "%s/%s" % (parent, stem) if parent else stem
        what = " — a mock / fixture / seed helper" if helper else ""
        fixed.setdefault(tail, "%s: module `%s` changed%s (an import / `import(` / vi.mock of it)"
                         % (path, tail, what))
        for q in ("'", '"'):                                       # a relative specifier ending in it
            fixed.setdefault("/%s%s" % (stem, q), "%s: module `%s` changed%s (a specifier ending in /%s)"
                             % (path, tail, what, stem))
    return words, fixed


# ── [PIN-SPECIFIER-RESOLVE-1] S7-CORE-83 Lane B: LAK1 (00lak1) was refused on 17 care-gap tests because its patch changed
# src/lib/outreach/scheduler.ts and they import src/lib/cds/care-gaps/scheduler — the "/scheduler'" suffix term matched a
# DIFFERENT module. A suffix-specifier hit now counts only when one of the test's specifiers ending in /<stem> resolves to a
# changed module: a relative specifier is resolved from the test's own folder (.ts/.tsx/.js/.jsx/.mts/.cts/.mjs/.cjs, or
# <dir>/index.*), `@/x` as `src/x` and a repo-root path (`src/…`, `server/…`, `sit/…`, `scripts/…`) as written; any other
# (a package, an unknown alias) cannot be resolved here, so it still counts (fails closed). Only ever NARROWS: a term's
# "too common" cut is taken on its count before resolving, so no hit hidden today is newly named.
# PREFIRE_PIN_RESOLVE=off restores the plain suffix match (said in the summary).
PIN_RESOLVE_ENV = "PREFIRE_PIN_RESOLVE"
_PIN_SPEC_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")
_PIN_SPEC_ROOTS = ("src/", "server/", "sit/", "scripts/")


def pin_resolve_off() -> bool:
    return os.environ.get(PIN_RESOLVE_ENV, "").strip().lower() == "off"


def pin_specifier_targets(changes: dict, helper_globs=PIN_HELPER_GLOBS_DEFAULT) -> dict:
    """{suffix term ("/<stem>'" and '/<stem>"'): {changed module paths it stands for}} — the same modules pin_terms gives a
    suffix term (a changed, not added, non-test source or helper file; not python)."""
    out: dict = {}
    for path, c in sorted(changes.items()):
        if _PIN_TEST_FILE.search(path) or c["kind"] == "added" or path.endswith(".py"):
            continue
        if not (_PIN_SOURCE.search(path) or any(_pin_glob(path, g) for g in helper_globs)):
            continue
        stem = posixpath.splitext(posixpath.basename(path))[0]
        if stem == "index" and posixpath.basename(posixpath.dirname(path)):
            stem = posixpath.basename(posixpath.dirname(path))
        for q in ("'", '"'):
            out.setdefault("/%s%s" % (stem, q), set()).add(path)
    return out


def pin_specifier_reaches(test_file: str, text: str, term: str, targets: set) -> bool:
    """Does a specifier in `text` (the test file's source) that ends in `term` reach one of `targets`? A relative one is
    resolved from the test's folder; any non-relative one counts (cannot be resolved here — fails closed)."""
    q = term[-1]
    stem = term[1:-1]
    found = False
    for m in re.finditer(r"%s([^%s\n]*/%s)%s" % (re.escape(q), re.escape(q), re.escape(stem), re.escape(q)), text):
        found = True
        spec = m.group(1)
        if spec.startswith("."):
            base = posixpath.normpath(posixpath.join(posixpath.dirname(test_file), spec))
        elif spec.startswith("@/"):
            base = posixpath.normpath("src/" + spec[2:])
        elif spec.startswith(_PIN_SPEC_ROOTS):
            base = posixpath.normpath(spec)
        else:
            return True
        cands = {base} | {base + e for e in _PIN_SPEC_EXTS} | {base + "/index" + e for e in _PIN_SPEC_EXTS}
        if cands & targets:
            return True
    return not found          # the grep hit a line the regex cannot read as a specifier: keep it (fails closed)


def _pin_grep(project: Path, ref: str, roots: list, terms: list, word: bool) -> dict:
    """{term: {test files at `ref` under `roots` holding it}} — one `git grep -F` for all `terms`, each matching line
    then read for every term (`-o` prints only the leftmost of overlapping terms: 'clinical/due' hid "/due'", so a
    term's file count came short). Raises OSError when git cannot answer (exit other than 0 / 1). Git is read
    through canon_assert, prefire's one git reader (tests/test_depends_on.py::test_no_second_git_reader): `git`
    gives stdout on exit 0, `_git_rc` tells exit 1 (no hit) from a failure."""
    if not terms:
        return {}
    if not (Path(project) / ".git").exists():
        raise OSError("git grep: %s is not a git checkout" % project)
    args = ["grep", "-I", "-F"] + (["-w"] if word else [])
    for t in terms:
        args += ["-e", t]
    args += [ref, "--"] + list(roots)
    stdout = canon_assert.git(Path(project), *args)
    if stdout is None:
        rc = canon_assert._git_rc(Path(project), *args)
        if rc != 1:
            raise OSError("git grep exit %d at %s" % (rc, ref))
        stdout = ""
    out: dict = {}
    prefix = ref + ":"
    found = [(t, re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(t)) if word else None) for t in terms]
    for line in stdout.splitlines():
        line = line[len(prefix):] if line.startswith(prefix) else line
        path, sep, body = line.partition(":")
        if not (sep and _PIN_TEST_FILE.search(path)):
            continue
        for t, rx in found:
            if (rx.search(body) if rx is not None else t in body):
                out.setdefault(t, set()).add(path)
    return out


def _pin_rule8_lines(filepath: Path) -> list[str]:
    text = _HTML_NOTE.sub(lambda m: "\n" * m.group(0).count("\n"), _read(filepath))
    return _section(text, _RULE8_HEADING, every=True, fence=_GRANT_FENCE) or []


def _pin_named(f: str, lines: list[str]) -> Optional[bool]:
    """True: a line under RULE #8 names `f` (not a bare 'not affected'); False: only 'not affected' lines with no
    reason (< 3 words after) name it; None: no line names it."""
    named = [l for l in lines if f in l or posixpath.basename(f) in l]
    if not named:
        return None
    for l in named:
        m = _PIN_NOT_AFFECTED.search(l)
        if m is None or len(_WORD.findall(_MD.sub("", l[m.end():]))) >= 3:
            return True
    return False


def pin_grep_judge(filepath: Path) -> tuple[list[str], Optional[str]]:
    """PIN. (problems, summary): problems are 'PIN ❌ PREFIRE-PIN-GREP — …' lines; summary is '✅ …' or '— not
    judged: …', None when off. Cached per brief file and mtime."""
    if pin_off():
        return [], None
    try:
        key = (str(filepath), filepath.stat().st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _pin_cache:
        return _pin_cache[key]
    res = _pin_judge(filepath)
    if key is not None:
        _pin_cache[key] = res
    return res


def _pin_judge(filepath: Path) -> tuple[list[str], Optional[str]]:
    repo = queue_header(filepath).get("repo")
    entry = _repo_entry(repo)
    roots = entry.get(PIN_ROOTS_KEY)
    if roots is None:
        return [], "— not judged: repos.yaml has no %s for repo %s" % (PIN_ROOTS_KEY, repo or "(none)")
    if not (isinstance(roots, list) and roots and all(isinstance(r, str) and r.strip() for r in roots)):
        return ["PIN ❌ %s — repos.yaml %s.%s is not a list of folders (%r); the check cannot judge this brief "
                "(fails closed; %s=off skips it, said)" % (PIN_RULE, repo, PIN_ROOTS_KEY, roots, PIN_ENV)], None
    patches = _pin_patch_texts(filepath)
    if not patches:
        return [], ("— not judged: the brief names no readable patch (`~/_eos/….patch` or '## Apply patch:'); the "
                    "route gate's related set is the check")
    q = queue_repo(repo)
    if q is None:
        return ["PIN ❌ %s — repo %s is not in repos.yaml `repos:`; the check cannot judge this brief (fails closed)"
                % (PIN_RULE, repo)], None
    changes: dict = {}
    for t in patches:
        for path, c in pin_patch_changes(t).items():
            have = changes.setdefault(path, {"kind": c["kind"], "minus": [], "bodies": []})
            have["minus"] += c["minus"]
            have["bodies"] += [b for b in c.get("bodies", []) if b not in have["bodies"]]
    globs = entry.get(PIN_HELPER_GLOBS_KEY)
    globs = globs if isinstance(globs, list) and globs else PIN_HELPER_GLOBS_DEFAULT
    words, fixed = pin_terms(changes, globs)
    maxh = entry.get(PIN_MAX_HITS_KEY)
    maxh = maxh if isinstance(maxh, int) and not isinstance(maxh, bool) and maxh > 0 else PIN_MAX_HITS_DEFAULT
    bmax = entry.get(PIN_BODY_MAX_HITS_KEY)
    bmax = bmax if isinstance(bmax, int) and not isinstance(bmax, bool) and bmax > 0 else PIN_BODY_MAX_HITS_DEFAULT
    body_only = {t for t, w in words.items() if ": body of `" in w}      # [PREFIRE-SYMBOL-PIN-GREP-1]
    w_terms, f_terms = list(words), list(fixed)
    capped = len(w_terms) + len(f_terms) > PIN_TERMS_MAX
    w_terms = w_terms[:PIN_TERMS_MAX]
    f_terms = f_terms[:max(0, PIN_TERMS_MAX - len(w_terms))]
    try:
        hits = _pin_grep(q.path, q.merge_target, roots, w_terms, True)
        for t, fs in _pin_grep(q.path, q.merge_target, roots, f_terms, False).items():
            hits.setdefault(t, set()).update(fs)
    except Exception as e:   # noqa: BLE001 — git missing, a timeout, a bad ref: fail closed, said
        return ["PIN ❌ %s — git grep at %s's %s failed (%s: %s); the check cannot judge this brief (fails closed; "
                "%s=off skips it, said)" % (PIN_RULE, repo, q.merge_target, type(e).__name__, e, PIN_ENV)], None
    resolved_away = 0                                                   # [PIN-SPECIFIER-RESOLVE-1]
    before = {t: len(fs - set(changes)) for t, fs in hits.items()}      # the "too common" cut stays on this count
    if not pin_resolve_off():
        spec = pin_specifier_targets(changes, globs)
        texts = canon_assert.files_at(Path(q.path), q.merge_target,          # [PREFIRE-READ-ONCE-1]
                                      sorted(set().union(*(fs for t, fs in hits.items() if t in spec))))
        for term in [t for t in hits if t in spec]:
            keep = set()
            for f in hits[term]:
                text = texts[f]
                if text is None or pin_specifier_reaches(f, text, term, spec[term]):
                    keep.add(f)
                else:
                    resolved_away += 1
            hits[term] = keep
    why = {**fixed, **words}
    in_patch = set(changes)
    per_file: dict = {}
    common = []
    for term in sorted(hits):
        files = hits[term] - in_patch
        if not files:
            continue
        if before.get(term, len(files)) > (min(maxh, bmax) if term in body_only else maxh):
            common.append("%r in %d" % (term[:40], before.get(term, len(files))))
            continue
        for f in files:
            per_file.setdefault(f, []).append(why.get(term, term))
    lines = _pin_rule8_lines(filepath)
    problems = []
    for f in sorted(per_file):
        named = _pin_named(f, lines)
        if named is True:
            continue
        reasons = "; ".join(sorted(set(per_file[f]))[:3]) + (" …" if len(set(per_file[f])) > 3 else "")
        if named is None:
            problems.append("PIN ❌ %s — %s holds what this route's patch changes (%s) and no line under '## RULE #8' "
                            "names it: re-pin it (a GRANT) or write '`%s` — not affected: <reason>' (%s)"
                            % (PIN_RULE, f, reasons, f, PIN_RULING))
        else:
            problems.append("PIN ❌ %s — %s is marked 'not affected' under '## RULE #8' with no reason (write >= 3 "
                            "words after it; it holds %s)" % (PIN_RULE, f, reasons))
    if len(problems) > PIN_SHOWN and not _PIN_ALL[0]:
        problems = problems[:PIN_SHOWN] + ["PIN ❌ %s — (+%d more test file(s) the same way; `python3 prefire.py "
                                           "--pins <brief>` lists every one)" % (PIN_RULE, len(problems) - PIN_SHOWN)]
    said = ("✅ %s — %d term(s) read at %s %s (%d symbol(s), %d literal / module text(s)%s); %d test file(s) hold one, "
            "each named under RULE #8" % (PIN_RULE, len(w_terms) + len(f_terms), repo, q.merge_target, len(w_terms),
                                          len(f_terms), ", capped at %d" % PIN_TERMS_MAX if capped else "",
                                          len(per_file)))
    if pin_bodies_off():
        said += "; %s=off: body-changed symbols not read" % PIN_BODIES_ENV
    if resolved_away:                                                   # [PIN-SPECIFIER-RESOLVE-1]
        said += "; %d specifier hit(s) resolved to another module, not read" % resolved_away
    if pin_resolve_off():
        said += "; %s=off: suffix specifiers not resolved" % PIN_RESOLVE_ENV
    if common:
        said += "; %d term(s) too common to be a pin (> %s %d): %s" % (
            len(common), PIN_MAX_HITS_KEY, maxh, ", ".join(common[:3]) + (" …" if len(common) > 3 else ""))
        if body_only:
            said += " (a body-changed symbol: > %s %d)" % (PIN_BODY_MAX_HITS_KEY, bmax)
    return problems, (None if problems else said)


# ── [PREFIRE-DRY-TSC-SERVER-1] dream DR-2026-12-13-1: a lean dry run still runs the server type-check ───────────────
# Rule (t) — "the lean dry run runs `tsc -p server` too" — broke three times as text (L-600 1113 STOP, L-639 1141b
# FAIL, agf 12-13 STOP(BLOCKED-PATCH) that kept main red ~2.5 h: an import in src/lib pulled 76 browser-only files into
# the server graph, and the dry run had run the root tsc only). At enqueue a brief on a repo whose repos.yaml block has
# `dry_required_runs` (a list of {name, pattern}) must show, in its '## DRY RUN (pasted)' block, each run passing: a line
# matching the run's pattern (case-insensitive) followed, before the next ' · ' or ';', by exit 0 / rc 0 / 0 errors.
# No lean exemption. A malformed key fails closed. PREFIRE_DRY_REQUIRED=off skips it, said on every enqueue.
DRYREQ_ENV = "PREFIRE_DRY_REQUIRED"
DRYREQ_KEY = "dry_required_runs"
DRYREQ_RULE = "PREFIRE-DRY-TSC-SERVER"
DRYREQ_RULING = ('dream DR-2026-12-13-1 (rule (t); L-600, L-639, agf 2026-12-13), George 2026-12-13 06:34 ET '
                 '"Aligned on all DRs"')
_DRYREQ_PASS = re.compile(r'\b(?:exit(?:\s+code)?|rc|returncode)\s*[:=]?\s*0\b|\b0\s+errors?\b', re.IGNORECASE)
_DRYREQ_STOP = re.compile(r'\s·\s|;')


def dry_required_off() -> bool:
    return os.environ.get(DRYREQ_ENV, "").strip().lower() == "off"


def dry_required_problems(filepath: Path) -> list[str]:
    """DRYREQ. [] when off, when the brief's repo has no `dry_required_runs`, or when every named run shows passing in
    the DRY RUN block; else one 'DRYREQ ❌ …' line per missing run (or one for a malformed key — fails closed)."""
    if dry_required_off():
        return []
    repo = queue_header(filepath).get("repo")
    runs = _repo_entry(repo).get(DRYREQ_KEY)
    if runs is None:
        return []
    if not (isinstance(runs, list) and runs and all(isinstance(r, dict) and isinstance(r.get("name"), str)
                                                    and isinstance(r.get("pattern"), str) and r["name"].strip()
                                                    and r["pattern"].strip() for r in runs)):
        return ["DRYREQ ❌ %s — repos.yaml %s.%s is not a list of {name, pattern} (%r); the check cannot judge this "
                "brief (fails closed; %s=off skips it, said)" % (DRYREQ_RULE, repo, DRYREQ_KEY, runs, DRYREQ_ENV)]
    lines = [l for block in dry_run_blocks(_read(filepath)) for _, l in block]
    out = []
    for r in runs:
        try:
            pat = re.compile(r["pattern"], re.IGNORECASE)
        except re.error as e:
            out.append("DRYREQ ❌ %s — repos.yaml %s.%s pattern for %r does not compile (%s); fails closed"
                       % (DRYREQ_RULE, repo, DRYREQ_KEY, r["name"], e))
            continue
        ok = False
        for l in lines:
            for m in pat.finditer(l):
                tail = _DRYREQ_STOP.split(l[m.end():], maxsplit=1)[0]
                if _DRYREQ_PASS.search(tail):
                    ok = True
                    break
            if ok:
                break
        if not ok:
            out.append("DRYREQ ❌ %s — the '## DRY RUN (pasted)' block shows no passing `%s` run (a line matching /%s/ "
                       "and then exit 0 / rc 0 / 0 errors): a lean dry run still runs it, through the heavy-leg runner (%s; "
                       "%s=off skips it, said)" % (DRYREQ_RULE, r["name"], r["pattern"], DRYREQ_RULING, DRYREQ_ENV))
    return out


# ── [PREFIRE-AGENT-GATE-RUN-1] a shared-writer change shows the agent-gate tests passing in its dry run ───────────────
# S7-CORE-82 OPX-5 escaped gate "agent-gate tests for shared writers"; L-802: the e9r–e12 practice-stamp ask sat in
# writers under src/lib that the agent daemon also calls, passed four route gates and turned main red ~1 h 49 m
# (agent-write-gate-1 P-B5) — no dry run had run the agent-gate tests. A repo's repos.yaml block may list
# `dry_required_runs_when`: runs like `dry_required_runs`, each with `paths` (globs, read as the PIN helper globs are).
# A run is required only when the brief's patch touches a non-test file under one of its paths; it then must show
# passing in the '## DRY RUN (pasted)' block exactly as DRYREQ reads a run. No readable patch ⇒ not judged (the route
# gate's related set is the check). A malformed key fails closed. PREFIRE_DRY_REQUIRED=off or
# PREFIRE_AGENT_GATE_RUN=off skips it.
DRYWHEN_ENV = "PREFIRE_AGENT_GATE_RUN"
DRYWHEN_KEY = "dry_required_runs_when"
DRYWHEN_RULE = "PREFIRE-AGENT-GATE-RUN"
DRYWHEN_RULING = ('S7-CORE-82 OPX-5 gate missing (agent-gate tests for shared writers), L-802; RA-3 (George '
                  '2026-11-28 10:13 ET "yes on ra 1-8": a change that only adds a check)')


def _floor_patch_lines(text: str) -> dict:
    """{path: {"kind": added | deleted | modified, "plus": [added line bodies], "minus": [removed line bodies]}}."""
    out: dict = {}
    cur = None
    for line in text.splitlines():
        m = _DIFF_GIT.match(line)
        if m:
            cur = out.setdefault(m.group(2), {"kind": "modified", "plus": [], "minus": []})
            continue
        if cur is None:
            continue
        if line.startswith("new file mode"):
            cur["kind"] = "added"
        elif line.startswith("deleted file mode"):
            cur["kind"] = "deleted"
        elif line.startswith("---") or line.startswith("+++"):
            continue
        elif line.startswith("+"):
            cur["plus"].append(line[1:])
        elif line.startswith("-"):
            cur["minus"].append(line[1:])
    return out


def _floor_changes(filepath: Path) -> Optional[dict]:
    """The merged _floor_patch_lines of every readable patch the brief names; None when it names none."""
    texts = _pin_patch_texts(filepath)
    if not texts:
        return None
    out: dict = {}
    for t in texts:
        for path, c in _floor_patch_lines(t).items():
            have = out.setdefault(path, {"kind": c["kind"], "plus": [], "minus": []})
            have["plus"] += c["plus"]
            have["minus"] += c["minus"]
    return out


def dry_required_when_problems(filepath: Path) -> list[str]:
    """DRYWHEN. [] when off, when the repo has no `dry_required_runs_when`, when no patch is readable, or when every
    run the patch's paths call for shows passing in the DRY RUN block; else one 'DRYWHEN ❌ …' line per missing run."""
    return dry_required_when_due(filepath)[1]


def dry_required_when_due(filepath: Path) -> tuple[list[dict], list[str], list[str]]:
    """[FINISH-DRYWHEN-AUTOLEG-1] the one DRYWHEN predicate: (due, problems, errors). `due`: one {name, pattern, why,
    shown} per configured run the patch's paths call for (`shown`: the DRY RUN block already shows it passing);
    `problems`: the 'DRYWHEN ❌ …' lines `dry_required_when_problems` returns (unchanged); `errors`: the config lines
    among them (malformed key, a pattern that does not compile). `scripts/finish_route.py` reads it through
    `prefire.py --drywhen-due <brief>` and runs a due run itself before step 4 — one predicate for both."""
    if dry_required_off() or os.environ.get(DRYWHEN_ENV, "").strip().lower() == "off":
        return [], [], []
    repo = queue_header(filepath).get("repo")
    runs = _repo_entry(repo).get(DRYWHEN_KEY)
    if runs is None:
        return [], [], []
    if not (isinstance(runs, list) and runs and all(
            isinstance(r, dict) and isinstance(r.get("name"), str) and r["name"].strip()
            and isinstance(r.get("pattern"), str) and r["pattern"].strip()
            and isinstance(r.get("paths"), list) and r["paths"]
            and all(isinstance(p, str) and p.strip() for p in r["paths"]) for r in runs)):
        bad = ("DRYWHEN ❌ %s — repos.yaml %s.%s is not a list of {name, pattern, paths} (%r); the check cannot judge "
               "this brief (fails closed; %s=off skips it, said)" % (DRYWHEN_RULE, repo, DRYWHEN_KEY, runs, DRYWHEN_ENV))
        return [], [bad], [bad]
    changes = _floor_changes(filepath)
    if changes is None:
        return [], [], []
    touched = sorted(p for p in changes if not is_test_path(p) and not _PIN_TEST_FILE.search(p))
    lines = [l for block in dry_run_blocks(_read(filepath)) for _, l in block]
    out, due, errors = [], [], []
    for r in runs:
        why = [p for p in touched if any(_pin_glob(p, g) for g in r["paths"])]
        if not why:
            continue
        try:
            pat = re.compile(r["pattern"], re.IGNORECASE)
        except re.error as e:
            bad = ("DRYWHEN ❌ %s — repos.yaml %s.%s pattern for %r does not compile (%s); fails closed"
                   % (DRYWHEN_RULE, repo, DRYWHEN_KEY, r["name"], e))
            out.append(bad)
            errors.append(bad)
            continue
        ok = any(_DRYREQ_PASS.search(_DRYREQ_STOP.split(l[m.end():], maxsplit=1)[0])
                 for l in lines for m in pat.finditer(l))
        due.append({"name": r["name"], "pattern": r["pattern"], "why": why, "shown": ok})
        if not ok:
            out.append("DRYWHEN ❌ %s — the patch changes %s (under %s), so the '## DRY RUN (pasted)' block must show "
                       "a passing `%s` run (a line matching /%s/ and then exit 0 / rc 0 / 0 errors) (%s; %s=off skips "
                       "it, said)" % (DRYWHEN_RULE, _list(why, 3), ", ".join(r["paths"]), r["name"], r["pattern"],
                                      DRYWHEN_RULING, DRYWHEN_ENV))
    return due, out, errors


# ── [PREFIRE-MEMBER-POLICY-SIT-SWEEP-1] L-847: a member-policy source change runs every policy-building test in source mode ─
# MPR1 (clinical-mp d11ecf5f, merged eda5ce96 2026-12-16 16:49) changed src/lib/release/member-access-policy.ts and
# scripts/gen-member-allowlist.ts; sit/integration/member-revinclude-audit.integration.test.ts builds a test copy of
# buildMemberAccessPolicy() and went red at main (ORF1, Kanban 1845) — the dry run never ran it in source mode. A repo's
# repos.yaml block may carry `member_policy_sweep` {sources: [globs], symbol: <name>, roots: [dirs], mode: <text>}. At
# enqueue (and --draft) a brief whose patch changes a non-test file matching a `sources` glob, or a non-test file under
# `roots` holding `symbol` at the merge target, must show in its '## DRY RUN (pasted)' block a line carrying `mode`
# (the source-mode switch) and name every test file under `roots` that holds `symbol` — at the merge target or on a line
# the patch adds — by path or file name. No readable patch ⇒ not judged, said. A malformed key or a git failure fails
# closed. PREFIRE_MEMBER_POLICY_SWEEP=off skips it, said on every enqueue. RA-3: it only adds a refusal.
MPSWEEP_ENV = "PREFIRE_MEMBER_POLICY_SWEEP"
MPSWEEP_KEY = "member_policy_sweep"
MPSWEEP_RULE = "PREFIRE-MEMBER-POLICY-SIT-SWEEP"
MPSWEEP_RULING = ('L-847 (MPR1 eda5ce96 -> member-revinclude-audit red at main, ORF1 Kanban 1845); George 2026-12-16 '
                  '21:41 ET "agree with all recs"; RA-3')
MPSWEEP_SHOWN = 8
_MPSWEEP_SYMBOL = re.compile(r'^[A-Za-z_$][\w$]*$')


def mpsweep_off() -> bool:
    return os.environ.get(MPSWEEP_ENV, "").strip().lower() == "off"


def _mpsweep_cfg(raw) -> Optional[dict]:
    """The `member_policy_sweep` block, stripped, or None when it is malformed."""
    def strs(v) -> bool:
        return isinstance(v, list) and bool(v) and all(isinstance(x, str) and x.strip() for x in v)
    if not (isinstance(raw, dict) and strs(raw.get("sources")) and strs(raw.get("roots"))
            and isinstance(raw.get("symbol"), str) and _MPSWEEP_SYMBOL.match(raw["symbol"].strip())
            and isinstance(raw.get("mode"), str) and raw["mode"].strip()):
        return None
    return {"sources": [s.strip() for s in raw["sources"]], "roots": [r.strip().strip("/") for r in raw["roots"]],
            "symbol": raw["symbol"].strip(), "mode": raw["mode"].strip()}


def _mpsweep_source(path: str) -> bool:
    return not is_test_path(path) and not _PIN_TEST_FILE.search(path)


def _named_in(text: str, path: str) -> bool:
    """`path` or its file name stands in `text` as a whole name."""
    return any(re.search(r'(?<![\w.-])%s(?![\w.-])' % re.escape(t), text) for t in (path, path.rsplit("/", 1)[-1]))


def member_policy_sweep_judge(filepath: Path) -> tuple[list[str], Optional[str]]:
    """MPSWEEP. (problems, said): ([], None) when off, when the repo has no `member_policy_sweep` or when the patch
    touches no member policy source; a said line when no patch is readable or the rule is met; else 'MPSWEEP ❌ …'."""
    if mpsweep_off():
        return [], None
    repo = queue_header(filepath).get("repo")
    raw = _repo_entry(repo).get(MPSWEEP_KEY)
    if raw is None:
        return [], None
    cfg = _mpsweep_cfg(raw)
    if cfg is None:
        return ["MPSWEEP ❌ %s — repos.yaml %s.%s is not {sources: [globs], symbol: <name>, roots: [dirs], mode: <text>} "
                "(%r); the check cannot judge this brief (fails closed; %s=off skips it, said)"
                % (MPSWEEP_RULE, repo, MPSWEEP_KEY, raw, MPSWEEP_ENV)], None
    changes = _floor_changes(filepath)
    if changes is None:
        return [], "MPSWEEP — not judged: the brief names no readable patch (`~/_eos/….patch` or '## Apply patch:')"
    q = queue_repo(repo)
    if q is None:
        return ["MPSWEEP ❌ %s — repo %s is not in repos.yaml `repos:`; the check cannot judge this brief (fails closed)"
                % (MPSWEEP_RULE, repo)], None
    sym, roots = cfg["symbol"], cfg["roots"]
    try:
        out = _floor_git(q.path, "grep", "-l", "-I", "-F", "-e", sym, q.merge_target, "--", *roots)
    except Exception as e:   # noqa: BLE001 — git missing, a bad ref: fail closed, said
        return ["MPSWEEP ❌ %s — git grep at %s's %s failed (%s: %s); the check cannot judge this brief (fails closed; "
                "%s=off skips it, said)" % (MPSWEEP_RULE, repo, q.merge_target, type(e).__name__, e, MPSWEEP_ENV)], None
    prefix = q.merge_target + ":"
    held = {l[len(prefix):] if l.startswith(prefix) else l for l in out.splitlines() if l.strip()}
    deleted = {p for p, c in changes.items() if c["kind"] == "deleted"}
    touched = sorted(p for p in changes if _mpsweep_source(p)
                     and (any(_pin_glob(p, g) for g in cfg["sources"]) or p in held))
    if not touched:
        return [], None

    def under(p: str) -> bool:
        return any(p == r or p.startswith(r + "/") for r in roots)

    tests = {p for p in held if _PIN_TEST_FILE.search(p)}
    tests |= {p for p, c in changes.items() if _PIN_TEST_FILE.search(p) and under(p) and c["kind"] != "deleted"
              and any(sym in l for l in c["plus"])}
    tests = sorted(tests - deleted)
    text = _HTML_NOTE.sub(lambda m: "\n" * m.group(0).count("\n"), _read(filepath))
    dry = "\n".join(l for block in dry_run_blocks(text) for _, l in block)
    problems = []
    if cfg["mode"] not in dry:
        problems.append("MPSWEEP ❌ %s — the patch changes the member policy source (%s), so the '## DRY RUN (pasted)' "
                        "block must show a source-mode run (a line carrying `%s`) of every test that builds from %s() "
                        "(%d at %s) (%s; %s=off skips it, said)" % (MPSWEEP_RULE, _list(touched, 3), cfg["mode"], sym,
                                                                    len(tests), q.merge_target, MPSWEEP_RULING,
                                                                    MPSWEEP_ENV))
    missing = [t for t in tests if not _named_in(dry, t)]
    if missing:
        problems.append("MPSWEEP ❌ %s — %d of %d test file(s) that build from %s() are not named in the '## DRY RUN "
                        "(pasted)' block's source-mode run: %s (each by path or file name; `git grep -l %s %s -- %s`)"
                        % (MPSWEEP_RULE, len(missing), len(tests), sym, _list(missing, MPSWEEP_SHOWN), sym,
                           q.merge_target, " ".join(roots)))
    if problems:
        return problems, None
    return [], ("✅ %s — policy source %s; the source-mode run (`%s`) names all %d test file(s) that build from %s()"
                % (MPSWEEP_RULE, _list(touched, 3), cfg["mode"], len(tests), sym))


# ── [PREFIRE-UI-FLOW-T1-DRIVER-1] L-848: a patch changing words or selectors the pilot T1 driver clicks names its step ──
# f0720a86 (K4 c, 2026-12-12) made a proposal's Dismiss two-step ("Reason for dismissing" → "Confirm dismiss"); the
# pilot T1 driver still pressed Dismiss once, the sign step stalled in the "Proposed, not answered" interstitial and the
# pilot refresh rolled back 4× (12-14 … 12-16) until PPS1 (orchestrator 933cd20). A repo's repos.yaml block may carry
# `t1_driver_watch` {journey: <orchestrator path of pilot_t1.py>, driver: <path of pilot_t1_driver.mjs>, min_chars: N}.
# The watched terms are DERIVED at each run, never listed by hand: every constant `text` / `label` / `sel` an op dict in
# the journey's step methods (and the helpers they call, and module-level op tables they read) hands the driver — a
# selector read for its data-testid / placeholder / aria-label / has-text values — plus the data-testid and aria-label
# values and button-name lists of each driver op (`case '<op>':`) a step issues; each term mapped to its STEPS names.
# Terms with no letter, a template part (`${…}`) or fewer than `min_chars` characters are not watched; a term shorter
# than 8 characters counts only quoted or between JSX tags. At enqueue (and --draft) a brief whose patch adds or removes
# a non-test source line (.js/.ts/.jsx/.tsx/.json) holding a watched term gets a 'T1WATCH ⚠' warn line and is refused
# READY unless it carries a '## T1 driver:' line naming one of the hit steps (the step its T1 update covers) or saying
# "no T1 step touched". No readable patch ⇒ not judged, said. An unreadable journey / driver or a malformed key fails
# closed. PREFIRE_T1_DRIVER_WATCH=off skips it, said on every enqueue. RA-3: it only adds a refusal.
T1WATCH_ENV = "PREFIRE_T1_DRIVER_WATCH"
T1WATCH_KEY = "t1_driver_watch"
T1WATCH_RULE = "PREFIRE-UI-FLOW-T1-DRIVER"
T1WATCH_RULING = ('L-848 (f0720a86 K4 c two-step Dismiss -> pilot refresh rolled back 4x 12-14..12-16 until PPS1 '
                  '933cd20); George 2026-12-16 21:41 ET "agree with all recs"; RA-3')
T1WATCH_NONE = "no T1 step touched"
T1WATCH_SHOWN = 6
T1WATCH_SHORT = 8
ORCH_ROOT = Path(__file__).resolve().parent                     # where the journey / driver paths are read; tests patch it
_T1_LINE = re.compile(r'^##[ \t]*T1 driver:[ \t]*(?P<text>.*?)[ \t]*$', re.MULTILINE | re.IGNORECASE)
_T1_SEL_VALUE = re.compile(r'(?:data-testid|placeholder|aria-label)(?P<pre>[\^*$]?)=\\?["\']?(?P<v>[^"\'\]\\]+)'
                           r'|:has-text\(\s*["\'](?P<t>[^"\']+)["\']\s*\)')
_T1_DRIVER_CASE = re.compile(r"^\s*case\s+'(?P<op>[\w-]+)'\s*:", re.MULTILINE)
_T1_DRIVER_ARRAY = re.compile(r"\bof\s*\[(?P<items>[^\]]*)\]")
_T1_DRIVER_ITEM = re.compile(r"'([^'\n]+)'")
_T1_TRAIL = re.compile(r'[\s→▸…›>]+$')
_T1_TEMPLATE = re.compile(r'[${}]')
_T1_JS = re.compile(r'\.(?:[cm]?[jt]sx?|json)$')
_t1_cache: dict = {}


def t1watch_off() -> bool:
    return os.environ.get(T1WATCH_ENV, "").strip().lower() == "off"


def _t1_sel_terms(sel: str) -> list[tuple[str, bool]]:
    """[(term, is_prefix)] a selector names: its data-testid / placeholder / aria-label / has-text values; a generic
    CSS selector (`main textarea`) names none."""
    out = []
    for m in _T1_SEL_VALUE.finditer(sel):
        if m.group("t"):
            out.append((m.group("t"), False))
        else:
            out.append((m.group("v"), m.group("pre") in ("^", "*")))
    return out


def _t1_driver_ops(text: str) -> dict:
    """{op: [(term, is_prefix)]} — per `case '<op>':` of the driver, its data-testid / aria-label values and the
    strings of its `of [ … ]` button-name lists."""
    marks = list(_T1_DRIVER_CASE.finditer(text))
    out: dict = {}
    for i, m in enumerate(marks):
        body = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        terms = _t1_sel_terms(body)
        for a in _T1_DRIVER_ARRAY.finditer(body):
            terms += [(s, False) for s in _T1_DRIVER_ITEM.findall(a.group("items"))]
        out[m.group("op")] = terms
    return out


def t1_watch_terms(journey: Path, driver: Path) -> dict:
    """{term: {"prefix": bool, "steps": set(step names)}} derived from the journey (python, read by ast) and the driver
    (mjs); raises ValueError naming what cannot be read."""
    import ast
    try:
        jtext = journey.read_text(encoding="utf-8")
        dtext = driver.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError("%s unreadable (%s)" % (getattr(e, "filename", None) or "the T1 journey / driver", e)) from None
    try:
        tree = ast.parse(jtext)
    except SyntaxError as e:
        raise ValueError("%s does not parse (%s)" % (journey.name, e)) from None
    module: dict = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            module[node.targets[0].id] = node.value

    def const(node, depth=0):
        if depth > 8 or node is None:
            return None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name) and node.id in module:
            return const(module[node.id], depth + 1)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = const(node.left, depth + 1), const(node.right, depth + 1)
            return a + b if a is not None and b is not None else None
        return None

    steps = [s for s in (const(e) for e in getattr(module.get("STEPS"), "elts", None) or []) if s]
    if not steps:
        raise ValueError("%s has no STEPS list" % journey.name)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    cls = max(classes, key=lambda c: sum(isinstance(f, ast.FunctionDef) and f.name in steps for f in c.body),
              default=None)
    methods = {f.name: f for f in (cls.body if cls else []) if isinstance(f, ast.FunctionDef)}
    if not any(s in methods for s in steps):
        raise ValueError("%s defines no step method named in STEPS" % journey.name)
    dops = _t1_driver_ops(dtext)

    def own(node, seen: set) -> tuple[list, set]:
        terms, calls = [], set()
        for n in ast.walk(node):
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    key = const(k)
                    if key in ("text", "label"):
                        s = const(v)
                        if s:
                            terms.append((s, False))
                    elif key in ("sel", "within"):
                        s = const(v)
                        if s:
                            terms += _t1_sel_terms(s)
                    elif key == "op":
                        terms += dops.get(const(v) or "", [])
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                    and n.func.value.id == "self" and n.func.attr in methods:
                calls.add(n.func.attr)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in module and n.id not in seen \
                    and isinstance(module[n.id], (ast.Dict, ast.List, ast.Tuple)):
                seen.add(n.id)
                t, c = own(module[n.id], seen)
                terms += t
                calls |= c
        return terms, calls

    per = {name: own(fn, set()) for name, fn in methods.items()}
    out: dict = {}
    for step in steps:
        if step not in methods:
            continue
        todo, done = [step], set()
        while todo:
            m = todo.pop()
            if m in done:
                continue
            done.add(m)
            terms, calls = per[m]
            for term, prefix in terms:
                core = _T1_TRAIL.sub("", term).strip()
                if not core or _T1_TEMPLATE.search(core):
                    continue
                e = out.setdefault(core, {"prefix": False, "steps": set()})
                e["prefix"] = e["prefix"] or prefix
                e["steps"].add(step)
            todo += [c for c in calls if c not in done]
    return out


def _t1_hit(line: str, term: str, prefix: bool) -> bool:
    """`term` stands in `line` as the words or selector value a clinician's button or field shows."""
    esc = re.escape(term)
    if prefix:
        return re.search(r'(?<![\w-])%s' % esc, line) is not None
    if len(term) >= T1WATCH_SHORT:
        return re.search(r'(?<![\w-])%s(?![\w-])' % esc, line) is not None
    return re.search(r'''(?:['"`>]|^)\s*%s[\s→▸…]*(?:['"`<]|$)''' % esc, line) is not None


def t1_driver_judge(filepath: Path) -> tuple[list[str], Optional[str]]:
    """T1WATCH. (problems, said): ([], None) when off, when the repo has no `t1_driver_watch` or when the patch touches
    no watched term; a said line (the ⚠ warn line, when the brief's '## T1 driver:' line answers it) otherwise."""
    if t1watch_off():
        return [], None
    repo = queue_header(filepath).get("repo")
    raw = _repo_entry(repo).get(T1WATCH_KEY)
    if raw is None:
        return [], None
    minc = raw.get("min_chars", 4) if isinstance(raw, dict) else None
    if not (isinstance(raw, dict) and isinstance(raw.get("journey"), str) and raw["journey"].strip()
            and isinstance(raw.get("driver"), str) and raw["driver"].strip()
            and isinstance(minc, int) and not isinstance(minc, bool) and minc >= 1):
        return ["T1WATCH ❌ %s — repos.yaml %s.%s is not {journey: <path>, driver: <path>, min_chars: N} (%r); the check "
                "cannot judge this brief (fails closed; %s=off skips it, said)"
                % (T1WATCH_RULE, repo, T1WATCH_KEY, raw, T1WATCH_ENV)], None
    changes = _floor_changes(filepath)
    if changes is None:
        return [], "T1WATCH — not judged: the brief names no readable patch (`~/_eos/….patch` or '## Apply patch:')"
    journey, driver = ORCH_ROOT / raw["journey"].strip(), ORCH_ROOT / raw["driver"].strip()
    try:
        key = (str(journey), journey.stat().st_mtime_ns, str(driver), driver.stat().st_mtime_ns)
    except OSError:
        key = None
    try:
        watched = _t1_cache[key] if key is not None and key in _t1_cache else t1_watch_terms(journey, driver)
    except ValueError as e:
        return ["T1WATCH ❌ %s — %s; the watched T1 steps cannot be derived (fails closed; %s=off skips it, said)"
                % (T1WATCH_RULE, e, T1WATCH_ENV)], None
    if key is not None:
        _t1_cache[key] = watched
    watched = {t: e for t, e in watched.items() if re.search(r'[A-Za-z]', t) and len(t) >= minc}
    hits: dict = {}
    for path, c in sorted(changes.items()):
        if not _T1_JS.search(path) or is_test_path(path) or _PIN_TEST_FILE.search(path):
            continue
        for line in c["plus"] + c["minus"]:
            for term, e in watched.items():
                if _t1_hit(line, term, e["prefix"]):
                    hits.setdefault(term, {"steps": e["steps"], "paths": set()})["paths"].add(path)
    if not hits:
        return [], None
    steps = sorted({s for h in hits.values() for s in h["steps"]})
    shown = ["'%s' (%s) in %s" % (t, "/".join(sorted(h["steps"])), _list(sorted(h["paths"]), 2))
             for t, h in sorted(hits.items())]
    warn = ("T1WATCH ⚠ %s — the patch changes words or selectors the pilot T1 driver clicks: %s"
            % (T1WATCH_RULE, _list(shown, T1WATCH_SHOWN)))
    lines = [m.group("text") for m in _T1_LINE.finditer(_HTML_NOTE.sub("", _read(filepath)))]
    named = [s for s in steps for l in lines if re.search(r'(?<![\w-])%s(?![\w-])' % re.escape(s), l)]
    if named or any(T1WATCH_NONE.lower() in l.lower() for l in lines):
        return [], "%s; '## T1 driver:' %s" % (warn, " | ".join(lines))
    return ["%s. Refused READY: no '## T1 driver:' line names the step the route's T1 update covers (one of: %s) or "
            "says \"%s\" (%s; %s=off skips it, said)" % (warn, ", ".join(steps), T1WATCH_NONE, T1WATCH_RULING,
                                                         T1WATCH_ENV)], None


# ── FLOOR: three dry-run floor greps at enqueue (S7-CORE-82 retro "dry-run floor belongs in code, one miss at a time") ─
# [PREFIRE-SIT-STRING-GREP-1] L-803: K6 printed "No allergies recorded" for an empty list; the route gate runs unit
#   `related`, never SIT, and the nightly found finalize-summary-sync-1 counting "Allergies" twice. A non-test JS/TS
#   source line the patch adds or removes that holds rendered words — a quoted phrase with a space starting with a
#   capital, or (JSX files) text between tags starting with a capital — is read as the phrase (fixed text) and each
#   word of five or more letters as a quoted heading word ('Word' / "Word", capital first — a lower-case quoted word
#   in a SIT is mostly a FHIR code) in the files under `sit_string_roots`;
#   a file holding one is named under '## RULE #8' (as PIN reads it). A term in more than `sit_string_max_hits`
#   files is too common, said.
# [PREFIRE-SCAN-LITERAL-GREP-1] L-799: dr1's prefire message named a script that a scan-guard test forbids in script
#   text (test_o1) and failed its gate. A scan test — a test under `scan_literal_roots` that reads text
#   (`read_text(`) and walks the tree (`glob(`) or quotes the name of a file the patch adds lines to — that holds a
#   quoted code name (four or more letters, digits, _ . - with a _ . or - inside: a plain word is not read) which a
#   non-test line the patch adds also holds is named in the DRY RUN block (it ran) or under '## RULE #8'. A name in
#   more than `scan_literal_max_tests` scan tests is too common, said.
# [PREFIRE-MOUNT-READ-PIN-1] L-801: apgc's new card read on page mount and broke a page test's one-Basic-search pin.
#   A patch whose non-test line in a component or hook file (`mount_read_pins.readers`, default *.tsx, *.jsx,
#   use*.ts) adds a call named in `mount_read_pins.calls`, or a call that hands a client
#   named in `mount_read_pins.client_args` to a helper named with a read verb (apgc: `readPracticeAgents(medplum,
#   …)`; a writer such as `askProvenanceStamp(medplum, …)` is not a read), reaches that
#   file, the patched files whose added import lines name it and the source files importing it at the merge target;
#   a test under `mount_read_pins.roots` that imports one of them, names a read call and counts calls
#   (`mount_read_pins.counts`) is named in the DRY RUN block — it ran on the patched tree. A reader reaching more
#   than `max_files` files is set aside, said; the others are still judged.
# Each reads the brief's patch(es) at enqueue only; no patch ⇒ not judged, said; git failing ⇒ fails closed.
# PREFIRE_DRY_FLOOR=off skips all three; PREFIRE_SIT_STRINGS / PREFIRE_SCAN_LITERALS / PREFIRE_MOUNT_READS=off one.
FLOOR_ENV = "PREFIRE_DRY_FLOOR"
FLOOR_RULING = 'S7-CORE-82 retro (L-799, L-801, L-803); RA-3 (George 2026-11-28 10:13 ET "yes on ra 1-8")'
SITSTR_ENV, SITSTR_RULE, SITSTR_KEY, SITSTR_MAX_KEY = ("PREFIRE_SIT_STRINGS", "PREFIRE-SIT-STRING-GREP",
                                                       "sit_string_roots", "sit_string_max_hits")
SITSTR_MAX_DEFAULT = 8
SCANLIT_ENV, SCANLIT_RULE, SCANLIT_KEY, SCANLIT_MAX_KEY = ("PREFIRE_SCAN_LITERALS", "PREFIRE-SCAN-LITERAL-GREP",
                                                           "scan_literal_roots", "scan_literal_max_tests")
SCANLIT_MAX_DEFAULT = 3
MOUNT_ENV, MOUNT_RULE, MOUNT_KEY = "PREFIRE_MOUNT_READS", "PREFIRE-MOUNT-READ-PIN", "mount_read_pins"
MOUNT_COUNTS_DEFAULT = ("toHaveBeenCalledTimes", "mock.calls", "toHaveBeenNthCalledWith")
MOUNT_MAX_DEFAULT = 30
MOUNT_READ_VERBS = ("read", "find", "search", "fetch", "load", "get", "list")   # a helper named so is a read
MOUNT_READERS_DEFAULT = ("*.tsx", "*.jsx", "use[A-Z]*.ts", "use-*.ts")              # a component or a hook mounts
_FLOOR_JS = re.compile(r'\.[cm]?[jt]sx?$')
_FLOOR_JSX_FILE = re.compile(r'\.[jt]sx$')
_FLOOR_QUOTED = re.compile(r"""'([^'\\\n]+)'|"([^"\\\n]+)"|`([^`\\\n$]+)`""")
_FLOOR_JSX_TEXT = re.compile(r'>([^<>{}=\n]+)<')
_FLOOR_PHRASE = re.compile(r"^[A-Z][A-Za-z'’]*(?:[ ,.:;!?()–—&-]+[A-Za-z0-9'’]+)*[ .,:;!?…)]*$")
_FLOOR_WORD = re.compile(r"[A-Za-z]{5,}")
_FLOOR_STOP = frozenset(("about", "after", "again", "before", "being", "could", "every", "other", "their", "there",
                         "these", "those", "under", "where", "which", "while", "would", "should", "still"))
_FLOOR_NAME = re.compile(r"""['"]([A-Za-z_][A-Za-z0-9_.-]{3,})['"]""")
_FLOOR_CODE_NAME = re.compile(r"[_.-]")          # a code name (read_text, brief.md, build-info.json), not a plain word
_floor_cache: dict = {}


def _floor_off(env: str) -> bool:
    return any(os.environ.get(e, "").strip().lower() == "off" for e in (FLOOR_ENV, env))


def _floor_git(project: Path, *args: str) -> str:
    """stdout of `git <args>` at `project` (exit 1 = no hit = ""); raises OSError on any other failure. Read through
    canon_assert, prefire's one git reader."""
    if not (Path(project) / ".git").exists():
        raise OSError("git: %s is not a git checkout" % project)
    out = canon_assert.git(Path(project), *args)
    if out is None:
        rc = canon_assert._git_rc(Path(project), *args)
        if rc != 1:
            raise OSError("git %s exit %d" % (args[0], rc))
        return ""
    return out


def _floor_grep(project: Path, ref: str, paths: list, terms: list) -> dict:
    """{term: {files at `ref` under `paths` holding it as fixed text}} — one git grep for all terms."""
    if not terms or not paths:
        return {}
    args = ["grep", "-I", "-F"]
    for t in terms:
        args += ["-e", t]
    stdout = _floor_git(project, *(args + [ref, "--"] + list(paths)))
    out: dict = {}
    prefix = ref + ":"
    for line in stdout.splitlines():
        line = line[len(prefix):] if line.startswith(prefix) else line
        path, sep, body = line.partition(":")
        if not sep:
            continue
        for t in terms:
            if t in body:
                out.setdefault(t, set()).add(path)
    return out


def _floor_source(path: str) -> bool:
    return bool(_FLOOR_JS.search(path)) and not path.endswith(".d.ts") and not is_test_path(path) \
        and not _PIN_TEST_FILE.search(path)


def _floor_rendered(path: str, line: str) -> list[str]:
    """The rendered phrases a source line holds: quoted phrases with a space starting with a capital, and (JSX files)
    text between tags starting with a capital. Import lines and comment-only lines hold none."""
    if _PIN_IMPORT_LINE.search(line) or _PIN_NO_BODY.match(line):
        return []
    out = []
    for m in _FLOOR_QUOTED.finditer(line):
        s = next(g for g in m.groups() if g is not None).strip()
        if " " in s and _FLOOR_PHRASE.match(s):
            out.append(s)
    if _FLOOR_JSX_FILE.search(path):
        for m in _FLOOR_JSX_TEXT.finditer(line):
            s = " ".join(m.group(1).split())
            if len(s) >= 4 and _FLOOR_PHRASE.match(s) and s not in out:
                out.append(s)
    return out


def _floor_named_dry(f: str, dry: str) -> bool:
    return f in dry or posixpath.basename(f) in dry


def _floor_spec_terms(path: str) -> list[str]:
    """The specifier endings an import of `path` carries (`/stem'`, `/stem"`; an index file by its folder)."""
    stem = posixpath.splitext(posixpath.basename(path))[0]
    if stem == "index":
        stem = posixpath.basename(posixpath.dirname(path)) or stem
    return ["/%s'" % stem, '/%s"' % stem]


def sit_string_judge(filepath: Path, changes: dict, q, entry: dict, rule8: list) -> tuple[list[str], Optional[str]]:
    roots = entry.get(SITSTR_KEY)
    if roots is None:
        return [], None
    if _floor_off(SITSTR_ENV):
        return [], "— skipped: %s=off" % SITSTR_ENV
    if not (isinstance(roots, list) and roots and all(isinstance(r, str) and r.strip() for r in roots)):
        return ["SITSTR ❌ %s — repos.yaml %s is not a list of folders (%r) (fails closed)"
                % (SITSTR_RULE, SITSTR_KEY, roots)], None
    maxh = entry.get(SITSTR_MAX_KEY)
    maxh = maxh if isinstance(maxh, int) and not isinstance(maxh, bool) and maxh > 0 else SITSTR_MAX_DEFAULT
    phrases: dict = {}
    words: dict = {}
    for path, c in sorted(changes.items()):
        if not _floor_source(path):
            continue
        for sign, body in [("+", b) for b in c["plus"]] + [("-", b) for b in c["minus"]]:
            for p in _floor_rendered(path, body):
                what = "%s: rendered words %r %s" % (path, p[:40], "added" if sign == "+" else "removed")
                phrases.setdefault(p, what)
                for w in _FLOOR_WORD.findall(p):
                    if w.lower() not in _FLOOR_STOP:
                        for qc in ("'", '"'):
                            words.setdefault("%s%s%s" % (qc, w[0].upper() + w[1:].lower(), qc), what)
    p_terms, w_terms = list(phrases)[:PIN_TERMS_MAX], list(words)[:PIN_TERMS_MAX]
    if not p_terms:
        return [], "✅ %s — the patch changes no rendered words in source" % SITSTR_RULE
    hits = _floor_grep(q.path, q.merge_target, roots, p_terms + w_terms)
    why = {**words, **phrases}
    per_file: dict = {}
    common = []
    for term in sorted(hits):
        files = hits[term] - set(changes)
        if not files:
            continue
        if len(files) > maxh:
            common.append("%s in %d" % (term[:30], len(files)))
            continue
        for f in files:
            per_file.setdefault(f, set()).add("%s (term %s)" % (why[term], term[:30]))
    problems = []
    for f in sorted(per_file):
        if _pin_named(f, rule8) is True:
            continue
        problems.append("SITSTR ❌ %s — %s holds rendered words this patch changes (%s) and no line under '## RULE #8' "
                        "names it: re-pin it (a GRANT) or write '`%s` — not affected: <reason>' (%s)"
                        % (SITSTR_RULE, f, "; ".join(sorted(per_file[f])[:2]), f, FLOOR_RULING))
    if len(problems) > PIN_SHOWN and not _PIN_ALL[0]:                  # [PIN-LIST-ALL-1] `--pins` lists every one
        problems = problems[:PIN_SHOWN] + ["SITSTR ❌ %s — (+%d more file(s) the same way; `python3 prefire.py --pins "
                                           "<brief>` lists every one)" % (SITSTR_RULE, len(problems) - PIN_SHOWN)]
    said = ("✅ %s — %d phrase(s), %d quoted word term(s) read under %s at %s; %d file(s) hold one, each named under "
            "RULE #8" % (SITSTR_RULE, len(p_terms), len(w_terms), ", ".join(roots), q.merge_target, len(per_file)))
    if common:
        said += "; too common (> %s %d): %s" % (SITSTR_MAX_KEY, maxh, ", ".join(common[:3]))
    return problems, (None if problems else said)


def scan_literal_judge(filepath: Path, changes: dict, q, entry: dict, rule8: list,
                       dry: str) -> tuple[list[str], Optional[str]]:
    roots = entry.get(SCANLIT_KEY)
    if roots is None:
        return [], None
    if _floor_off(SCANLIT_ENV):
        return [], "— skipped: %s=off" % SCANLIT_ENV
    if not (isinstance(roots, list) and roots and all(isinstance(r, str) and r.strip() for r in roots)):
        return ["SCANLIT ❌ %s — repos.yaml %s is not a list of folders (%r) (fails closed)"
                % (SCANLIT_RULE, SCANLIT_KEY, roots)], None
    maxt = entry.get(SCANLIT_MAX_KEY)
    maxt = maxt if isinstance(maxt, int) and not isinstance(maxt, bool) and maxt > 0 else SCANLIT_MAX_DEFAULT
    added = [(p, b) for p, c in sorted(changes.items()) if not is_test_path(p) and not _PIN_TEST_FILE.search(p)
             for b in c["plus"]]
    if not added:
        return [], "✅ %s — the patch adds no non-test line" % SCANLIT_RULE
    named = sorted({"%s%s%s" % (lead, posixpath.basename(p), qc) for p, _ in added for qc in ("'", '"')
                    for lead in (qc, "/")})
    found = _floor_grep(q.path, q.merge_target, roots, ["read_text(", "glob("] + named)
    walks = set(found.get("glob(", set())).union(*[found.get(t, set()) for t in named])
    scans = sorted(f for f in found.get("read_text(", set()) & walks if _PIN_TEST_FILE.search(f) and f not in changes)
    if not scans:
        return [], "✅ %s — no scan test under %s" % (SCANLIT_RULE, ", ".join(roots))
    held: dict = {}
    stdout = _floor_git(q.path, "grep", "-I", "-o", "-E", r"""['"][A-Za-z_][A-Za-z0-9_.-]{3,}['"]""",
                        q.merge_target, "--", *scans)
    prefix = q.merge_target + ":"
    for line in stdout.splitlines():
        line = line[len(prefix):] if line.startswith(prefix) else line
        path, sep, tok = line.rpartition(":")
        m = _FLOOR_NAME.fullmatch(tok) if sep else None
        if m and _FLOOR_CODE_NAME.search(m.group(1).strip("_.-")):
            held.setdefault(m.group(1), set()).add(path)
    per_file: dict = {}
    common = []
    for name in sorted(held):
        rx = re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name))
        where = sorted({p for p, b in added if rx.search(b)})
        if not where:
            continue
        if len(held[name]) > maxt:
            common.append("%r in %d" % (name[:30], len(held[name])))
            continue
        for f in held[name]:
            per_file.setdefault(f, set()).add("%r added to %s" % (name[:30], _list(where, 2)))
    problems = []
    for f in sorted(per_file):
        if _floor_named_dry(f, dry) or _pin_named(f, rule8) is True:
            continue
        problems.append("SCANLIT ❌ %s — %s reads source text and holds a name this patch adds (%s): run it on the "
                        "patched tree and name it in '## DRY RUN (pasted)' (or under '## RULE #8') (%s)"
                        % (SCANLIT_RULE, f, "; ".join(sorted(per_file[f])[:2]), FLOOR_RULING))
    said = ("✅ %s — %d scan test(s) under %s read; %d hold a name the patch adds, each in the DRY RUN or RULE #8"
            % (SCANLIT_RULE, len(scans), ", ".join(roots), len(per_file)))
    if common:
        said += "; too common (> %s %d): %s" % (SCANLIT_MAX_KEY, maxt, ", ".join(common[:3]))
    return problems, (None if problems else said)


def mount_read_judge(filepath: Path, changes: dict, q, entry: dict, dry: str) -> tuple[list[str], Optional[str]]:
    cfg = entry.get(MOUNT_KEY)
    if cfg is None:
        return [], None
    if _floor_off(MOUNT_ENV):
        return [], "— skipped: %s=off" % MOUNT_ENV
    calls = cfg.get("calls") if isinstance(cfg, dict) else None
    roots = cfg.get("roots") if isinstance(cfg, dict) else None
    counts = (cfg.get("counts") if isinstance(cfg, dict) else None) or list(MOUNT_COUNTS_DEFAULT)
    clients = (cfg.get("client_args") if isinstance(cfg, dict) else None) or []
    globs = (cfg.get("readers") if isinstance(cfg, dict) else None) or list(MOUNT_READERS_DEFAULT)
    if not (isinstance(calls, list) and calls and all(isinstance(c, str) and _PIN_IDENT.fullmatch(c) for c in calls)
            and isinstance(roots, list) and roots and all(isinstance(r, str) and r.strip() for r in roots)
            and isinstance(counts, list) and all(isinstance(c, str) and c for c in counts)
            and isinstance(clients, list) and all(isinstance(c, str) and _PIN_IDENT.fullmatch(c) for c in clients)
            and isinstance(globs, list) and all(isinstance(g, str) and g.strip() for g in globs)):
        return ["MOUNT ❌ %s — repos.yaml %s is not {calls: [names], roots: [folders], counts?: [texts], "
                "client_args?: [names], readers?: [globs]} (%r) (fails closed)" % (MOUNT_RULE, MOUNT_KEY, cfg)], None
    maxf = cfg.get("max_files")
    maxf = maxf if isinstance(maxf, int) and not isinstance(maxf, bool) and maxf > 0 else MOUNT_MAX_DEFAULT
    rx = {c: re.compile(r"(?<![\w$])%s\s*[(<]" % re.escape(c)) for c in calls}
    helper = (re.compile(r"(?<![\w$])((?:%s)[A-Z][\w$]*)\s*\(\s*(?:%s)\b"
                         % ("|".join(MOUNT_READ_VERBS), "|".join(map(re.escape, clients)))) if clients else None)

    def helpers(lines: list) -> dict:
        found: dict = {}
        for b in lines:
            for m in (helper.finditer(b) if helper else ()):
                if m.group(1) not in calls:
                    found[m.group(1)] = found.get(m.group(1), 0) + 1
        return found
    readers: dict = {}
    for path, c in sorted(changes.items()):
        if not _floor_source(path) or c["kind"] == "deleted" or not any(_pin_glob(path, g) for g in globs):
            continue
        body = [b for b in c["plus"] if not _PIN_IMPORT_LINE.search(b) and not _PIN_NO_BODY.match(b)]
        for name, r in rx.items():
            if sum(len(r.findall(b)) for b in body) > sum(len(r.findall(b)) for b in c["minus"]):
                readers.setdefault(path, []).append(name)
        was = helpers(c["minus"])
        for name, n in sorted(helpers(body).items()):
            if n > was.get(name, 0):
                readers.setdefault(path, []).append("%s(%s…)" % (name, "/".join(clients)))
    if not readers:
        return [], "✅ %s — the patch adds no %s call" % (MOUNT_RULE, " / ".join(calls[:3])
                                                            + (" …" if len(calls) > 3 else ""))
    reach: dict = {}
    wide = []
    for f, names in sorted(readers.items()):
        mine = {f}
        terms = _floor_spec_terms(f)
        for p, c in sorted(changes.items()):
            if p != f and _floor_source(p) and any(t in b for b in c["plus"] if _PIN_IMPORT_LINE.search(b)
                                                   for t in terms):
                mine.add(p)
        for fs in _floor_grep(q.path, q.merge_target, roots, terms).values():
            mine.update(p for p in fs if _floor_source(p))
        if len(mine) > maxf:
            wide.append("%s (%d files)" % (f, len(mine)))
            continue
        for p in sorted(mine):
            reach.setdefault(p, (f, names))
    too_wide = ("; too wide to judge (> %s.max_files %d), the route gate's related set is the check: %s"
                % (MOUNT_KEY, maxf, _list(wide, 2))) if wide else ""
    if not reach:
        return [], "✅ %s — %d file(s) add a read%s" % (MOUNT_RULE, len(readers), too_wide)
    spec = sorted({t for p in reach for t in _floor_spec_terms(p)})
    importers = _floor_grep(q.path, q.merge_target, roots, spec)
    tests: dict = {}
    for p in reach:
        for t in _floor_spec_terms(p):
            for tf in importers.get(t, ()):
                if _PIN_TEST_FILE.search(tf) and tf not in changes:
                    tests.setdefault(tf, set()).add(p)
    if not tests:
        return [], "✅ %s — %d file(s) reach the new read(s); no test imports one%s" % (MOUNT_RULE, len(reach), too_wide)
    cand = sorted(tests)
    named = _floor_grep(q.path, q.merge_target, cand, list(calls))
    counted = _floor_grep(q.path, q.merge_target, cand, counts)
    has_count = set().union(*counted.values()) if counted else set()
    problems, pins = [], 0
    for tf in cand:
        via = sorted(tests[tf])
        names = sorted(n for n in calls if tf in named.get(n, ()))
        if not names or tf not in has_count:
            continue
        pins += 1
        if _floor_named_dry(tf, dry):
            continue
        src = sorted({reach[p][0] for p in via})
        added = sorted({n for p in via for n in reach[p][1]})
        problems.append("MOUNT ❌ %s — %s names %s, counts calls and imports %s, which reaches %s (this patch adds a "
                        "%s call there): run it on the patched tree and name it in '## DRY RUN (pasted)' (%s)"
                        % (MOUNT_RULE, tf, " / ".join(names), _list(via, 2), _list(src, 2), " / ".join(added),
                           FLOOR_RULING))
    said = ("✅ %s — %d file(s) add a read; %d reach it; %d importing test(s), %d count calls, each run in the DRY "
            "RUN%s" % (MOUNT_RULE, len(readers), len(reach), len(cand), pins, too_wide))
    return problems, (None if problems else said)


# ── [PREFIRE-PIN-GREP-SCAN-CALLS-1] dream DR-2026-12-14-1 (extends PREFIRE-SYMBOL-PIN-GREP-1; RA-3) ──────────────────
# Three FAIL(product) re-cuts on 12-13 / 12-14 (dr1 → the orchestrator script-scan test test_o1, apgc →
# AdminPracticeSettingsPage.test.tsx, phrd1 → do-not-perform-readers.test.ts) sat in tests that pin no changed symbol
# by name: two read the source tree as text, one counts the calls of a function the patch newly calls. Two more floor
# greps at enqueue, each reading the brief's patch(es) at the merge target:
# GUARD [GUARD-TEST-1]: a guard test is a test under `guard_test_roots` that reads source text (a `guard_read_markers`
#   marker: readFileSync( / read_text( / git grep …) and walks the tree (a `guard_walk_markers` marker: readdirSync( /
#   glob( / rglob( / os.walk( / git grep …) or quotes a changed file by name. It is named in the DRY RUN block or under
#   '## RULE #8' when its roots cover a changed non-test path, or it holds a quoted code name (with _ . - inside, or an
#   inner capital) that an added non-test line also holds. Its roots are its quoted path literals whose first part is a
#   top-level entry of the repo at the merge target ('./' / '../' literals resolved from the test's folder); a walking
#   test with no such literal is read as walking the whole repo (fails closed). A code name held by more than
#   `guard_name_max_tests` guard tests is too common for the name leg, said (its roots leg still judges).
# CALLS [CALL-COUNT-1]: a function the patch newly calls — a non-test source file whose added lines call `name(` more
#   often than its removed lines (declarations, imports, comments, keywords and builtins not read) — and a test under
#   `call_count_pins.roots` that names it, asserts a call count (`call_count_pins.counts`) and imports a changed source
#   file: that test is named in the DRY RUN block or under '## RULE #8'. A name in more than `call_count_pins.max_tests`
#   such tests is too common, said.
# [GUARD-LIST-FILE-1] For these two checks only, a DRY RUN line that names a list file (`~/…/<name>.txt` or an absolute
#   path, one test path per line) and shows it passing (exit 0 / rc 0 / 0 errors, or "N passed" with no failed count)
#   names every test listed in it — a census of ~100 tree-walking tests is pasted as one line, never 100.
# PREFIRE_GUARD_TESTS=off / PREFIRE_CALL_COUNTS=off skip one; PREFIRE_DRY_FLOOR=off skips the whole floor.
GUARD_ENV, GUARD_KEY, CALLS_ENV, CALLS_KEY = ("PREFIRE_GUARD_TESTS", "guard_test_roots", "PREFIRE_CALL_COUNTS",
                                              "call_count_pins")
SCANCALLS_RULE = "PREFIRE-PIN-GREP-SCAN-CALLS"
SCANCALLS_RULING = ('dream DR-2026-12-14-1 (dr1, apgc, phrd1; extends PREFIRE-SYMBOL-PIN-GREP-1); RA-3 (George '
                    '2026-11-28 10:13 ET "yes on ra 1-8")')
GUARD_READ_KEY, GUARD_WALK_KEY, GUARD_NAME_MAX_KEY = "guard_read_markers", "guard_walk_markers", "guard_name_max_tests"
GUARD_READ_DEFAULT = ("readFileSync(", "readFile(", "read_text(", "read_bytes(", "git grep", "'grep'", '"grep"')
GUARD_WALK_DEFAULT = ("readdirSync(", "readdir(", "globSync(", "glob(", "rglob(", "os.walk(", "listdir(", "iterdir(",
                      "git grep", "'grep'", '"grep"', "ls-files")
GUARD_NAME_MAX_DEFAULT = 3
CALLS_COUNTS_DEFAULT = ("toHaveBeenCalledTimes", "toHaveBeenNthCalledWith", "toHaveBeenCalledOnce", "mock.calls",
                        "call_count", "assert_called_once", "call_args_list", "await_count", "requestCount",
                        "request_count")
CALLS_MAX_DEFAULT = 25
_GUARD_PATH_LIT = re.compile(r"""['"]((?:\.{1,2}/)*(?:\.{1,2}|[A-Za-z0-9_@][\w@.-]*(?:/[\w@.-]+)*))/?['"]""")
_GUARD_NAME = re.compile(r"""['"]([A-Za-z_][A-Za-z0-9_.-]{3,})['"]""")
_GUARD_CODE_NAME = re.compile(r"[_.-]|[a-z][A-Z]")    # read_text, brief.md, ServiceRequest — not a plain word
_GUARD_LIST_FILE = re.compile(r"(?:~|/home/|/tmp/|/mnt/)[^\s`'\"()|,;]*\.txt")
_GUARD_PASSED = re.compile(r"\b\d+\s+passed\b", re.IGNORECASE)
_GUARD_FAILED = re.compile(r"\b[1-9]\d*\s+(?:failed|errors?)\b", re.IGNORECASE)
_CALLS_CALL = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\(")
_CALLS_DECL = re.compile(r"\b(?:function\s*\*?|def|class)\s+([A-Za-z_$][\w$]*)")
_CALLS_METHOD_DECL = re.compile(r"^\s*(?:(?:async|static|public|private|protected|readonly|override|get|set)\s+)*"
                                r"([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*(?::[^={;]*)?\{\s*$")
_CALLS_SKIP = frozenset((
    "if", "for", "while", "switch", "return", "catch", "function", "typeof", "await", "new", "super", "import",
    "require", "expect", "describe", "test", "it", "assert", "print", "len", "str", "int", "float", "bool", "dict",
    "list", "set", "tuple", "sorted", "isinstance", "range", "enumerate", "zip", "min", "max", "sum", "any", "all",
    "map", "filter", "forEach", "push", "join", "split", "slice", "includes", "some", "every", "find", "reduce", "keys",
    "values", "entries", "from", "then", "resolve", "reject", "toString", "trim", "replace", "startsWith", "endsWith",
    "exec", "match", "get", "has", "add", "delete", "String", "Number", "Boolean", "Array", "Object", "Date", "Promise",
    "JSON", "Math", "parseInt", "parseFloat", "setTimeout", "clearTimeout", "log", "error", "warn", "info", "debug",
    "format", "append", "extend", "update", "pop", "strip", "lower", "upper", "items", "Path", "open", "type", "repr",
    "hasattr", "getattr", "setattr", "self", "this", "sort", "indexOf", "concat", "flatMap", "at", "fill", "trimEnd",
    "trimStart", "padStart", "padEnd", "toLowerCase", "toUpperCase", "toFixed", "isArray", "assign", "stringify",
    "parse", "Set", "Map", "Error", "Symbol", "RegExp", "sprintf", "elif", "else", "with", "lambda", "not", "and", "or",
    "in", "is", "of", "as", "do", "void", "case", "throw", "yield", "async", "constructor", "useState", "useEffect",
    "useMemo", "useCallback", "useRef"))


def _scancalls_listed(dry: str) -> set:
    """[GUARD-LIST-FILE-1] every test path listed in a list file that a passing DRY RUN line names."""
    out: set = set()
    for line in dry.splitlines():
        files = _GUARD_LIST_FILE.findall(line)
        if not files:
            continue
        ok = bool(_DRYREQ_PASS.search(line)) or (bool(_GUARD_PASSED.search(line)) and not _GUARD_FAILED.search(line))
        if not ok:
            continue
        for ref in files:
            try:
                text = Path(os.path.expanduser(ref)).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            out.update(t for t in text.split() if t)
    return out


def _scancalls_named(f: str, dry: str, rule8: list, listed: set) -> bool:
    return f in listed or _floor_named_dry(f, dry) or _pin_named(f, rule8) is True


def guard_roots(test_file: str, text: str, top: set) -> Optional[set]:
    """The folders / files a guard test reads: its quoted path literals whose first part is a top-level entry of the
    repo ('./' and '../' literals resolved from the test's folder). None when it holds no such literal."""
    roots: set = set()
    for m in _GUARD_PATH_LIT.finditer(text):
        s = m.group(1).rstrip("/")
        if s.startswith("."):
            s = posixpath.normpath(posixpath.join(posixpath.dirname(test_file), s))
            if s in (".", "") or s.startswith(".."):
                continue
        if "*" in s or s.split("/", 1)[0] not in top:
            continue
        roots.add(s)
    return roots or None


def _scancalls_cap(problems: list, rule: str) -> list:
    if len(problems) > PIN_SHOWN and not _PIN_ALL[0]:                  # [PIN-LIST-ALL-1] `--pins` lists every one
        return problems[:PIN_SHOWN] + ["%s ❌ %s — (+%d more test file(s) the same way; `python3 prefire.py --pins "
                                       "<brief>` lists every one)" % (rule, SCANCALLS_RULE, len(problems) - PIN_SHOWN)]
    return problems


def _scancalls_markers(entry: dict, key: str, default) -> Optional[list]:
    v = entry.get(key)
    if v is None:
        return list(default)
    return v if isinstance(v, list) and v and all(isinstance(x, str) and x for x in v) else None


def guard_test_judge(filepath: Path, changes: dict, q, entry: dict, rule8: list, dry: str,
                     listed: set) -> tuple[list[str], Optional[str]]:
    roots = entry.get(GUARD_KEY)
    if roots is None:
        return [], None
    if _floor_off(GUARD_ENV):
        return [], "— skipped: %s=off" % GUARD_ENV
    reads = _scancalls_markers(entry, GUARD_READ_KEY, GUARD_READ_DEFAULT)
    walks = _scancalls_markers(entry, GUARD_WALK_KEY, GUARD_WALK_DEFAULT)
    if not (isinstance(roots, list) and roots and all(isinstance(r, str) and r.strip() for r in roots)) \
            or reads is None or walks is None:
        return ["GUARD ❌ %s — repos.yaml %s / %s / %s is not a list (%r) (fails closed)"
                % (SCANCALLS_RULE, GUARD_KEY, GUARD_READ_KEY, GUARD_WALK_KEY, roots)], None
    maxn = entry.get(GUARD_NAME_MAX_KEY)
    maxn = maxn if isinstance(maxn, int) and not isinstance(maxn, bool) and maxn > 0 else GUARD_NAME_MAX_DEFAULT
    changed = sorted(p for p in changes if not is_test_path(p) and not _PIN_TEST_FILE.search(p))
    if not changed:
        return [], "✅ %s (guard tests) — the patch changes no non-test file" % SCANCALLS_RULE
    quote = {"%s%s%s" % (lead, posixpath.basename(p), qc): p for p in changed for qc in ("'", '"') for lead in (qc, "/")}
    found = _floor_grep(q.path, q.merge_target, roots, list(dict.fromkeys(list(reads) + list(walks) + list(quote))))
    readers = set().union(*[found.get(m, set()) for m in reads])
    walkers = set().union(*[found.get(m, set()) for m in walks])
    quoting: dict = {}
    for t, p in quote.items():
        for f in found.get(t, ()):
            quoting.setdefault(f, set()).add(p)
    guards = sorted(f for f in readers if _PIN_TEST_FILE.search(f) and f not in changes
                    and (f in walkers or f in quoting))
    if not guards:
        return [], "✅ %s (guard tests) — no test under %s reads source text" % (SCANCALLS_RULE, ", ".join(roots))
    top = set(_floor_git(q.path, "ls-tree", "--name-only", q.merge_target).split())
    added = [(p, b) for p in changed for b in changes[p]["plus"]
             if not _PIN_IMPORT_LINE.search(b) and not _PIN_NO_BODY.match(b)]
    held: dict = {}
    texts = canon_assert.files_at(Path(q.path), q.merge_target, guards)      # [PREFIRE-READ-ONCE-1]
    for f in guards:
        if texts[f] is None:                                                 # git's own reason, as before: raises, or ""
            texts[f] = _floor_git(q.path, "show", "%s:%s" % (q.merge_target, f))
        for m in _GUARD_NAME.finditer(texts[f]):
            if _GUARD_CODE_NAME.search(m.group(1).strip("_.-")):
                held.setdefault(m.group(1), set()).add(f)
    adds: dict = {}
    common = []
    for name in sorted(held):
        rx = re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name))
        where = sorted({p for p, b in added if rx.search(b)})
        if not where:
            continue
        if len(held[name]) > maxn:
            common.append("%r in %d" % (name[:30], len(held[name])))
            continue
        for f in held[name]:
            adds.setdefault(f, []).append("holds %r, which the patch adds to %s" % (name[:30], _list(where, 2)))
    per_file: dict = {}
    for f in guards:
        why = []
        if f in quoting:
            why.append("quotes %s" % _list(sorted(quoting[f]), 2))
        if f in walkers:
            rts = guard_roots(f, texts[f], top)
            cov = changed if rts is None else [p for p in changed
                                               if any(p == r or p.startswith(r + "/") for r in rts)]
            if cov:
                why.append("walks %s, covering %s" % ("the whole repo (no folder literal)" if rts is None
                                                      else _list(sorted(rts), 2), _list(cov, 2)))
        why += adds.get(f, [])
        if why:
            per_file[f] = why
    problems = ["GUARD ❌ %s — %s reads source text and %s: run it on the patched tree and name it in '## DRY RUN "
                "(pasted)' (or under '## RULE #8'; a passing list-file line names many) (%s)"
                % (SCANCALLS_RULE, f, "; ".join(per_file[f][:2]), SCANCALLS_RULING)
                for f in sorted(per_file) if not _scancalls_named(f, dry, rule8, listed)]
    said = ("✅ %s (guard tests) — %d guard test(s) under %s read; %d cover a changed path or hold an added name, each "
            "in the DRY RUN or RULE #8" % (SCANCALLS_RULE, len(guards), ", ".join(roots), len(per_file)))
    if common:
        said += "; name too common (> %s %d): %s" % (GUARD_NAME_MAX_KEY, maxn, ", ".join(common[:3]))
    return _scancalls_cap(problems, "GUARD"), (None if problems else said)


def _calls_in(lines: list) -> dict:
    """{name: count} of the calls the lines make (import / comment lines, declarations, keywords, builtins skipped)."""
    out: dict = {}
    for b in lines:
        if _PIN_IMPORT_LINE.search(b) or _PIN_NO_BODY.match(b):
            continue
        decl = set(_CALLS_DECL.findall(b))
        md = _CALLS_METHOD_DECL.match(b)
        if md:
            decl.add(md.group(1))
        for m in _CALLS_CALL.finditer(b):
            name = m.group(1)
            if name in decl or name in _CALLS_SKIP or len(name) < 3:
                continue
            out[name] = out.get(name, 0) + 1
    return out


def new_calls(changes: dict, clients=(), client_calls=()) -> dict:
    """{name: [changed non-test source files whose added lines call it more often than their removed lines]}. A newly
    called function handed a client named in `clients` (apgc: `readPracticeAgentsBasic(medplum, …)`) newly reaches
    every name in `client_calls` (the client's methods a test spies on), labelled 'path (through name(client…))'."""
    out: dict = {}
    crx = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\(\s*(?:%s)\b" % "|".join(map(re.escape, clients))) \
        if clients else None
    for path, c in sorted(changes.items()):
        if c["kind"] == "deleted" or is_test_path(path) or _PIN_TEST_FILE.search(path) \
                or not _PIN_SOURCE.search(path) or path.endswith(".d.ts"):
            continue
        plus, minus = _calls_in(c["plus"]), _calls_in(c["minus"])
        for name, n in plus.items():
            if n > minus.get(name, 0):
                out.setdefault(name, []).append(path)
        if crx is None:
            continue

        def via(lines: list) -> dict:
            got: dict = {}
            for b in lines:
                if not (_PIN_IMPORT_LINE.search(b) or _PIN_NO_BODY.match(b)):
                    for m in crx.finditer(b):
                        if m.group(1) not in _CALLS_SKIP:
                            got[m.group(1)] = got.get(m.group(1), 0) + 1
            return got
        was = via(c["minus"])
        for fn, n in sorted(via(c["plus"]).items()):
            if n > was.get(fn, 0):
                for name in client_calls:
                    label = "%s (through %s(%s…))" % (path, fn, "/".join(clients))
                    if label not in out.setdefault(name, []):
                        out[name].append(label)
    return out


def call_count_judge(filepath: Path, changes: dict, q, entry: dict, rule8: list, dry: str,
                     listed: set) -> tuple[list[str], Optional[str]]:
    cfg = entry.get(CALLS_KEY)
    if cfg is None:
        return [], None
    if _floor_off(CALLS_ENV):
        return [], "— skipped: %s=off" % CALLS_ENV
    roots = cfg.get("roots") if isinstance(cfg, dict) else None
    counts = (cfg.get("counts") if isinstance(cfg, dict) else None) or list(CALLS_COUNTS_DEFAULT)
    if not (isinstance(roots, list) and roots and all(isinstance(r, str) and r.strip() for r in roots)
            and isinstance(counts, list) and all(isinstance(c, str) and c for c in counts)):
        return ["CALLS ❌ %s — repos.yaml %s is not {roots: [folders], counts?: [texts], max_tests?: n} (%r) (fails "
                "closed)" % (SCANCALLS_RULE, CALLS_KEY, cfg)], None
    maxt = cfg.get("max_tests")
    maxt = maxt if isinstance(maxt, int) and not isinstance(maxt, bool) and maxt > 0 else CALLS_MAX_DEFAULT
    clients = cfg.get("client_args") or []
    client_calls = cfg.get("client_calls") or []
    if not (isinstance(clients, list) and all(isinstance(c, str) and _PIN_IDENT.fullmatch(c) for c in clients)
            and isinstance(client_calls, list)
            and all(isinstance(c, str) and _PIN_IDENT.fullmatch(c) for c in client_calls)):
        return ["CALLS ❌ %s — repos.yaml %s.client_args / client_calls is not a list of names (%r) (fails closed)"
                % (SCANCALLS_RULE, CALLS_KEY, cfg)], None
    calls = new_calls(changes, clients if client_calls else (), client_calls)
    if not calls:
        return [], "✅ %s (call counts) — the patch newly calls no function" % SCANCALLS_RULE
    src = sorted(p for p, c in changes.items() if c["kind"] != "added" and _PIN_SOURCE.search(p)
                 and not is_test_path(p) and not _PIN_TEST_FILE.search(p))
    terms: dict = {}
    for p in src:
        if p.endswith(".py"):
            stem = posixpath.splitext(posixpath.basename(p))[0]
            for t in ("import %s" % stem, "from %s import" % stem):
                terms.setdefault(t, set()).add(p)
        else:
            for t in _floor_spec_terms(p):
                terms.setdefault(t, set()).add(p)
    counted = _floor_grep(q.path, q.merge_target, roots, counts)
    cand = sorted(f for f in set().union(*counted.values()) if _PIN_TEST_FILE.search(f) and f not in changes) \
        if counted else []
    if not cand or not terms:
        return [], "✅ %s (call counts) — %d new call(s); no counting test imports a changed file" % (
            SCANCALLS_RULE, len(calls))
    imp = _floor_grep(q.path, q.merge_target, cand, list(terms))
    reach: dict = {}
    for t, fs in imp.items():
        for f in fs:
            reach.setdefault(f, set()).update(terms[t])
    if not reach:
        return [], "✅ %s (call counts) — %d new call(s); no counting test imports a changed file" % (
            SCANCALLS_RULE, len(calls))
    names = _floor_grep(q.path, q.merge_target, sorted(reach), list(calls))
    hits: dict = {}
    texts = canon_assert.files_at(Path(q.path), q.merge_target,              # [PREFIRE-READ-ONCE-1]
                                  sorted(set().union(*names.values())))
    for name, fs in names.items():                 # named as a call, a spied / mocked name or a member: not prose
        rx = re.compile(r"(?<![\w$])%s\s*\(|['\"]%s['\"]|\.%s(?![\w$])" % ((re.escape(name),) * 3))
        for f in fs:
            text = texts[f] or ""
            if rx.search(text):
                hits.setdefault(name, set()).add(f)
    per_file: dict = {}
    common = []
    for name in sorted(hits):
        if len(hits[name]) > maxt:
            common.append("%s in %d" % (name, len(hits[name])))
            continue
        for f in hits[name]:
            per_file.setdefault(f, []).append("`%s` (newly called in %s)" % (name, _list(calls[name], 2)))
    problems = ["CALLS ❌ %s — %s counts calls, names %s and imports %s: run it on the patched tree and name it in "
                "'## DRY RUN (pasted)' (or under '## RULE #8') (%s)"
                % (SCANCALLS_RULE, f, "; ".join(sorted(per_file[f])[:3]), _list(sorted(reach[f]), 2), SCANCALLS_RULING)
                for f in sorted(per_file) if not _scancalls_named(f, dry, rule8, listed)]
    said = ("✅ %s (call counts) — %d new call(s); %d counting test(s) import a changed file; %d name one, each in the "
            "DRY RUN or RULE #8" % (SCANCALLS_RULE, len(calls), len(reach), len(per_file)))
    if common:
        said += "; too common (> %s.max_tests %d): %s" % (CALLS_KEY, maxt, ", ".join(common[:3]))
    return _scancalls_cap(problems, "CALLS"), (None if problems else said)


def dry_floor_judge(filepath: Path) -> tuple[list[str], list[str]]:
    """FLOOR. (problems, summaries) of SITSTR, SCANLIT, MOUNT, GUARD and CALLS for a brief; ([], []) when its repo has
    none of the five keys. Cached per brief file and mtime."""
    if os.environ.get(FLOOR_ENV, "").strip().lower() == "off":
        return [], ["FLOOR — skipped: %s=off" % FLOOR_ENV]
    repo = queue_header(filepath).get("repo")
    entry = _repo_entry(repo)
    if not any(k in entry for k in (SITSTR_KEY, SCANLIT_KEY, MOUNT_KEY, GUARD_KEY, CALLS_KEY)):
        return [], []
    try:
        key = (str(filepath), filepath.stat().st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _floor_cache:
        return _floor_cache[key]
    changes = _floor_changes(filepath)
    q = queue_repo(repo)
    if changes is None:
        res = ([], ["FLOOR — not judged: the brief names no readable patch (`~/_eos/….patch` or '## Apply patch:')"])
    elif q is None:
        res = (["FLOOR ❌ repo %s is not in repos.yaml `repos:`; the floor greps cannot judge this brief (fails closed)"
                % repo], [])
    else:
        text = _HTML_NOTE.sub(lambda m: "\n" * m.group(0).count("\n"), _read(filepath))
        dry = "\n".join(l for block in dry_run_blocks(text) for _, l in block)
        rule8 = _pin_rule8_lines(filepath)
        listed = _scancalls_listed(dry)                                   # [GUARD-LIST-FILE-1]
        problems, said = [], []
        for tag, fn in (("SITSTR", lambda: sit_string_judge(filepath, changes, q, entry, rule8)),
                        ("SCANLIT", lambda: scan_literal_judge(filepath, changes, q, entry, rule8, dry)),
                        ("MOUNT", lambda: mount_read_judge(filepath, changes, q, entry, dry)),
                        ("GUARD", lambda: guard_test_judge(filepath, changes, q, entry, rule8, dry, listed)),
                        ("CALLS", lambda: call_count_judge(filepath, changes, q, entry, rule8, dry, listed))):
            try:
                p, s = fn()
            except Exception as e:   # noqa: BLE001 — git missing, a bad ref: fail closed, said
                p, s = ["%s ❌ git at %s's %s failed (%s: %s); the check cannot judge this brief (fails closed; %s=off "
                        "skips the floor, said)" % (tag, repo, q.merge_target, type(e).__name__, e, FLOOR_ENV)], None
            problems += p
            if s:
                said.append("%s %s" % (tag, s))
        res = (problems, said)
    if key is not None:
        _floor_cache[key] = res
    return res


# ── SELECT: an ORCH patch that changes the gate's test selection is replayed, selection only ─────────────────────────
# [ORCH-SELECTION-REPLAY-LITE-1] (authors backlog 1498 ORCH-SELECTION-REPLAY-1; retro 12-04→12-11 §6 fix 5 / §13
# GUARDS-CLOSE; L-727; Roadmap v2-126 §4DD Inc 4 AC-GC-4; George 2026-12-11 "agree with recom"; RA-3: only adds a
# check). 1053 (two-hop) and the literal read grew clinical-mp's unit related set by +1811 files and three clinical gates
# timed out (2.0 h) before 1283 capped it. At enqueue (`prefire.py --enqueue`, never the fire) the patch of a meta-fire
# (ORCH) brief is handed to scripts/selection_replay.py: when it changes the selection code (what orchestrator.py's
# `_unit_scope` / `_sit_related_files` reach, or the repos.yaml keys they read), the related sets the merge target's
# code and the patched code pick are counted for the last three merged clinical-mp routes (their logs and merge
# commits) — no test runs — and a set that more than doubles or grows by more than 150 files refuses the brief. The
# replay's git work lives in that script (prefire stays free of it). Fails closed; PREFIRE_SELECTION_REPLAY=off skips
# it, said.
SELECT_ENV = "PREFIRE_SELECTION_REPLAY"
SELECT_RULE = "SELECTION-REPLAY"
SELECT_SCRIPT = Path(__file__).resolve().parent / "scripts" / "selection_replay.py"   # tests patch it
SELECT_TARGET = "clinical-mp"
_select_cache: dict = {}


def _select_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("selection_replay", SELECT_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def selection_replay_judge(filepath: Path) -> tuple[list[str], Optional[str]]:
    """SELECT. (problems, summary): problems are 'SELECT ❌ SELECTION-REPLAY — …' lines; summary is '✅ …', '— not
    applicable / judged …' or the off line; ([], None) for a brief whose repo is not meta-fire. Cached per brief file
    and mtime."""
    if os.environ.get(SELECT_ENV, "").strip().lower() == "off":
        return [], "— skipped: %s=off" % SELECT_ENV
    repo = queue_header(filepath).get("repo")
    if not _repo_entry(repo).get("meta_fire"):
        return [], None
    try:
        key = (str(filepath), filepath.stat().st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _select_cache:
        return _select_cache[key]
    patches = _pin_patch_texts(filepath)
    if not patches:
        res = ([], "— not judged: the brief names no readable patch (`~/_eos/….patch` or '## Apply patch:')")
    else:
        q, tq = queue_repo(repo), queue_repo(SELECT_TARGET)
        log_dir = (Path(__file__).resolve().parent / "logs"
                   / str(_repo_entry(SELECT_TARGET).get("log_subdir") or SELECT_TARGET))
        if q is None or tq is None:
            res = (["SELECT ❌ %s — repos.yaml names no %s project_dir; the replay cannot run (fails closed; %s=off "
                    "skips it, said)" % (SELECT_RULE, repo if q is None else SELECT_TARGET, SELECT_ENV)], None)
        else:
            try:
                res = _select_module().judge(patches, q.path, q.merge_target, tq.path, log_dir)
            except Exception as e:   # noqa: BLE001 — the script missing or raising: fail closed, said
                res = (["SELECT ❌ %s — the replay could not run (%s: %s) (fails closed; %s=off skips it, said)"
                        % (SELECT_RULE, type(e).__name__, e, SELECT_ENV)], None)
    if key is not None:
        _select_cache[key] = res
    return res


# [DRAFT-CHECK-1] S7-CORE-83 Lane B (RA-3: only adds a check; read-only). Tonight's lanes minted rows READY first and
# met the enqueue's refusals after (Lane B log: 20:27 A2 floor, 21:26 + 00:37 DRYWHEN "exit 0" — the same miss twice,
# 23:50 OPX-1 "none" with no reason, 00:37 PIN, 01:17 SCANLIT); each refusal is a re-cut after the mint. Run before the
# mint, `check` refuses A1 (row not READY) and — because A1 failed — skips DRY / LIVE / CLAIM, so a draft run hid those.
# `python3 prefire.py --draft <brief>` runs the enqueue's own checks with `draft=True` (DRY / LIVE / CLAIM run even when
# A1 fails), sorts the lines into problems and "expected before mint" (A1 / KROWS: a row missing or not READY; INPUTS:
# the brief's own briefs/ copy not made yet), prints one summary by class (DRAFT-CHECK-CLASSES-1) and exits 0 only when
# no problem is left. `check(…)` without `draft` is unchanged.
DRAFT_ROW_STATE = re.compile(r"^(?!.*unreadable)(A1 KANBAN — .*(missing from|, not READY|names no Kanban row)"
                             r"|KROWS ❌ .*(missing from|, not READY))")
_DRAFT_CLASS = re.compile(r"^\W*([A-Z][A-Z0-9#-]*(?: [A-Z][A-Z0-9-]+)?)")


def dry_family_problems(filepath: Path) -> list[str]:
    """DRY / LIVE / CLAIM (ORCH-PREFIRE-DRYRUN-GATE-1, SCRIPT-LIVE-PROBE-1, LANE-CLAIM-VERIFY-1) as `check` runs them."""
    return dry_run_problems(filepath) + live_run_problems(filepath) + claim_problems(filepath)


def draft_split(failures: list[str], filepath: Path) -> tuple[list[str], list[str]]:
    """[DRAFT-CHECK-1] (problems, expected before mint). Expected: an A1 / KROWS line about a row missing or not READY,
    and an INPUTS line saying the brief's own `briefs/<name>` copy does not exist yet. Everything else is a problem."""
    own = "/briefs/" + Path(filepath).name
    problems, expected = [], []
    for f in failures:
        own_copy = f.startswith("INPUTS ❌") and own in f and "does not exist" in f
        (expected if DRAFT_ROW_STATE.match(f) or own_copy else problems).append(f)
    return problems, expected


def draft_class(line: str) -> str:
    """[DRAFT-CHECK-CLASSES-1] the check a line came from: its leading capitalised tag (A1, KROWS, DRY, OPX-1, PIN …)."""
    m = _DRAFT_CLASS.match(line)
    return m.group(1).split(" ")[0] if m else "OTHER"


def draft_summary(problems: list[str], expected: list[str]) -> str:
    """[DRAFT-CHECK-CLASSES-1] one line: problems and expected lines counted by class, in first-seen order."""
    def by(lines):
        seen: dict = {}
        for l in lines:
            seen[draft_class(l)] = seen.get(draft_class(l), 0) + 1
        return ", ".join("%s %d" % kv for kv in seen.items())
    head = ("DRAFT ✅ ready to mint — 0 problems" if not problems
            else "DRAFT ⛔ %d problem(s) — %s" % (len(problems), by(problems)))
    return head + ("; %d expected before mint (%s)" % (len(expected), by(expected)) if expected else "")


def draft_check(filepath: Path) -> tuple[list[str], list[str]]:
    """[DRAFT-CHECK-1] the enqueue's checks on a draft (DRY / LIVE / CLAIM included when A1 fails), split."""
    return draft_split(check(filepath, enqueue=True, draft=True), filepath)


# ── [PREFIRE-REASON-STUB-1] S7-CORE-87 (dream DR-2026-12-17-1 (b); RA-3: only adds a refusal) ─────────────────────────
# scripts/brief_autofill.py --stubs writes a TODO-REASON stub where an OPX-1 reason, an ask's Rec or a SMOKE P-4 line is
# owed. A stub line can satisfy its own reader (a P-4 stub names the script, --dry-run and :8103), so a brief is refused
# at the fire, the enqueue and --draft while any line outside a code fence holds the word outside a `code span` (a span
# cites it). PREFIRE_REASON_STUB=off skips it.
STUB_ENV = "PREFIRE_REASON_STUB"
STUB_WORD = "TODO-REASON"
_STUB_CITED = re.compile(r"`[^`\n]*`")
STUB_SHOWN = 4


def stub_problems(filepath: Path) -> list[str]:
    """STUB. [] when off or when no unfenced line holds TODO-REASON outside a code span; else one refusal line."""
    if os.environ.get(STUB_ENV, "").strip().lower() == "off":
        return []
    hits = [(n, raw.strip()) for n, raw in _unfenced(_read(filepath)) if STUB_WORD in _STUB_CITED.sub(" ", raw)]
    if not hits:
        return []
    more = " (+%d more)" % (len(hits) - STUB_SHOWN) if len(hits) > STUB_SHOWN else ""
    return ["STUB ❌ PREFIRE-REASON-STUB — %d line(s) still hold a %s stub (scripts/brief_autofill.py --stubs): %s%s — "
            "write the reason in its place (dream DR-2026-12-17-1 (b); %s=off skips it)"
            % (len(hits), STUB_WORD, " | ".join('line %d "%s"' % (n, l[:90]) for n, l in hits[:STUB_SHOWN]), more,
               STUB_ENV)]


def check(filepath: Path, enqueue: bool = False, draft: bool = False) -> list[str]:
    """Return a list of assertion failures. Empty list == all checks pass. `enqueue` (the CLI's --enqueue,
    A11-QUEUED-ENQUEUE-1): a dependency still in queue/ is a wait the daemon keeps, not an A11 failure.
    `draft` ([DRAFT-CHECK-1]): DRY / LIVE / CLAIM run even when A1 fails (a draft's row is not minted yet)."""
    failures: list[str] = []

    failures += refire_problems(filepath)                               # REFIRE [REFIRE-CAP-2] H-2, at the fire
    if enqueue:
        failures += ask_problems(filepath)                              # ASK [ASK-LINT-1] at enqueue, not the fire
        failures += kanban_line_problems(filepath)                      # KROWS [KANBAN-LINE-EVERY-ROW-1] at enqueue
    a1, _ = check_kanban(filepath)
    if a1:
        failures.append(a1)
    if (draft or not a1) and dryrun_on():
        failures += dry_family_problems(filepath)                       # DRY / LIVE / CLAIM; [DRAFT-CHECK-1] draft

    line = _runtime_line(filepath)
    estimate = parse_declared_estimate(filepath)
    trigger = parse_microfire_trigger(filepath)
    # [ORCH-PREFIRE-PARSE-HAZARDS-1] (ii): an A2 SIZING failure says when the micro-fire line it saw is no trigger
    not_a_trigger = " " + MICROFIRE_NOT_A_TRIGGER if not trigger and microfire_line(filepath) is not None else ""
    regate_raw = regate_line(filepath)
    regate = parse_regate(filepath)
    applying = apply_line(filepath) is not None
    failures += apply_patch_problems(filepath)                          # APPLY [ORCH-APPLY-PATCH-1]

    if regate_raw is not None and regate is None:
        failures.append("A2 RE-GATE — '## Re-gate of: %s' is not '<route branch> <sha>' (ORCH-REGATE-GATE-ONLY-1)"
                        % regate_raw)
    elif regate is not None:
        pass  # [ORCH-REGATE-GATE-ONLY-1] gates only, no executor: the sizing floor is waived (report says so)
    elif applying:
        pass  # [ORCH-APPLY-PATCH-1] a saved patch, no executor: the sizing floor is waived (report says so)
    elif line and estimate is None:
        # [ORCH-PREFIRE-RUNTIME-1] D2: declared, but no route timeout can be read off it. A micro-fire
        # trigger waives the floor, not the timeout.
        failures.append("A2 RUNTIME — '%s' gives no route timeout; write '<n>-<m> min'"
                        % line.group(0).strip())
    elif estimate is None:
        if trigger:
            pass  # declared micro-fire: sizing floor waived by 5.9
        else:
            failures.append(
                "A2 SIZING — no '## Estimated runtime:' declared. "
                "Declare it (>= %dm, ideally 45-90 — System Prompt 5.19.3), or add "
                "'## Micro-fire trigger:' naming the P0-infra or P1-safety trigger (5.9)."
                % SIZING_FLOOR_MIN + not_a_trigger
            )
    elif estimate < SIZING_FLOOR_MIN and not trigger:
        failures.append(
            "A2 SIZING — declared estimate %dm is under the %dm floor "
            "(System Prompt 5.19.3). Re-scope, bundle per 5.12, or add "
            "'## Micro-fire trigger:' naming the P0-infra or P1-safety trigger (5.9)."
            % (estimate, SIZING_FLOOR_MIN) + not_a_trigger
        )

    hits = find_skip_sit(filepath)
    if hits:
        failures.append(
            "A8 SKIP-SIT — '--skip-sit' is invoked in the brief. It never belongs in "
            "a feature brief (System Prompt 5.5); gates now run pre-merge ([ORCH-1]). "
            "Offending line(s): %s" % " | ".join(hits[:3])
        )

    scope, why = parse_test_scope(filepath)
    if scope is None:
        failures.append(A9_REFUSAL + ("; %s" % why if why else ""))
    elif scope == "targeted":
        suites = find_full_suite_instructions(filepath)
        if suites:
            failures.append(
                "A10 FULL-SUITE — the brief is `## Test scope: targeted` but instructs a suite the "
                "orchestrator's pre-merge gate runs right after the executor (D-S7CORE30-05). Name the "
                "paths, or say it is not to be run on that line. Offending line(s): %s%s"
                % (" | ".join(suites[:3]), " (+%d more)" % (len(suites) - 3) if len(suites) > 3 else "")
            )

    deps, why = dependency_status(filepath, QUEUE_DIR, queue_repo)
    if why:
        failures.append("A11 DEPENDS-ON — the '## Depends-on:' line cannot be read: %s. Write %s, or no line "
                        "when the brief depends on no route" % (why, A11_GRAMMAR))
    unmet = [d for d in deps if not d.merged and not (enqueue and d.queued)]
    for d in unmet:
        if d.landed_unmet:
            print("⛔ Depends-on %s: %s — not met" % (d.stem, d.landed_unmet))
    if unmet:
        hints = other_repo_hints(filepath, unmet)
        failures.append("A11 DEPENDS-ON — not merged, so not fired: %s. A brief fires only once every route it "
                        "depends on is on its repo's merge target (F-289)%s"
                        % ("; ".join(map(str, unmet)), "".join("; %s" % hints[d.stem] for d in unmet
                                                                 if d.stem in hints)))

    failures += [v.line for v in check_opex(filepath) if not v.ok]     # OPX-1/-2/-3 [ORCH-OPEX-PREFIRE-1]
    failures += stub_problems(filepath)                                 # STUB [PREFIRE-REASON-STUB-1]
    failures += dependency_changes(filepath)[1]                         # DEPCHANGE [ORCH-NPM-FROZEN-1]
    failures += isodeps_problems(filepath)                              # ISODEPS [PREFIRE-ISOLATED-DEPS-REQUIRED-1]
    failures += testguard_problems(filepath)                            # TESTGUARD [PREFIRE-TEST-GUARD-1] HX-3
    failures += header_window_problems(filepath)                        # HDR [ORCH-PREFIRE-PARSE-HAZARDS-1]
    if dryrun_on():
        failures += brief_verify_problems(filepath)                     # VERIFY [ORCH-PREFIRE-DRYRUN-GATE-1]
        failures += named_input_problems(filepath)                      # INPUTS [ORCH-PREFIRE-DRYRUN-GATE-1]
    failures += med_dosage_problems(filepath)                           # MED [MED-DOSAGE-TRUTH-1]
    if enqueue:
        failures += pin_grep_judge(filepath)[0]                         # PIN [PREFIRE-PIN-GREP-1] at enqueue only
        failures += dry_required_problems(filepath)                     # DRYREQ [PREFIRE-DRY-TSC-SERVER-1] at enqueue only
        failures += dry_required_when_problems(filepath)                # DRYWHEN [PREFIRE-AGENT-GATE-RUN-1] at enqueue only
        failures += member_policy_sweep_judge(filepath)[0]              # MPSWEEP [PREFIRE-MEMBER-POLICY-SIT-SWEEP-1]
        failures += t1_driver_judge(filepath)[0]                        # T1WATCH [PREFIRE-UI-FLOW-T1-DRIVER-1]
        failures += dry_floor_judge(filepath)[0]                        # FLOOR [PREFIRE-SIT-STRING-GREP-1 …] at enqueue only
        failures += selection_replay_judge(filepath)[0]                 # SELECT [ORCH-SELECTION-REPLAY-LITE-1] at enqueue only
        failures += regate_enqueue_problems(filepath)                   # REGATE [REGATE-AT-ENQUEUE-1] at enqueue only
        failures += queue_overlap_judge(filepath)[0]                    # QOVL [QUEUE-OVERLAP-1] at enqueue only
        failures += stem_class_judge(filepath)[0]                       # STEMCLASS [QUEUE-STEM-CLASS-1] at enqueue only
        failures += selfcount_problems(filepath)                        # SELFCOUNT [BRIEF-SELF-CONSISTENCY-1]
        failures += a0check_problems(filepath)                          # A0CHECK [BRIEF-SELF-CONSISTENCY-1]
        failures += reseed_problems(filepath)                           # RESEED [AFTER-MERGE-RESEED-1]
        failures += smoke_problems(filepath)                            # SMOKE [PREFIRE-SCRIPT-SMOKE-1]
        failures += p2scope_problems(filepath)                          # P2SCOPE [BRIEF-P2-SCOPE-1]
        failures += bug_rows_problems(filepath)                         # BUGROWS [BUG-ROWS-PREFIRE-1] at enqueue only

    return failures


# ── [BUG-ROWS-PREFIRE-1] a brief's `## Bug rows:` line names rows the daemon's auto-close can close ──────────────────────
# S7-CORE-89 Lane L (L-883; RA-3: only adds a refusal). HRTO1's line `## Bug rows: BUG-S7CORE8-HRT-GU-ORACLE (P2;
# AI-USER-001 only since 19ba8ed4)` was enqueued clean; at its merge the daemon closed `AI-USER-001` and left the real row
# (SCA_Bug_Registry v1-729, closed by hand in v1-730). Of the daemon's 51 auto-closes to v1-730, four named no row
# (AI-USER-001, TEN-1, E-2, CD-12). At enqueue (and `--draft`, so finish_route step 0 / 4) the line is read by the
# daemon's own reader (scripts/bug_registry_write.ids_in — the line's own list, `(…)` notes dropped) and each ID is judged
# against the newest SCA_Bug_Registry_v1-N in the Kanban dir with the daemon's own judge (row_head): an ID not in it, or
# named there only inside other rows, is refused; a line whose own list holds words but no ID is refused (write the IDs,
# or `none (<why>)`). Not judged: no such line, a `none …` line, a brief whose `#!queue repo=` is not clinical-mp or
# orchestrator (the daemon closes SCA rows only), no readable registry. PREFIRE_BUG_ROWS=off skips it.
BUGROWS_ENV = "PREFIRE_BUG_ROWS"
BUGROWS_REPOS = ("clinical-mp", "orchestrator")
_BUGROWS_TAIL = " (BUG-ROWS-PREFIRE-1, L-883)"


def _bug_writer():
    """scripts/bug_registry_write.py — the daemon's reader and judge, imported from this file's scripts folder."""
    import sys
    here = str(Path(__file__).resolve().parent / "scripts")
    if here not in sys.path:
        sys.path.insert(0, here)
    import bug_registry_write
    return bug_registry_write


def bug_rows_problems_in(text: Optional[str], lines: list, name: str) -> list[str]:
    """BUGROWS lines for a `## Bug rows:` text against a registry's lines (`name` for the words); [] when clean."""
    if text is None:
        return []
    brw = _bug_writer()
    ids = brw.ids_in(text)
    if not ids:
        if brw.own_list(text).strip(" \t`*_:;,.·—–-"):
            return ["BUGROWS ❌ the `## Bug rows:` line names no Bug Registry ID outside its (…) notes: '%s' — write the "
                    "row IDs, comma-separated, or `none (<why>)`%s" % (text.strip()[:80], _BUGROWS_TAIL)]
        return []
    out = []
    for i in ids:
        if not brw._mentions(lines, i):
            out.append("BUGROWS ❌ '%s' is not in %s — the daemon's auto-close would leave it: name the row's own ID, or "
                       "put the word in a (…) note%s" % (i, name, _BUGROWS_TAIL))
        elif not brw.row_head(lines, i):
            out.append("BUGROWS ❌ '%s' is named only inside other rows of %s, never a row of its own — the daemon's "
                       "auto-close would close a word, not a row: name the row's own ID, or put it in a (…) note%s"
                       % (i, name, _BUGROWS_TAIL))
    return out


def bug_rows_problems(filepath: Path) -> list[str]:
    """[BUG-ROWS-PREFIRE-1] at enqueue (and --draft): the `## Bug rows:` line against the newest SCA Bug Registry."""
    if os.environ.get(BUGROWS_ENV, "").strip().lower() == "off":
        return []
    try:
        if queue_header(filepath).get("repo") not in BUGROWS_REPOS:
            return []
        brw = _bug_writer()
        text = brw.bug_line(filepath)
        if text is None:
            return []
        found = brw.newest(kanban_dir())
        if not found:
            return []
        lines = found[1].read_text(encoding="utf-8", errors="replace").split("\n")
    except Exception:   # an unreadable registry or brief is not judged here (A1 / HDR say what is unreadable)
        return []
    return bug_rows_problems_in(text, lines, found[1].name)


# ── [BRIEF-SELF-CONSISTENCY-1] a brief's counts and A0 anchors are read from the source, never typed ─────────────────────
# S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-5; George 2026-12-16 09:42 ET "agree with the rest of the recs"; RA-3).
# LGN1's P-1 said 14 tests while its saved patch had 15; OG1's A0-3 line differed from HEAD (STOP (a) read literally);
# executors caught both by judgement. At enqueue (and `--draft`):
#   SELFCOUNT  every "<N> new test(s)" in the brief (and "<N> test(s)" on the P-1 line when it states no result) must
#              equal the test cases the saved patch adds (python `def test_…`, vitest / jest `it(` / `test(` on `+` lines
#              of test files); no readable patch or no claim ⇒ not judged.
#   A0CHECK    each numbered A0 line whose command is `git grep … -- <paths>` or `git ls-files <paths>` and whose
#              expectation is "no output" / "one line" / "<N> line(s)" is run at the repo's merge target (git grep <ref>,
#              git ls-tree); a different count is refused. A brief with a `## Depends-on:` (a stacked base) or a repo /
#              ref that cannot be read is not judged. PREFIRE_SELF_CONSISTENCY=off skips both.
# (c) of the dream (a T2 prompt's "do not" list against each step's PASS) is a clinical-mp prompt check, not here.
# [A0-TRUE-AT-BASE-1] S7-CORE-99 Lane OR101 (Kanban 2635; George 2026-12-25 20:31 ET D-2, D-S7CORE98-41; L-923): ps1 stopped on
# 2026-12-22 on a pattern that matched 12 unrelated lines, 1 h 37 min; of 1,300 premise lines of the last 260 briefs more than half
# are of a form the check above never ran. Read now as well, at the same commit:
#   `<file>` contains `<text>` → N [and `<text>` → N]     the text stands N times in the file (a file that is not there: 0)
#   `git grep -c … -- <files>` → `<file>:N` or N          the sum of the counts
#   a second command on the same line, "nothing" for "no output", and a quoted `|` in a pattern
# A line that says nothing is there and cannot be run as written (a pipe, a grep with no `-- <files>`, a command with no file) is
# refused, since nobody can have run it. A brief with a `## Depends-on:` was never read; it is once every route it names is merged
# (all the large builds of 12-25 were such briefs). A refusal names what was found, and says so when every hit stands in a file the brief
# does not name: then the pattern is too wide. Other lines that cannot be read are not judged, as before.
SELFC_ENV = "PREFIRE_SELF_CONSISTENCY"
_PLINE = re.compile(r"^\s*-\s*\*\*P-(\d+):\*\*(.*)$", re.MULTILINE)
_NEW_TESTS = re.compile(r"(?<![\w.-])(\d+)\s+new\s+(?:unit\s+|python\s+|vitest\s+|pytest\s+)?(?:tests?|test cases?)\b"
                        r"(?!\s*(?:files?|ids?)\b)", re.IGNORECASE)
_P1_TESTS = re.compile(r"(?<![\w.-])(\d+)\s+tests?\b(?!\s*(?:files?|ids?)\b)", re.IGNORECASE)
_RESULT_WORDS = re.compile(r"\b(?:passed|failed|errors?|skipped)\b", re.IGNORECASE)
_PY_TEST_CASE = re.compile(r"^\+\s*(?:async\s+)?def\s+test_\w+\s*\(")
_JS_TEST_CASE = re.compile(r"^\+\s*(?:it|test)(?:\.(?:only|skip|concurrent|todo|fails|each))?\s*\(")
_A0_HEAD = re.compile(r"^##\s*A0\b.*$", re.MULTILINE)
_A0_WANT = {"no output": 0, "nothing": 0, "one line": 1, "two lines": 2, "three lines": 3}
_A0_ITEM = re.compile(r"^\s*(\d+)\.\s+(\S.*)$", re.MULTILINE)                  # [A0-TRUE-AT-BASE-1]
_A0_SPAN = re.compile(r"``(.+?)``(?!`)|`((?:\\`|[^`])+)`")
_A0_ARROW = re.compile(r"\s*(?:→|->|=>)\s*(\S.*)$")
_A0_COUNTED = re.compile(r"`[^`\s]+:(\d+)`")
_A0_COMMAND = re.compile(r"(?:git|grep|rg|ls|find|test)\b")
_A0_N = re.compile(r"^(\d+)\s+lines?\b")


def selfc_off() -> bool:
    return os.environ.get(SELFC_ENV, "").strip().lower() == "off"


def is_test_file(path: str) -> bool:
    """A test file by name: python test_*.py, a *.test.* / *.spec.* file, or a file under __tests__/."""
    base = posixpath.basename(path)
    return ((base.startswith("test_") and base.endswith(".py"))
            or bool(re.search(r"\.(?:test|spec)\.[cm]?[jt]sx?$", base)) or "/__tests__/" in "/" + path)


def patch_test_cases(text: str) -> int:
    """[BRIEF-SELF-CONSISTENCY-1] test cases a git patch adds: `+` lines of test files only."""
    n, cur = 0, None
    for line in text.splitlines():
        m = _DIFF_GIT.match(line)
        if m:
            cur = m.group(2)
            continue
        if cur is None or line.startswith("+++") or not is_test_file(cur):
            continue
        rx = _PY_TEST_CASE if cur.endswith(".py") else _JS_TEST_CASE
        n += 1 if rx.match(line) else 0
    return n


def selfcount_problems(filepath: Path) -> list[str]:
    if selfc_off():
        return []
    texts = _pin_patch_texts(filepath)
    if not texts:
        return []
    text = _read(filepath)
    claims = [(int(m.group(1)), m.group(0)) for m in _NEW_TESTS.finditer(text)]
    for m in _PLINE.finditer(text):
        if m.group(1) == "1" and not _RESULT_WORDS.search(m.group(2)):
            claims += [(int(c.group(1)), "P-1: " + c.group(0)) for c in _P1_TESTS.finditer(m.group(2))]
    have = sum(patch_test_cases(t) for t in texts)
    bad = [(n, said) for n, said in claims if n != have]
    if not bad:
        return []
    return ["SELFCOUNT ❌ the brief says %s but the saved patch adds %d test case(s) (def test_ / it( / test( on added "
            "lines of test files) — read the number from the patch, never type it (BRIEF-SELF-CONSISTENCY-1, "
            "DR-2026-12-15-5)" % ("; ".join("'%s'" % s for _, s in bad[:3]), have)]


def _a0_section(text: str) -> str:
    m = _A0_HEAD.search(text)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^##[ \t]", rest, re.MULTILINE)
    return rest[:nxt.start()] if nxt else rest


def _a0_want(words: str) -> Optional[int]:
    w = words.strip().strip(".").lower()
    for k, v in _A0_WANT.items():
        if w.startswith(k):
            return v
    m = _A0_N.match(w)
    return int(m.group(1)) if m else None


def _a0_argv(cmd: str, ref: str) -> Optional[list]:
    """The A0 command's git arguments at `ref` (no checkout), or None when it is not one this judge reads."""
    import shlex
    if "$(" in cmd or "`" in cmd.replace("\\`", ""):
        return None
    try:
        lex = shlex.shlex(cmd.replace("\\`", "`"), posix=True, punctuation_chars="|;&<>")     # an operator, not a `|` in a pattern
        lex.whitespace_split, lex.commenters = True, ""
        words = list(lex)
        if any(set(w) <= set("|;&<>") for w in words if w) and words != shlex.split(cmd.replace("\\`", "`")):
            return None
        words = shlex.split(cmd.replace("\\`", "`"))
    except ValueError:
        return None
    if any(w in ("|", ";", "&", "&&", "||", ">", "<", ">>") for w in words):
        return None
    opts = words[2:words.index("--")] if words[:2] == ["git", "grep"] and "--" in words else []
    if any(re.match(r"-[A-DF-Za-df-z]*[Of]|--(?:open-files|no-index|file\b)", w) for i, w in enumerate(opts) if not i or opts[i - 1] != "-e"):
        raise ValueError("an option that reads a pattern file, looks outside git or starts a program (-f, --no-index, -O)")
    if words[:2] == ["git", "grep"] and "--" in words:
        i = words.index("--")
        return ["grep", *words[2:i], ref, "--", *words[i + 1:]]
    if words[:2] == ["git", "ls-files"] and len(words) > 2 and not any(w.startswith("-") for w in words[2:]):
        return ["ls-tree", "-r", "--name-only", ref, "--", *words[2:]]
    return None


def _a0_claims(text: str) -> list[tuple]:
    """[A0-TRUE-AT-BASE-1] what one A0 item says: ("file", path, text, N) | ("cmd", command, N or None, is_count) |
    ("unread", what). A form that is not known gives nothing."""
    out, path = [], None
    for m in _A0_SPAN.finditer(text):
        span, after = m.group(1) or m.group(2), text[m.end():]
        if re.match(r"\s+contains\b", after):
            path = span.strip()
            continue
        arrow = _A0_ARROW.match(after)
        if path is not None and not span.startswith("git "):
            n = re.match(r"(\d+)\b", arrow.group(1)) if arrow else None
            if n:
                out.append(("file", path, span, int(n.group(1))))
            continue
        if not _A0_COMMAND.match(span):
            continue
        path = None
        if not arrow:
            if re.search(r"(?:→|->|=>)\s*(?:no output|nothing)\b", after.split(";")[0]):
                out.append(("unread", span))
            continue
        words, counts = arrow.group(1), bool(re.match(r"git grep\b(?:.*?\s)?(?:-[a-zA-Z]*c[a-zA-Z]*|--count)\s", span))
        want = _a0_want(words)                   # "three lines": lines of output, also for a count, as before this check
        by_count = counts and want is None
        if by_count:
            listed = _A0_COUNTED.findall(words.split(";")[0])
            bare = re.match(r"`?(\d+)\b", words)
            want = sum(map(int, listed)) if listed else int(bare.group(1)) if bare else None
        out.append(("cmd", span, want, by_count))
    return out


def _a0_hits(filepath: Path, got_text: str) -> str:
    """The files a "nothing there" line hit, and whether the brief names any of them."""
    files = list(dict.fromkeys(l.split(":", 2)[1] if re.match(r"[0-9a-f]{40}:", l) else l for l in got_text.splitlines() if l.strip()))
    if not files:
        return ""
    allowed = allowed_paths(filepath) or []
    own = [f for f in files if any(path_matches(f, a) for a in allowed)]
    return "; found in %s%s" % (", ".join(files[:3]) + (" (+%d more)" % (len(files) - 3) if len(files) > 3 else ""),
                                "" if own or not allowed else " — none of them a file this brief names: the pattern is too wide, ask "
                                "for the mark as a word of its own or name the files after `--`")


def a0check_problems(filepath: Path) -> list[str]:
    """A0CHECK. A judge that breaks on a line refuses the brief with the reason, never with a traceback."""
    try:
        return _a0check_problems(filepath)
    except Exception as e:                      # noqa: BLE001 — fails closed, said
        return ["A0CHECK ❌ the premise lines could not be judged (%s: %s) — write them in one of the known forms (`git grep … -- <files>` → "
                "no output, `<file>` contains `<text>` → N); fails closed (A0-TRUE-AT-BASE-1)" % (type(e).__name__, str(e)[:160])]


def _a0check_problems(filepath: Path) -> list[str]:
    if selfc_off():
        return []
    text = _read(filepath)
    sec = _a0_section(text)
    if not sec:
        return []
    if re.search(r"^##[ \t]*Depends-on:[ \t]*\S", text, re.MULTILINE):   # a stacked brief is read once all it stands on is merged
        try:
            deps, why = dependency_status(filepath, QUEUE_DIR, queue_repo)
        except Exception:                                                 # noqa: BLE001 — A11 says what is wrong with the line
            return []
        if why or not deps or not all(d.merged for d in deps):
            return []
    q = queue_repo(queue_header(filepath).get("repo") or "")
    if q is None or not q.path.is_dir():
        return []
    sha = canon_assert.git(q.path, "rev-parse", q.merge_target) or ""      # the one git reader (test_depends_on P5)
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        return []
    out = []
    items = [(m.group(1), c) for m in _A0_ITEM.finditer(sec) for c in _a0_claims(m.group(2))]     # [A0-TRUE-AT-BASE-1]
    texts = canon_assert.files_at(q.path, sha, sorted({c[1] for _, c in items if c[0] == "file"}))
    for n, c in items:
        if c[0] == "file":
            text, want = texts.get(c[1]) or "", c[3]
            got = text.count(c[2])
            padded = c[2][1:-1] if c[2][:1] == c[2][-1:] == " " else None          # `` `x` `` : the spaces are the quoting's
            if got != want and not (padded and text.count(padded) == want):
                out.append("A0CHECK ❌ A0 %s `%s` holds `%s` %d time(s) at %s %s%s; the brief expects %d — the executor reads this as "
                           "STOP (a): re-read it at the merge target (A0-TRUE-AT-BASE-1, D-S7CORE98-41)"
                           % (n, c[1], c[2][:100], got, q.merge_target, sha[:8], "" if texts.get(c[1]) is not None else
                              " (the file is not there)", want))
            continue
        try:
            want, argv = (0, None) if c[0] == "unread" else (c[2], _a0_argv(c[1], sha))
        except ValueError as e:
            out.append("A0CHECK ❌ A0 %s `%s` uses %s: this check does not run it — write the pattern itself (A0-TRUE-AT-BASE-1, "
                       "D-S7CORE98-41)" % (n, c[1][:120], e))
            continue
        if argv is None and want == 0:
            out.append("A0CHECK ❌ A0 %s `%s` says that nothing is there and cannot be run as it is written (write `git grep … -- "
                       "<files>` or `git ls-files <files>`, no pipe) — a line nobody could run was not run (A0-TRUE-AT-BASE-1, "
                       "D-S7CORE98-41)" % (n, c[1][:120]))
        if want is None or argv is None:
            continue
        got_text = canon_assert.git(q.path, *argv)         # None: git grep found nothing (exit 1) — 0 lines
        lines = [l for l in (got_text or "").splitlines() if l.strip()]
        ends = [l.rsplit(":", 1)[-1].strip() for l in lines]                   # `-h` gives the number alone
        got = sum(int(x) for x in ends if x.isdigit()) if c[3] else len(lines)
        if got != want:
            out.append("A0CHECK ❌ A0 %s `%s` gives %d %s at %s %s; the brief expects %d%s — the executor reads "
                       "this as STOP (a): re-read it at the merge target (BRIEF-SELF-CONSISTENCY-1, DR-2026-12-15-5)"
                       % (n, c[1][:120], got, "hit(s)" if c[3] else "line(s)", q.merge_target, sha[:8], want,
                          _a0_hits(filepath, got_text or "") if want == 0 else ""))
    return out


# ── [AFTER-MERGE-RESEED-1] a changed cadence table or baseline template says what is seeded again after the merge ───────
# S7-CORE-99 Lane OR101 (Kanban 2655 (1); L-744, D-S7CORE77-16; RA-3: only adds a refusal). 1306r and 1287r changed what the test
# store is seeded from and nobody seeded it again: the nightly of 2026-12-09 was red in 3 live-store files. The rule stood on the
# Boot Card as "enforced by code" and was not. At enqueue (and `--draft`): a brief whose patch or ALLOWED FILES name a path under
# its repo's `after_merge_reseed` (config/repos.yaml) has a line "AFTER MERGE reseed: <what, or none (<why>)>" outside a fence, or
# says it in its '## AFTER MERGE' section. PREFIRE_RESEED=off skips it.
RESEED_ENV = "PREFIRE_RESEED"
RESEED_KEY = "after_merge_reseed"
_RESEED_LINE = re.compile(r"AFTER[ -]MERGE\W{0,4}\s*reseed\W*[:—–-]\s*(?P<what>.*)$", re.IGNORECASE)
_AFTER_MERGE = re.compile(r"^##[ \t]*AFTER MERGE\b.*$", re.IGNORECASE)
_RESEED_NONE = re.compile(r"\b(?:none|no reseed|not needed|n/a)\b", re.IGNORECASE)


def reseed_problems(filepath: Path) -> list[str]:
    if os.environ.get(RESEED_ENV, "").strip().lower() == "off":
        return []
    repo = queue_header(filepath).get("repo")
    paths = _repo_entry(repo).get(RESEED_KEY)
    if paths is None:
        return []
    if not (isinstance(paths, list) and paths and all(isinstance(p, str) and p.strip() for p in paths)):
        return ["RESEED ❌ repos.yaml %s.%s is not a list of paths (%r); the check cannot judge this brief (fails closed; %s=off "
                "skips it)" % (repo, RESEED_KEY, paths, RESEED_ENV)]
    changed = set(patch_changed_paths(filepath) or ()) | set(allowed_paths(filepath) or ())
    hit = sorted(c for c in changed if any(path_matches(c, p) for p in paths))
    if not hit:
        return []
    said, inside = [], False
    for _, raw in _unfenced(_read(filepath)):
        if _SECTION_END.match(raw):
            inside = bool(_AFTER_MERGE.match(raw))
        m = _RESEED_LINE.search(raw)
        if m:
            said.append(m.group("what"))
        elif inside and re.search(r"\breseed", raw, re.IGNORECASE):
            said.append(raw)
    good = []
    for s in said:
        none = _RESEED_NONE.search(s)
        if len(_WORD.findall(_MD.sub("", s[none.end():]))) >= 3 if none else _WORD.search(s):
            good.append(s)
    if good:
        return []
    return ["RESEED ❌ the brief changes %s, which the test store is seeded from, and %s: write 'AFTER MERGE reseed: <command>', or "
            "'none (<why, 3+ words>)' (AFTER-MERGE-RESEED-1, D-S7CORE77-16)"
            % (_list(hit, 3), "says 'none' with no reason" if said else "no line says what is seeded again after the merge")]


# ── [BRIEF-P2-SCOPE-1] P-2 names only test files the patch changes; unchanged pins go on a GATE RUNS line ───────────────
# S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-3; George 2026-12-16 09:42 ET "agree with the rest of the recs"; RA-3).
# 7 of 7 clinical routes on 12-15 listed unchanged pins under P-2, which the executor's invocation does not let it run
# ("The brief lists them in P-2, but the patch does not change them … The gate runs them", MW1). At enqueue / --draft a
# test file on the P-2 line that no patch of the brief changes is refused; it belongs on a `- **GATE RUNS:**` line
# (scripts/brief_autofill.py moves it there). No readable patch ⇒ not judged. PREFIRE_P2_SCOPE=off skips it.
P2SCOPE_ENV = "PREFIRE_P2_SCOPE"
_TEST_TOKEN = re.compile(r"[\w./@-]+\.(?:py|[cm]?[jt]sx?)")


def p2_test_files(text: str) -> list[str]:
    """The test files the P-2 line names (in order, once each)."""
    out = []
    for m in _PLINE.finditer(text):
        if m.group(1) == "2":
            for t in _TEST_TOKEN.findall(m.group(2)):
                if is_test_file(t) and t not in out:
                    out.append(t)
    return out


def patch_changed_paths(filepath: Path) -> Optional[set]:
    """[BRIEF-P2-SCOPE-1] every path the brief's patch(es) touch; None when there is no readable patch or one cannot be
    judged (patch_files says why)."""
    texts = _pin_patch_texts(filepath)
    parsed = [patch_files(t) for t in texts]
    if not texts or any(why for _, why in parsed):
        return None
    return {path for files, _ in parsed for path, _kind in files}


def p2scope_problems(filepath: Path) -> list[str]:
    changed = None if os.environ.get(P2SCOPE_ENV, "").strip().lower() == "off" else patch_changed_paths(filepath)
    if changed is None:
        return []                                   # off, no readable patch, or one that cannot be judged
    stale = [f for f in p2_test_files(_read(filepath)) if f not in changed]
    if not stale:
        return []
    return ["P2SCOPE ❌ P-2 names %s, which the patch does not change — the executor runs only the files a patch adds "
            "or changes; put them on a '- **GATE RUNS:**' line (scripts/brief_autofill.py does) (BRIEF-P2-SCOPE-1, "
            "DR-2026-12-16-3)" % ", ".join("`%s`" % f for f in stale[:6])]


# ── [PREFIRE-SCRIPT-SMOKE-1] a new or changed operator script that talks to a live store is run once, dry, on :8103 ─────
# S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-4; George 2026-12-16 09:42 ET "agree with the rest of the recs"; RA-3;
# L-681 / L-684 family). HRR1 merged scripts/reap-sit-leaked-memberships.ts; its first real run (E-2 dry run, 12-15 15:3x)
# crashed in its Node login (sessionStorage undefined) — planner unit tests had never executed the login path. At
# enqueue / --draft: a patch that adds or changes an executable under scripts/ (.py .sh .ts .mts .js .mjs) whose added
# code — or, for a changed file, its text at the merge target — names a live store (Medplum client / :8103 / FHIR R4
# URL / psql / DATABASE_URL), outside comments, needs a `- **P-4:**` line that runs it with `--dry-run` against
# synthetic :8103; else refused. PREFIRE_SCRIPT_SMOKE=off skips it.
SMOKE_ENV = "PREFIRE_SCRIPT_SMOKE"
_SMOKE_SCRIPT = re.compile(r"(?:^|/)scripts/[^\s]+\.(?:py|sh|[cm]?[jt]s)$")
_LIVE_STORE = re.compile(r"MedplumClient|new\s+Medplum\b|@medplum/core|localhost:8103|:8103\b|/fhir/R4\b|\bpsql\b"
                         r"|DATABASE_URL")
_COMMENT = re.compile(r"^\s*(?:#|//|\*|/\*)")


def _added_lines(text: str) -> dict:
    """{path: [added line bodies]} of a git patch."""
    out: dict = {}
    cur = None
    for line in text.splitlines():
        m = _DIFF_GIT.match(line)
        if m:
            cur = out.setdefault(m.group(2), [])
            continue
        if cur is not None and line.startswith("+") and not line.startswith("+++"):
            cur.append(line[1:])
    return out


def smoke_problems(filepath: Path) -> list[str]:
    if os.environ.get(SMOKE_ENV, "").strip().lower() == "off":
        return []
    texts = _pin_patch_texts(filepath)
    if not texts:
        return []
    kinds = {}
    added: dict = {}
    for t in texts:
        kinds.update(dict(patch_files(t)[0]))
        for p, lines in _added_lines(t).items():
            added.setdefault(p, []).extend(lines)
    q = queue_repo(queue_header(filepath).get("repo") or "")
    hits = []
    for path, kind in sorted(kinds.items()):
        if kind == "deleted" or not _SMOKE_SCRIPT.search(path) or is_test_file(path):
            continue
        body = [l for l in added.get(path, []) if not _COMMENT.match(l)]
        if kind == "modified" and q is not None and q.path.is_dir():
            text = canon_assert.git(q.path, "show", "%s:%s" % (q.merge_target, path)) or ""
            body += [l for l in text.splitlines() if not _COMMENT.match(l)]
        m = next((_LIVE_STORE.search(l) for l in body if _LIVE_STORE.search(l)), None)
        if m:
            hits.append((path, m.group(0)))
    if not hits:
        return []
    text = _read(filepath)
    p4 = [m.group(2) for m in _PLINE.finditer(text) if m.group(1) == "4"]
    ok = [h for h in hits if any(posixpath.basename(h[0]) in l and "--dry-run" in l and "8103" in l for l in p4)]
    bad = [h for h in hits if h not in ok]
    if not bad:
        return []
    return ["SMOKE ❌ %s talks to a live store (%s) and no '- **P-4:**' line runs it with --dry-run against synthetic "
            ":8103 — an operator script is run once inside its own route (PREFIRE-SCRIPT-SMOKE-1, DR-2026-12-16-4, "
            "L-685 candidate)" % (", ".join("`%s`" % p for p, _ in bad[:4]), ", ".join(sorted({w for _, w in bad})))]



# ── [QUEUE-OVERLAP-1 / QUEUE-STACK-APPLY-1 / QUEUE-OVERLAP-REPORT-1] two queued briefs that change one file ────────────
# S7-CORE-83 Lane B 2026-12-13 (RA-3: only adds a check). Two lanes' bundles sat in queue/ changing the same file with no
# word of each other: 00phcc1 (copies an order's hold onto its result report) and 00ss1 (results a draw as several
# reports) both edit src/lib/clinical/labs/synth-result-generator.ts; ss1's patch no longer applies once phcc1 lands and
# its brief never names phcc1 — found by hand (Lane B run 8, 21:3x ET), not by any check. At enqueue (`prefire.py
# --enqueue`; a queued brief is never set aside by it) prefire reads the patch(es) this brief names and those of every
# brief of the same repo in queue/ (top level only: held, parked, done and failed are not queued work), and refuses for
# each queued brief that changes a path this one changes until that brief's stem is named on a line under
# '## Queue overlap' with what was checked (>= 3 words besides the stem), or on the '## Depends-on:' line
# (QUEUE-OVERLAP-1). For an overlap, the refusal and the ✅ line say whether this brief's patch still applies on the
# repo's merge target with every queued patch of the repo that sorts before it applied first, in filename order — the
# order the daemon fires them (QUEUE-STACK-APPLY-1; `git apply --check` on a `git archive` copy, done by
# scripts/queue_stack.py; a note, never a refusal on its own: the executor builds from the brief). `prefire.py --queue-overlap [<queue dir>]` prints the same for every
# queued brief, read-only (QUEUE-OVERLAP-REPORT-1). No readable patch: not judged, said. PREFIRE_QUEUE_OVERLAP=off skips
# it, said on every enqueue.
QOVL_ENV = "PREFIRE_QUEUE_OVERLAP"
QOVL_RULE = "QUEUE-OVERLAP"
QOVL_HEADING = re.compile(r'^##[ \t]*Queue overlap\b[^\n]*$', re.MULTILINE | re.IGNORECASE)
QOVL_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")
QOVL_SHOWN = 5                                  # shared paths named per overlap before "(+N more)"
QOVL_STACK_TIMEOUT = 300                        # seconds per git step of one stack


def qovl_off() -> bool:
    return os.environ.get(QOVL_ENV, "").strip().lower() == "off"


def brief_patch_paths(filepath: Path) -> set:
    """Every path the brief's readable patch(es) touch (both sides of a rename)."""
    out: set = set()
    for text in _pin_patch_texts(filepath):
        out.update(p for p, _ in patch_files(text)[0])
    return out


def queue_overlap_section(filepath: Path) -> str:
    """The text under '## Queue overlap', up to the next '## ' heading; '' when the brief has none."""
    text = _read(filepath)
    m = QOVL_HEADING.search(text)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r'^##[ \t]', rest, re.MULTILINE)
    return rest[:nxt.start()] if nxt else rest


def qovl_named(section: str, stem: str) -> bool:
    """A line of the section names `stem` (as queued, `.md` optional) with >= 3 words of what was checked."""
    for line in section.splitlines():
        if stem in line:
            rest = line.replace(stem + ".md", " ").replace(stem, " ")
            if len(QOVL_WORD.findall(rest)) >= 3:
                return True
    return False


def _queued_of_repo(repo: Optional[str], queue_dir: Path, own: str) -> list:
    """The briefs of `repo` in queue/ (top level), fire order, without the brief named `own`."""
    return [f for f in sorted(Path(queue_dir).glob("*.md"))
            if f.is_file() and f.name != own and queue_header(f).get("repo") == repo]


def queue_overlaps(filepath: Path, queue_dir: Optional[Path] = None) -> tuple[list, Optional[str]]:
    """([(queued name, [shared paths], 'before' | 'after')], None) for every brief of this brief's repo in queue/ whose
    patch changes a path this brief's patch changes; ([], why) when not judged."""
    mine = brief_patch_paths(filepath)
    if not mine:
        return [], "the brief names no readable patch (`~/_eos/….patch` or '## Apply patch:')"
    own = Path(filepath).name
    out = []
    for f in _queued_of_repo(queue_header(filepath).get("repo"), Path(queue_dir or QUEUE_DIR), own):
        shared = sorted(mine & brief_patch_paths(f))
        if shared:
            out.append((f.name, shared, "before" if f.name < own else "after"))
    return out, None


QSTACK_SCRIPT = Path(__file__).resolve().parent / "scripts" / "queue_stack.py"   # tests patch it


def _qstack_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("queue_stack", QSTACK_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def queue_stack_apply(filepath: Path, queue_dir: Optional[Path] = None) -> str:
    """QUEUE-STACK-APPLY-1. One phrase: does this brief's patch apply on the repo's merge target with every queued patch
    of the repo that sorts before it applied first (filename order = fire order)? The git work is scripts/queue_stack.py's
    (prefire runs no process of its own). Never raises."""
    repo = queue_header(filepath).get("repo")
    q = queue_repo(repo) if repo else None
    if q is None:
        return "stack not judged: repo %s is not in repos.yaml `repos:`" % (repo or "(none)")
    own = Path(filepath).name
    ahead = [(f.name, _pin_patch_texts(f)) for f in _queued_of_repo(repo, Path(queue_dir or QUEUE_DIR), own)
             if f.name < own]
    try:
        return _qstack_module().stack_apply(str(q.path), q.merge_target, ahead, _pin_patch_texts(filepath),
                                            QOVL_STACK_TIMEOUT)
    except Exception as e:   # noqa: BLE001 — a note, never a refusal: said
        return "stack not judged: %s: %s" % (type(e).__name__, str(e)[:120])


def queue_overlap_judge(filepath: Path, queue_dir: Optional[Path] = None) -> tuple[list[str], Optional[str]]:
    """QOVL. (problems, summary): problems are 'QOVL ❌ QUEUE-OVERLAP — …' lines; summary '✅ …' or '— not judged: …',
    None when off."""
    if qovl_off():
        return [], None
    overlaps, why = queue_overlaps(filepath, queue_dir)
    if why:
        return [], "— not judged: %s" % why
    if not overlaps:
        return [], "✅ %s — no queued brief of this repo changes a path this patch changes" % QOVL_RULE
    stack = queue_stack_apply(filepath, queue_dir)
    section = queue_overlap_section(filepath)
    deps = {s for s, _ in parse_depends_on(filepath)[0]}
    problems, named = [], []
    for name, shared, when in overlaps:
        stem = name[:-3]
        files = ", ".join(shared[:QOVL_SHOWN]) + (" (+%d more)" % (len(shared) - QOVL_SHOWN)
                                                 if len(shared) > QOVL_SHOWN else "")
        if stem in deps or qovl_named(section, stem):
            named.append("%s (%s%s)" % (stem, files, "; Depends-on" if stem in deps else ""))
        else:
            problems.append("QOVL ❌ %s — %s also changed by queued %s, which fires %s this one; stack: %s. Name %s "
                            "on a line under '## Queue overlap' with what you checked (>= 3 words), or on "
                            "'## Depends-on:' (%s=off skips it, said)" % (QOVL_RULE, files, name, when, stack, stem,
                                                                         QOVL_ENV))
    if problems:
        return problems, None
    return [], "✅ %s — %d overlap(s) named: %s; stack: %s" % (QOVL_RULE, len(named), "; ".join(named), stack)


def queue_overlap_report(queue_dir: Optional[Path] = None) -> tuple[list[str], bool]:
    """QUEUE-OVERLAP-REPORT-1 (`prefire.py --queue-overlap [<queue dir>]`, read-only): one line per queued brief, in
    fire order — its overlaps with the queued briefs of its repo and its stack. (lines, clean): clean is False when a
    brief's patch does not apply on its stack."""
    return queue_overlap_lines(queue_overlap_rows(queue_dir))


def qovl_names(filepath: Path, stem: str) -> bool:
    """[QUEUE-OVERLAP-REPORT-NAMED-1] `filepath` names `stem` — on '## Depends-on:' or on a '## Queue overlap' line with
    >= 3 words (the enqueue check's own test). Never raises: an unreadable brief names nothing."""
    try:
        return (stem in {s for s, _ in parse_depends_on(filepath)[0]}
                or qovl_named(queue_overlap_section(filepath), stem))
    except Exception:
        return False


def queue_overlap_rows(queue_dir: Optional[Path] = None) -> list:
    """The report's rows, fire order: {name, repo, why, overlaps: [(other, shared, when, named)], stack}. `when` is the
    OTHER brief's fire position against this one; `named` = either brief names the other (QUEUE-OVERLAP-REPORT-NAMED-1),
    so both lines of a pair agree."""
    qd = Path(queue_dir or QUEUE_DIR)
    rows = []
    for f in sorted(qd.glob("*.md")):
        if not f.is_file():
            continue
        overlaps, why = queue_overlaps(f, qd)
        row = {"name": f.name, "repo": queue_header(f).get("repo") or "?", "why": why, "overlaps": [], "stack": None}
        if not why:
            row["stack"] = queue_stack_apply(f, qd)
            row["overlaps"] = [(n, s, when, qovl_names(f, n[:-3]) or qovl_names(qd / n, f.name[:-3]))
                               for n, s, when in overlaps]
        rows.append(row)
    return rows


def queue_overlap_lines(rows: list) -> tuple[list[str], bool]:
    """(lines, clean) of queue_overlap_rows. [QUEUE-OVERLAP-REPORT-WORDING-1] each overlap reads from this brief's side:
    '<other> fires before|after it (<paths>; named|not named)'. clean is False when a stack does not apply."""
    lines, clean = [], True
    for r in rows:
        if r["why"]:
            lines.append("%s [%s] — not judged: %s" % (r["name"], r["repo"], r["why"]))
            continue
        clean = clean and not r["stack"].startswith("does NOT")
        ov = "; ".join("%s fires %s it (%s; %s)" % (n, when, ", ".join(s[:QOVL_SHOWN]),
                                                    "named" if named else "not named")
                       for n, s, when, named in r["overlaps"]) or "no overlap"
        lines.append("%s [%s] — %s; stack: %s" % (r["name"], r["repo"], ov, r["stack"]))
    return lines, clean


def queue_overlap_summary(rows: list) -> str:
    """[QUEUE-OVERLAP-REPORT-SUMMARY-1] '<P> overlap pair(s), <U> not named; <S> stack(s) do NOT apply' — each pair once."""
    pairs = {}
    for r in rows:
        for n, _shared, _when, named in r["overlaps"]:
            pairs[frozenset((r["name"], n))] = named
    bad = sum(1 for r in rows if (r["stack"] or "").startswith("does NOT"))
    return "%d overlap pair(s), %d not named; %d stack(s) do NOT apply" % (
        len(pairs), sum(1 for v in pairs.values() if not v), bad)


def queue_overlap_main(queue_dir: Optional[Path] = None) -> int:
    """`prefire.py --queue-overlap [<queue dir>]`: the lines, then the summary line; 0 only when every stack applies."""
    rows = queue_overlap_rows(queue_dir)
    lines, clean = queue_overlap_lines(rows)
    print("=== queue overlap: %d queued brief(s)" % len(lines))
    for line in lines:
        print("  %s" % line)
    print("=== %s" % queue_overlap_summary(rows))
    return 0 if clean else 1


# [PREFIRE-NPM-HOOK-NOTE-1] (Kanban 886) — the executor's npm hook (executor/hooks/npm_frozen.py, ORCH-NPM-FROZEN-1)
# refuses `npm exec`, a bare `npx <tool>` (no `--no-install`) and every npm subcommand off its list. A brief that tells
# the executor to run one costs a refusal at best (865r, 2026-11-22: the executor re-wrote `npx vitest` as
# `npx --no-install vitest`) and a STOP at worst (873: its A0-3 `npm exec` was refused, nothing built, a re-fire owed).
# prefire now names each such command with the hook's own line — a NOTE printed beside the verdict, never a failure:
# the executor can still re-write it, and a brief already queued is never set aside for it.
NPM_HOOK = Path(__file__).resolve().parent / "executor" / "hooks" / "npm_frozen.py"     # tests patch it
NPM_NOTE_MAX = 5
_NPM_CMD_SPAN = re.compile(r"`((?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*(?:timeout\s+\S+\s+)?(?:npx|npm)\s[^`\n]*)`")
_DIFF_FENCE = re.compile(r"^```diff\b.*?^```", re.MULTILINE | re.DOTALL)


def _npm_hook():
    """The hook module, loaded from its file (it is a script, not a package); None when it cannot be loaded."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location("_prefire_npm_frozen", NPM_HOOK)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def npm_hook_notes(filepath: Path) -> list[str]:
    """Each distinct backticked `npx …` / `npm …` command in the brief (outside a ```diff fence — patch text is data)
    that the hook would refuse when run at the brief's repo root (`project_dir` of its `#!queue … repo=`), with the
    hook's line, at most NPM_NOTE_MAX. [] when the repo or the hook cannot be read (nothing judged, nothing said)."""
    entry = _repo_entry(queue_header(filepath).get("repo"))
    project = entry.get("project_dir")
    hook = _npm_hook() if project else None
    if hook is None:
        return []
    text = _DIFF_FENCE.sub("", _read(filepath))
    seen, notes = set(), []
    for m in _NPM_CMD_SPAN.finditer(text):
        cmd = m.group(1).strip()
        if cmd in seen:
            continue
        seen.add(cmd)
        try:
            why = hook.judge_text(cmd, str(project), {}, 0)
        except Exception:
            continue
        if why:
            notes.append("NPM ⚠ `%s` — the executor's npm hook refuses it: %s"
                         % (cmd if len(cmd) <= 90 else cmd[:89] + "…", " ".join(str(why).split())[:200]))
    return notes[:NPM_NOTE_MAX] + (["NPM ⚠ … and %d more" % (len(notes) - NPM_NOTE_MAX)] if len(notes) > NPM_NOTE_MAX else [])


def _timeout_detail(filepath: Path, timeout: Optional[tuple[int, str, int]]) -> str:
    """[ORCH-PREFIRE-RUNTIME-1] D2: the pass line's timeout. `timeout` is what the fire resolved —
    orchestrator.prefire_timeout: (minutes, source, minutes asked before the hard cap). Without it (this
    module's CLI) the line can say only what the runtime line asks."""
    if timeout is not None:
        minutes, source, asked = timeout
        clamp = " ⚠ clamped to %d min from %d" % (minutes, asked) if asked > minutes else ""
        return "timeout %d min (%s)%s" % (minutes, source, clamp)
    asks = runtime_timeout(filepath)
    if asks is None:
        return "timeout: none declared — the fire's default"
    return ("timeout %d min (Estimated runtime × %s — the fire applies TONI_TIMEOUT_MIN and the hard cap)"
            % (asks, RUNTIME_TIMEOUT_FACTOR))


# ── [OPX5-PREFIRE-REFUSALS-1] S7-CORE-87: every refused CLI run is one line in logs/opx/prefire-refusals.ndjson ─────────
# The EOS OPX-5 row has said "prefire A12–A14 refusals not measured — not logged to a file this script reads" since
# S7-CORE-77. The CLI (`prefire.py <brief>` / `--enqueue`) appends {at, brief, mode, classes: {class: lines}} when it
# refuses; scripts/opx5.py cell 4 counts them. Best effort: a write that fails is one stderr line, never a refusal.
# Only the CLI writes (report()'s in-process callers do not); PREFIRE_REFUSAL_LOG=off writes nothing.
REFUSAL_LOG_ENV = "PREFIRE_REFUSAL_LOG"
REFUSAL_LOG = Path(__file__).resolve().parent / "logs" / "opx" / "prefire-refusals.ndjson"


def refusal_classes(failures: list[str]) -> dict:
    """{class tag: lines} of refusal lines, the tag read as `draft_class` reads it."""
    out: dict = {}
    for f in failures:
        c = draft_class(f)
        out[c] = out.get(c, 0) + 1
    return out


def log_refusal(filepath: Path, failures: list[str], enqueue: bool, log: Optional[Path] = None) -> None:
    """[OPX5-PREFIRE-REFUSALS-1] one JSON line for a refused CLI run; never raises."""
    if not failures or os.environ.get(REFUSAL_LOG_ENV, "").strip().lower() == "off":
        return
    log = log or REFUSAL_LOG
    entry = {"at": datetime.now().astimezone().replace(microsecond=0).isoformat(), "brief": Path(filepath).name,
             "mode": "enqueue" if enqueue else "fire", "classes": refusal_classes(failures)}
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as e:
        print("  (refusal not logged: %s)" % e)


def report(filepath: Path, timeout: Optional[tuple[int, str, int]] = None, enqueue: bool = False,
           refusals: Optional[list] = None) -> bool:
    """Run the assertions and print the verdict. True == cleared to fire (with `enqueue`: cleared to enqueue — a
    dependency still in queue/ is a wait the daemon keeps, A11-QUEUED-ENQUEUE-1). `refusals` (a list), when given,
    receives the failure lines ([OPX5-PREFIRE-REFUSALS-1])."""
    failures = check(filepath, enqueue=True) if enqueue else check(filepath)
    if refusals is not None:
        refusals.extend(failures)
    bar = "━" * 60
    if opex_off():
        print("  ⚠⚠ %s=off — OPX-1/-2/-3 (D-S7CORE33-20: Operability & safety, agent policy, George go) "
              "SKIPPED for %s. Unset it to turn the OpEx pre-checks back on." % (OPEX_ENV, filepath.name))
    if dryrun_off():
        print("  ⚠⚠ %s=off — DRY / VERIFY / INPUTS (%s: the pasted dry run, the verifier's runs, the named inputs) "
              "SKIPPED for %s. Unset it to turn them back on." % (DRYRUN_ENV, DRYRUN_RULING, filepath.name))
    if med_off():                                                       # [MED-DOSAGE-TRUTH-1]
        print("  ⚠⚠ %s=off — MED (%s: a prescribing route names its stored-dosage test) SKIPPED for %s. Unset it to "
              "turn it back on." % (MED_ENV, MED_RULE, filepath.name))
    if enqueue and pin_off():                                           # [PREFIRE-PIN-GREP-1]
        print("  ⚠⚠ %s=off — PIN (%s: every test file the patch's changes reach is named under RULE #8) SKIPPED "
              "for %s. Unset it to turn it back on." % (PIN_ENV, PIN_RULE, filepath.name))
    if enqueue and qovl_off():                                         # [QUEUE-OVERLAP-1]
        print("  ⚠⚠ %s=off — QOVL (%s: a queued brief changing a path this patch changes is named) SKIPPED for %s. "
              "Unset it to turn it back on." % (QOVL_ENV, QOVL_RULE, filepath.name))
    if enqueue and stem_class_off():                                    # [QUEUE-STEM-CLASS-1]
        print("  ⚠⚠ %s=off — STEMCLASS (%s: the stem's zeros match its class) SKIPPED for %s. Unset it to turn it "
              "back on." % (STEMCLASS_ENV, STEMCLASS_RULE, filepath.name))
    if isodeps_off():                                                   # [PREFIRE-ISOLATED-DEPS-REQUIRED-1]
        print("  ⚠⚠ %s=off — ISODEPS (%s: a brief changing a package.json or lockfile declares '## Isolated deps: "
              "true') SKIPPED for %s. Unset it to turn it back on." % (ISODEPS_ENV, ISODEPS_RULE, filepath.name))
    if testguard_off():                                                 # [PREFIRE-TEST-GUARD-1] HX-3
        print("  ⚠⚠ %s=off — TESTGUARD (%s: a removed or loosened assertion in an existing test needs a re-pin GRANT) "
              "SKIPPED for %s. Unset it to turn it back on." % (TESTGUARD_ENV, TESTGUARD_RULE, filepath.name))
    if enqueue and os.environ.get(FLOOR_ENV, "").strip().lower() == "off":   # [PREFIRE-SIT-STRING-GREP-1 …]
        print("  ⚠⚠ %s=off — FLOOR (%s: SIT strings, scan literals, mount-read pins) SKIPPED for %s. Unset it to "
              "turn it back on." % (FLOOR_ENV, FLOOR_RULING, filepath.name))
    if enqueue and mpsweep_off():                                       # [PREFIRE-MEMBER-POLICY-SIT-SWEEP-1]
        print("  ⚠⚠ %s=off — MPSWEEP (%s: a member policy source change runs every policy-building test in source "
              "mode) SKIPPED for %s. Unset it to turn it back on." % (MPSWEEP_ENV, MPSWEEP_RULE, filepath.name))
    if enqueue and t1watch_off():                                       # [PREFIRE-UI-FLOW-T1-DRIVER-1]
        print("  ⚠⚠ %s=off — T1WATCH (%s: a change to what the pilot T1 driver clicks names its T1 step) SKIPPED "
              "for %s. Unset it to turn it back on." % (T1WATCH_ENV, T1WATCH_RULE, filepath.name))
    opex = [v.line for v in check_opex(filepath) if v.ok]               # OPX-1/-2/-3: one line each; a ❌ is a failure
    opex += ["DEPCHANGE ✅ %s@%s (%s) — George go: '%s'" % (e["pkg"], e["version"], e["kind"],
                                                         q if len(q) <= 60 else q[:59] + "…")
             for e, q in _dependency_lines(filepath)[0]]                # [ORCH-NPM-FROZEN-1] after the OPX lines
    if not failures:
        _, row = check_kanban(filepath)
        est = parse_declared_estimate(filepath)
        trig = parse_microfire_trigger(filepath)
        regate = parse_regate(filepath)
        if regate is not None:
            detail = ("gates-only re-gate of %s %s: A2 sizing floor waived — no executor runs "
                      "(ORCH-REGATE-GATE-ONLY-1)" % regate)
        elif apply_line(filepath) is not None:
            detail = ("apply-patch %s: A2 sizing floor waived — no executor runs (ORCH-APPLY-PATCH-1)"
                      % parse_apply(filepath)[0].name)
        elif est is not None:
            detail = "declared %dm (floor %dm)" % (est, SIZING_FLOOR_MIN)
        else:
            detail = "micro-fire: %s" % trig
        print("  Assertions: ✅ A1/A2/A8/A9/A10/A11 pass — %s; %s; %s"
              % (row, detail, _timeout_detail(filepath, timeout)))
        print("  %s" % parse_test_scope(filepath)[1].lstrip("# "))     # A9: the scope it passed on
        deps, _ = dependency_status(filepath, QUEUE_DIR, queue_repo)
        if deps:                                                        # A11: what each dependency merged as
            print("  Depends-on: %s" % "; ".join(map(str, deps)))
        if enqueue:                                                     # [A11-QUEUED-ENQUEUE-1]
            for line in a11_queued_note(filepath, [d for d in deps if not d.merged and d.queued]):
                print("  %s" % line)
        for line in opex:
            print("  %s" % line)
        if apply_line(filepath) is not None:                            # [ORCH-APPLY-PATCH-1]
            print("  APPLY ✅ %s" % apply_patch_summary(filepath))
        for note in npm_hook_notes(filepath):                           # [PREFIRE-NPM-HOOK-NOTE-1] a note only
            print("  %s" % note)
        if dryrun_on():                                                 # [ORCH-PREFIRE-DRYRUN-GATE-1]
            print("  DRY ✅ %s" % dry_run_summary(filepath))
            live = live_run_summary(filepath)                           # [SCRIPT-LIVE-PROBE-1]
            if live:
                print("  LIVE ✅ %s" % live)
            claim = claim_summary(filepath)                             # [LANE-CLAIM-VERIFY-1]
            if claim:
                print("  CLAIM ✅ %s" % claim)
            print("  %s" % verify_line(filepath))                    # [LANE-HEAVY-LEG-GUARD-1] L-561
            print("  INPUTS ✅ %s" % named_inputs_summary(filepath))
        med = med_dosage_summary(filepath)                              # [MED-DOSAGE-TRUTH-1]
        if med:
            print("  MED ✅ %s" % med)
        if enqueue:                                                     # [PREFIRE-PIN-GREP-1]
            pin = pin_grep_judge(filepath)[1]
            if pin:
                print("  PIN %s" % pin)
            sel = selection_replay_judge(filepath)[1]                   # [ORCH-SELECTION-REPLAY-LITE-1]
            if sel:
                print("  SELECT %s" % sel)
            for said in dry_floor_judge(filepath)[1]:                   # [PREFIRE-SIT-STRING-GREP-1 …] FLOOR
                print("  %s" % said)
            for said in (member_policy_sweep_judge(filepath)[1], t1_driver_judge(filepath)[1]):   # MPSWEEP, T1WATCH
                if said:
                    print("  %s" % said)
            qovl = queue_overlap_judge(filepath)[1]                     # [QUEUE-OVERLAP-1]
            if qovl:
                print("  QOVL %s" % qovl)
            for line in queue_wait_jump_lines(filepath):                # [QUEUE-WAIT-JUMP-1] a note only
                print("  %s" % line)
            stem = stem_class_judge(filepath)[1]                        # [QUEUE-STEM-CLASS-1] ✅ / ⚠ note
            if stem:
                print("  %s" % (stem if stem.startswith("STEMCLASS") else "STEMCLASS %s" % stem))
        return True

    print("\n%s" % bar)
    print("  ⛔ PRE-FIRE ASSERTIONS FAILED — %s" % filepath.name)
    print("%s" % bar)
    for f in failures:
        print("  • %s" % f)
    for line in opex:
        print("  %s" % line)
    for note in npm_hook_notes(filepath):                               # [PREFIRE-NPM-HOOK-NOTE-1] a note only
        print("  %s" % note)
    print("\n  Fix the brief and re-fire. --force bypasses ALL safety checks.")
    print("%s\n" % bar)
    return False


if __name__ == "__main__":
    import sys
    ok = True
    if sys.argv[1:2] == ["--verify-report"]:                            # [ORCH-PREFIRE-DRYRUN-GATE-1] VERIFY
        for arg in sys.argv[2:]:
            problems = verify_report_problems(Path(arg))
            print("=== %s: %s" % (Path(arg).name, "VERIFY ✅ every claim has a run beside it" if not problems else
                                  "VERIFY ⛔ refused"))
            for line in problems:
                print("  • %s" % line)
            ok = ok and not problems
        raise SystemExit(0 if ok else 1)
    if sys.argv[1:2] == ["--pins"]:                                     # [PIN-LIST-ALL-1] read-only, writes nothing
        _PIN_ALL[0] = True
        for arg in sys.argv[2:]:
            problems, said = _pin_judge(Path(arg))
            floor, floor_said = dry_floor_judge(Path(arg))                # SITSTR / SCANLIT / MOUNT, uncapped too
            print("=== %s: %d PIN problem(s), %d floor problem(s)" % (Path(arg).name, len(problems), len(floor)))
            for line in problems + floor:
                print("  • %s" % line)
            for line in ([said] if said else []) + list(floor_said):
                print("  %s" % line)
            ok = ok and not problems and not floor
        raise SystemExit(0 if ok else 1)
    if sys.argv[1:2] == ["--draft"]:                                    # [DRAFT-CHECK-1] read-only, writes nothing
        for arg in sys.argv[2:]:
            problems, expected = draft_check(Path(arg))
            print("=== %s: %s" % (Path(arg).name, draft_summary(problems, expected)))
            for line in problems:
                print("  • %s" % line)
            for line in expected:
                print("  · expected before mint: %s" % line)
            ok = ok and not problems
        raise SystemExit(0 if ok else 1)
    if sys.argv[1:2] == ["--drywhen-due"]:                              # [FINISH-DRYWHEN-AUTOLEG-1] read-only
        if len(sys.argv) != 3:
            print("usage: prefire.py --drywhen-due <brief>")
            raise SystemExit(2)
        due, problems, errors = dry_required_when_due(Path(sys.argv[2]))
        print(json.dumps({"due": due, "problems": problems, "errors": errors}))
        raise SystemExit(1 if errors else 0)
    if sys.argv[1:2] == ["--stems"]:                                    # [QUEUE-STEM-CLASS-CENSUS-1] read-only
        lines = stem_census([Path(a) for a in sys.argv[2:]] or [QUEUE_DIR, QUEUE_DIR / "done"])
        for line in lines:
            print(line)
        refused = sum(1 for line in lines if line.startswith("refuse"))
        print("STEMCLASS census: %d brief(s), %d refused, %d note(s)" % (
            len(lines), refused, sum(1 for line in lines if line.startswith("note"))))
        raise SystemExit(0)
    if sys.argv[1:2] == ["--queue-overlap"]:                            # [QUEUE-OVERLAP-REPORT-1] read-only
        raise SystemExit(queue_overlap_main(Path(sys.argv[2]) if len(sys.argv) > 2 else None))
    enqueue = "--enqueue" in sys.argv[1:]                               # [A11-QUEUED-ENQUEUE-1]
    for arg in [a for a in sys.argv[1:] if a != "--enqueue"]:
        p = Path(arg)
        print("=== %s" % p.name)
        refused: list = []
        passed = report(p, enqueue=enqueue, refusals=refused)
        if not passed:
            log_refusal(p, refused, enqueue)                            # [OPX5-PREFIRE-REFUSALS-1]
        ok = passed and ok
    raise SystemExit(0 if ok else 1)
