#!/usr/bin/env python3
"""
SPECTRICOM ORCHESTRATOR v3.1
=============================
Automated Toni batch execution pipeline.
v3:   Approval gate (D-184) + rate limit monitoring.
v3.1: Dependency cascade + Slack notifications.

Usage:
  python3 orchestrator.py run <batch-file>              ← interactive approval
  python3 orchestrator.py run <batch-file> --approve     ← pre-approved
  python3 orchestrator.py run <batch-file> --force       ← skip all safety checks
  python3 orchestrator.py run <batch-file> --skip-deps   ← ignore dependency check
  python3 orchestrator.py queue <batch-file> ...         ← requires --approve
  python3 orchestrator.py watch
  python3 orchestrator.py parallel <f1> <f2> ...         ← requires --approve
  python3 orchestrator.py status
  python3 orchestrator.py deps <batch-file>              ← show dependency status
  python3 orchestrator.py verify <brief-stem> [--commit <sha>]   ← one route's evidence (read-only)
  python3 orchestrator.py full-gate --repo <name> [--ref main] [--dry-run]
                                                         ← the FULL SIT + unit suites on <ref>; never merges
  python3 orchestrator.py preflight --repo <name> [--json <path>]
                                                         ← in a route checkout: the gate's related SIT + unit set

Batch-level dependencies:
  Add to batch file header:  # depends_on_batches: [toni-batch-31.md, toni-batch-30.md]

Route timeout and dependency trees (brief header):
  ## Estimated runtime: 60-90 min   ← sizing floor (lower) and route timeout (upper × 1.25, capped at 180);
                                       '<n>-<m> min' or '<n>-<m> h'; prefire refuses a line it cannot read
  ## Isolated deps: true            ← the route and unit-baseline worktrees build their own node_modules
                                       (npm ci) / venv instead of linking the main checkout's (L-92)
"""

import os, sys, re, time, json, shlex, shutil, signal, logging, hashlib, subprocess, argparse, tempfile, posixpath
import threading   # [GATE-PHASE-MACHINE-CLEAR-1] the build gate's 80% budget warning (a Timer)
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field, asdict, replace
from enum import Enum
from typing import Mapping, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

import prefire  # HOOK-1: pre-fire assertions (SESSION-BOOT A1/A2/A8)
import admission  # [ORCH-CAPACITY-1] C1: whether a route may start now — the daemon's fire loop asks it too
import executor_auth  # [ORCH-EXECUTOR-AUTH-PROBE-1] G-C3/G-C4: is the executor logged in (called through the module)
import ts_used_code  # [MEMBER-SWEEP-USED-CODE-1] did a change reach code of a file that another one uses?
import ledger_chain  # [ORCH-LEDGER-CHAIN-1] (623): every gate verdict, hold and merge appends to logs/ledger.jsonl
# ORCH-STALEBASE-1: the branch-side invariant, asserted at the branch cut. One implementation,
# shared with the tests; canon_assert imports nothing from here.
# ORCH-CONFLICT-1: the landed invariant, asserted at the route lane's FINAL STATUS site.
# TONI-BG-CEILING-1: the executor wait-ceiling invariant, asserted at fire_toni's spawn.
# GATE-CLOCK-1: the clock-plausibility predicate, asserted at the end of every gate leg.
# ORCH-FOREGROUND-1: the executor's foreground-only environment, asserted beside the ceiling.
# ORCH-YORSIE-SAFETY-1: a brief's `#!queue repo=…`, read by the one parser the daemon fires with.
from canon_assert import (BG_WAIT_CEILING_VAR, CLOCK_HISTORY_MIN, DEFAULT_EXECUTOR_EFFORT,
                          DEFAULT_EXECUTOR_MODEL, DISABLE_BG_TASKS_VAR,
                          FOREGROUND_BOUND_VARS, ClockViolation, LegClocks, QueueRepo,
                          check_bg_ceiling_invariants, check_branch_freshness_invariants,
                          check_clock_plausibility, check_foreground_invariants,
                          check_handback_invariants, check_route_landed_invariants, clock_slow_note,
                          executor_default, load_outstanding_work_rules, queue_header)
# [ORCH-GATE-COST-1] D1/D2 briefs-only predicate — moved to canon_assert so a Depends-on judges a merge by the same
# rule ([ORCH-RELIABILITY-1] Brief 3, A13); every call site here keeps its name
from canon_assert import under_subdir as _under_subdir

# HOOK-1: set from --force in main(); --force already means 'ALL safety checks bypassed'.
PREFIRE_BYPASS = False

# ═══════════════════════════════════════════════════════
# AUTH GUARD (D-184 / memory #24) — Toni MUST run on Max OAuth, never API.
# ═══════════════════════════════════════════════════════
if os.environ.get("ANTHROPIC_API_KEY"):
    print("=" * 60, file=sys.stderr)
    print("❌ ANTHROPIC_API_KEY is set in the environment.", file=sys.stderr)
    print("   Toni must run on Claude Max OAuth (D-184 / memory #24).", file=sys.stderr)
    print("", file=sys.stderr)
    print("   Fix options:", file=sys.stderr)
    print("     1. Use the 'toni' alias (unsets key automatically):", file=sys.stderr)
    print("        toni <batch-file.md> --approve", file=sys.stderr)
    print("     2. Or unset inline:", file=sys.stderr)
    print("        unset ANTHROPIC_API_KEY && python3 orchestrator.py run ...", file=sys.stderr)
    print("", file=sys.stderr)
    print("   To fire on API explicitly (requires explicit George request),", file=sys.stderr)
    print("   use the 'toni-api' alias.", file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    sys.exit(3)


# Import local modules (same directory)
sys.path.insert(0, str(Path(__file__).parent))
import rate_limiter

try:
    import slack_notify
    HAS_SLACK = True
except ImportError:
    HAS_SLACK = False

# ═══════════════════════════════════════════════════════
# CONFIGURATION (OI-026 v3.4 — multi-repo via config/repos.yaml)
# ═══════════════════════════════════════════════════════
import yaml as _yaml

ORCH_DIR = Path(__file__).parent.resolve()
LOG_DIR = ORCH_DIR / "logs"
STATE_FILE = ORCH_DIR / "state.json"
RUNNING_FILE = ORCH_DIR / "running.json"
REPOS_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "repos.yaml"
# QUEUE-RETIRE-1: the queue the daemon feeds this process from. Retirement happens here, in
# the process that merges — see retire_batch_file.
QUEUE_DIR = ORCH_DIR / "queue"
QUEUE_DONE = QUEUE_DIR / "done"

# Per-repo state — populated by set_active_repo(<name>) once main() has resolved the repo from --repo
# or the brief's own header. [ORCH-YORSIE-SAFETY-1] there is no default repo: until a repo is named
# these stay empty, and a command that acts on a repo refuses rather than pick one.
ACTIVE_REPO_NAME: str = ""
ACTIVE_REPO_CONFIG: dict = {}
PROJECT_ROOT: Path = Path()        # set by set_active_repo(); legacy var name preserved
YORSIE_DIR: Path = Path()           # yorsie-only convenience: project_root / "yorsie" when active=yorsie, else project_root
BRIEFS_DIR: Path = Path()           # project_root / briefs_subdir
WORKTREE_BASE: Path = Path()        # parallel mode: yorsie-toni base; single-stream: project_root (unused)
BRANCH_PREFIX: str = ""
MERGE_TARGET: str = "main"
REMOTE: str = "origin"
LOG_SUBDIR: str = ""
WORKTREE_MODE: str = "single-stream"
TEST_CMD: str = ""
IS_META_FIRE: bool = False


def load_repo_config() -> dict:
    """Load ~/spectricom-orchestrator/config/repos.yaml and return parsed dict.

    Validates: file exists, has `repos:` key with at least one entry, and NO entry carries a
    `default:` key ([ORCH-YORSIE-SAFETY-1] — there is no default repo; one written back would read
    as working while nothing honours it). Raises RuntimeError on any violation.
    """
    if not REPOS_CONFIG_PATH.exists():
        raise RuntimeError(f"Repo config not found: {REPOS_CONFIG_PATH}")
    cfg = _yaml.safe_load(REPOS_CONFIG_PATH.read_text())
    if not isinstance(cfg, dict) or "repos" not in cfg or not cfg["repos"]:
        raise RuntimeError(f"Malformed repo config: {REPOS_CONFIG_PATH} (expected 'repos:' map)")
    declared = [n for n, r in cfg["repos"].items() if isinstance(r, dict) and "default" in r]
    if declared:
        raise RuntimeError(
            f"{REPOS_CONFIG_PATH}: `default:` on {', '.join(declared)} — there is no default repo; every "
            f"brief names its repo (ORCH-YORSIE-SAFETY-1). Remove the key."
        )
    return cfg


def set_active_repo(name: str) -> str:
    """Switch active repo and populate module-level state from repos.yaml.

    Args:
        name: Repo name (e.g. 'yorsie', 'ai-foundation', 'clinical-mp', 'orchestrator').
              Required — [ORCH-YORSIE-SAFETY-1] there is no default repo to fall back to.

    Returns:
        The active repo name.

    Raises:
        RuntimeError if name is empty or not declared in repos.yaml.
    """
    global ACTIVE_REPO_NAME, ACTIVE_REPO_CONFIG
    global PROJECT_ROOT, YORSIE_DIR, BRIEFS_DIR, WORKTREE_BASE
    global BRANCH_PREFIX, MERGE_TARGET, REMOTE, LOG_SUBDIR
    global WORKTREE_MODE, TEST_CMD, IS_META_FIRE

    if not name:
        raise RuntimeError("no repo named — there is no default repo (ORCH-YORSIE-SAFETY-1)")
    cfg = load_repo_config()
    repos = cfg["repos"]

    if name not in repos:
        valid = ", ".join(sorted(repos.keys()))
        raise RuntimeError(f"Unknown repo: {name}. Valid: {valid}")

    r = repos[name]
    ACTIVE_REPO_NAME = name
    ACTIVE_REPO_CONFIG = r
    PROJECT_ROOT = Path(r["project_dir"]).expanduser()
    BRIEFS_DIR = PROJECT_ROOT / r.get("briefs_subdir", "briefs")
    # YORSIE_DIR is preserved as a legacy convenience: when yorsie is active it points at the yorsie subdir
    # of the monorepo (matches v3.3 behavior); for any other repo it equals project_root (used only by
    # yorsie-specific callsites such as the supabase migrations helper).
    YORSIE_DIR = PROJECT_ROOT / "yorsie" if name == "yorsie" else PROJECT_ROOT
    WORKTREE_BASE = (
        Path(r["worktree_base"]).expanduser()
        if r.get("worktree_mode") == "parallel" and r.get("worktree_base")
        else PROJECT_ROOT
    )
    BRANCH_PREFIX = r.get("branch_prefix", "orch")
    MERGE_TARGET = r.get("merge_target", "main")
    REMOTE = r.get("remote", "origin")
    LOG_SUBDIR = r.get("log_subdir", name)
    WORKTREE_MODE = r.get("worktree_mode", "single-stream")
    TEST_CMD = r.get("test_cmd", "")
    IS_META_FIRE = bool(r.get("meta_fire", False))
    return name


# [ORCH-YORSIE-SAFETY-1] nothing is populated at module load: importing this module used to make
# yorsie active (`set_active_repo()` here, the v3.3 backward-compat default), so a brief that named
# no repo landed in Yorsie. main() calls set_active_repo(<name>) once the repo is named.


def parse_repo_from_brief(filepath) -> Optional[str]:
    """The repo a brief names: its `#!queue repo=…` header (what the daemon fires it with, read by
    canon_assert.queue_header), else a `## Repo: <name>` line; None when it names none."""
    named = queue_header(Path(filepath)).get("repo")
    if named:
        return named
    try:
        content = Path(filepath).read_text(encoding="utf-8")
        m = re.search(r'^## Repo:\s*(\S+)', content[:2000], re.MULTILINE)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return None


TIMEOUT_DEFAULT_MIN = 45
TIMEOUT_HARD_CAP_MIN = 180
TONI_TIMEOUT = int(os.environ.get("TONI_TIMEOUT_MIN", str(TIMEOUT_DEFAULT_MIN))) * 60
BG_WAIT_MARGIN_S = 300  # TONI-BG-CEILING-1 §2.2: CLI bg-wait ceiling = route timeout − this (>=25 m wait on a 30 m route)

# Executor model/effort (D-S7CORE3-05, S7-CORE-4 [MODEL-1]).
# Precedence: CLI --model/--effort > env TONI_MODEL/TONI_EFFORT > default.
# [EXECUTOR-DEFAULT-1] the default is canon_assert's DEFAULT_EXECUTOR_MODEL / _EFFORT, the queue
# daemon's too (D-S7CORE15-01) — no other place in the pipeline names one.
TONI_MODEL, TONI_EFFORT = executor_default(os.environ)
TONI_COOLDOWN = 10
MAX_PARALLEL = 3
RUN_PLAYWRIGHT = False
PLAYWRIGHT_CMD = "npx playwright test"
SKIP_SIT = False
# S6S47 P1 hardening (D-S6S46-B): post-merge build gate + blocking SIT.
# Both default ON for clinical-mp; disable via env for emergency bypass.
BUILD_GATE_ENABLED = os.environ.get("DISABLE_BUILD_GATE", "") == ""
SIT_BLOCKING = os.environ.get("DISABLE_SIT_BLOCKING", "") == ""
BUILD_GATE_CMD = "npx tsc --noEmit && npm run build"
BUILD_GATE_TIMEOUT = 600  # 10 min
# [BUILD-GATE-BUDGET-1] (S7-CORE-59): the build leg's budget is per repo too (default BUILD_GATE_TIMEOUT), as 804 made
# the SIT batch's. clinical-mp's build (`tsc --noEmit && npm run build`) took 6.7 min (822) and 7.9 min (823) on
# 2026-11-21 and was killed at 600 s three times the same evening (825: 17:25, 17:52, 18:14) — BLOCKED(environment).
BUILD_GATE_TIMEOUT_KEY = "build_timeout_s"
# [GATE-PHASE-MACHINE-CLEAR-1] L-718: the build leg says so when it passes this fraction of its budget (while running,
# and after). S7-CORE-76: 1271's build timed out three times at 1200 s beside lane legs; a normal build is ~871 s (73%).
BUILD_GATE_WARN_FRACTION = 0.8


def _machine_note() -> str:
    """What the machine looks like now, for a budget warning: the 1-min load average and heavy.lock's waiting lane
    legs (one file per waiting leg in <heavy.lock>.waiters/, as the lane-leg wrapper writes them)."""
    try:
        load = f"load {os.getloadavg()[0]:.1f}"
    except OSError:
        load = "load ?"
    waiters = Path.home() / "_eos" / "s7core59" / "heavy.lock.waiters"
    try:
        n = len([p for p in waiters.iterdir() if p.is_file()])
    except OSError:
        n = 0
    return f"{load}, {n} lane leg(s) waiting on heavy.lock"


SIT_TIMEOUT = 600  # S6S47: 300 was too tight for full smoke suite w/ 4 workers
# S7-CORE-10 SIT-RATE-1: the SIT gate runs in BATCHES of files with a pause between, so one
# batch completes inside the upstream rate-limit window. Measured 2026-09-15 on clinical-mp
# @181a109: 19 files in ONE run = `_consumedPoints 50090` against `limit: 50000` → HTTP 429
# thrown in the harness login (each file's login provisions a Practitioner, so gate cost
# scales with file count: 10 files a week earlier, 19 now). The same commit in two halves
# 90 s apart: 10 files/29 tests green, then 9 files/31 tests green — 19/19, 60/60.
# Batching is ON for a repo iff it declares `sit_list_cmd` in config/repos.yaml — the command
# that ENUMERATES the suite without running it (`file > test` per line). That enumeration is
# also the whole-suite count the batched totals must reconcile against (AC-SR-05): a batching
# scheme that loses a file is worse than the rate limit. Size and pause are per-repo keys
# with these defaults; never inline a number at a call site (CLAUDE.md). SIT_TIMEOUT above
# is the budget of ONE batch (each batch is one gate invocation).
SIT_BATCH_FILES = 10
SIT_BATCH_PAUSE_S = 90
SIT_LIST_CMD_KEY = "sit_list_cmd"
SIT_BATCH_FILES_KEY = "sit_batch_files"
SIT_BATCH_PAUSE_KEY = "sit_batch_pause_s"
# [SIT-BATCH-BUDGET-1] (Kanban 804): the one-batch budget is per repo too (default SIT_TIMEOUT). clinical-mp's batch 1
# (the browser SITs) took 492.5 s on 2026-11-19 and passed 600 s on 11-20 and 11-21 — each time the suite's other 22
# batches never ran (timeout-advisory ends the leg).
SIT_BATCH_TIMEOUT_KEY = "sit_batch_timeout_s"
# [NIGHTLY-SIT-ISOLATE-MEMBER-BFF-1] (S7-CORE-86 E-2; George 2026-12-16 21:41 ET "agree with all recs"): repos.yaml
# `sit_batch_alone` — SIT files that run in a batch of their own, each alone and before the other batches, never beside
# neighbours (member-portal-via-bff failed beside its batch-1 neighbours and passed alone in 5 gate runs 10-20 … 12-16).
# Scheduling only: every file still runs, every assertion and every verdict rule is unchanged; a file the suite does not
# enumerate is ignored; a malformed key is one warning and nothing moves. ORCH_SIT_BATCH_ALONE=off turns it off.
SIT_BATCH_ALONE_KEY = "sit_batch_alone"
SIT_BATCH_ALONE_ENV = "ORCH_SIT_BATCH_ALONE"
SIT_TIMED_OUT_FILES_SHOWN = 3   # [SIT-BATCH-TIMEOUT-CONTINUES-1] files named per timed-out batch in its line
# [ORCH-GATE-COST-1] D3 (D-S7CORE29-02): per merge, a repo with `sit_list_cmd` runs the SIT files RELATED to
# the branch's diff, not the whole suite (~25 min per merge on clinical-mp, L-150). The related set is the
# union of (a) [ORCH-LEAN-GATE-1] the SIT files that directly import a changed server file (one hop, below); (b) the
# SIT files the branch added or changed; (c) `sit_core_files` in repos.yaml (absent ⇒ none). Empty ⇒ the leg is not
# applicable, said so. A diff that cannot be computed ⇒ the FULL suite, with the reason — never none.
SIT_CORE_FILES_KEY = "sit_core_files"
# [ORCH-LEAN-GATE-1] a SIT file runs per route when the branch adds or changes it, or when it directly imports a changed
# file under one of these roots (D-S7CORE54-77 (f)); everything else is the nightly full gate's.
SIT_DIRECT_ROOTS = ("server/",)
# The list command's own error banners: vitest exits 0 after "There were unhandled errors during test
# collection", so the exit code alone cannot say the enumeration failed.
_SIT_LIST_ERROR_RE = re.compile(r"\b(?:Collect|Startup|Unhandled) Error\b|unhandled errors during test collection"
                                r"|Could not find Git root")
SIT_BATCH_LEG = "sit-batch"                  # [GATE-CLOCK-1] a batch of the full suite — the history before D3
SIT_RELATED_BATCH_LEG = "sit-batch-related"  # a related batch: 1-10 files, never judged against full batches
# SitOutcome.error values that are an ENVIRONMENT verdict on the gate's own machinery, never
# a verdict about the product (run_pre_merge_gates maps them to BLOCKED(environment)).
SIT_GATE_ENV_ERRORS = ("zero-collection", "sit-list-failed", "batch-incomplete")
# S7-CORE-7 [ORCH-2] / D-S7CORE6-05: the thin-gate floor is configuration, not a literal.
# Unset ⇒ no floor, no warning; only the collected counts are reported. Zero-collection
# blocking (§4.5) is independent of this floor and always on.
_sit_min_raw = os.environ.get("SIT_MIN_TEST_FILES", "").strip()
SIT_MIN_TEST_FILES: Optional[int] = int(_sit_min_raw) if _sit_min_raw.isdigit() else None
# S6S47: SIT blocks only on NEW failures vs this known-failing baseline.
# These are pre-existing tracked bugs (verified failing on 632b236 pre-PCFG),
# so they must NOT cause every brief's gate to false-FAIL. Remove an ID here
# once its bug is actually fixed.
SIT_KNOWN_FAILING = {
    "home-count-parity",            # BUG-026 (pre-existing, S6S46 baseline)
    "mini-me-bridge-consent-gate",  # BUG-v4r-005 (pre-existing, verified failing on 632b236)
    # encounter-autosave-roundtrip REMOVED S6S72 — spec repaired (re-pointed to the structured
    # Subjective HPI) and underlying BUG-S6S70-COMPOSE-CMP1-PERSIST fixed/verified. It is now a
    # live CRITICAL guard (SIT_CRITICAL_SPECS below).
}
# S6S72: SIT halt rule = MANY-or-SEVERE. Among NEW failures (those NOT in SIT_KNOWN_FAILING):
# a CRITICAL spec failing halts on any 1; non-critical failures halt only once they reach
# SIT_MANY_THRESHOLD. CRITICAL = data-integrity / safety journeys. Substring-matched against
# failing spec basenames (same style as SIT_KNOWN_FAILING). Remove/extend as the suite evolves.
SIT_CRITICAL_SPECS = {
    "encounter-autosave-roundtrip",       # persistence — Subjective survives nav roundtrip (data loss)
    "encounter-autosave-unicode",         # persistence — unicode payload (data loss)
    "encounter-idle-autosave-warning",    # persistence — idle autosave (data loss)
    "encounter-sign-finalization",        # signed-note finalize integrity
    "encounter-finished-readonly",        # signed-note immutability
    "post-sign-route-refresh",            # post-sign route integrity
    "SCA-BUG-S6S36-finalized-edit-leak",  # finalized-note edit leak (compliance)
    "05-audit-emission",                  # audit / provenance emission (compliance)
}
SIT_MANY_THRESHOLD = 3  # >= this many NEW non-critical failures halts a batch (George, S6S72)
SIT_ARCHIVE_DIR = ORCH_DIR / "sit-archive"

# ═══════════════════════════════════════════════════════
# UNIT SUITE BASELINE GATE (S7-CORE-8 [ORCH-3])
# George ruling 2026-09-12 (PCU v1-133 ruling 2): the unit suite gates a merge as a
# BASELINE gate, not a zero gate. Halt only when the branch is WORSE than the commit it
# forked from. A zero gate would block every merge behind pre-existing reds; a baseline
# gate stops the NEXT red entering while known debt is repaired.
# Root cause it addresses: eleven unit tests across six files under clinical-mp
# src/lib/synth/ were RED through at least two merges and nothing noticed, because
# NEITHER existing gate runs the unit suite — sit:gate covers sit/integration/** and the
# build gate runs tsc + build. Those were the seeds T2 synth UAT runs on.
# ═══════════════════════════════════════════════════════
UNIT_GATE_ENABLED = os.environ.get("DISABLE_UNIT_GATE", "") == ""  # emergency bypass, mirrors DISABLE_BUILD_GATE
UNIT_GATE_TIMEOUT = 900  # 15 min. The BRANCH leg's budget. §2.6 runs the gate last.
# S7-CORE-8 [ORCH-5]: the two legs get SEPARATE budgets, because they are not the same cost.
# Measured 2026-09-13 on clinical-mp: `npm test` is the whole repo — 773 files / 7103 tests /
# ~14 min. The branch leg fits in 900s on a warm checkout; the baseline leg runs in a fresh
# detached worktree and blew straight through it, so the very first live route returned
# `baseline-unmeasurable (timeout)` and was blocked with nothing measured. The verdict logic
# was right and the cost model was wrong. A timeout on EITHER leg is BLOCKED(environment) —
# the measurement failed, not the product.
UNIT_BASELINE_TIMEOUT = 1800  # 30 min. Per-repo override: `baseline_timeout_s` in repos.yaml.
UNIT_BASELINE_REF_PREFIX = "merge-base"  # the ref prefix that identifies the baseline leg
# Per-repo override keys read out of config/repos.yaml (ACTIVE_REPO_CONFIG). Absent ⇒ the
# defaults above. Never inline a number at a call site (CLAUDE.md).
UNIT_TIMEOUT_KEY = "test_timeout_s"
UNIT_BASELINE_TIMEOUT_KEY = "baseline_timeout_s"
# S7-CORE-9 [ORCH-6] AC-O6-07: the CONFIRMATION leg (a handful of files, not the whole
# suite) gets its own, smaller budget — generous relative to that, not to the full suite.
UNIT_CONFIRM_TIMEOUT = 300  # 5 min. Per-repo override: `confirm_timeout_s` in repos.yaml.
UNIT_CONFIRM_TIMEOUT_KEY = "confirm_timeout_s"
UNIT_CONFIRM_REF_PREFIX = "confirm"  # the ref prefix that identifies the confirmation leg
# [FULLGATE-UNIT-BUDGET-1] the full gate's / nightly's whole-suite unit leg has its own per-repo budget, sized from its
# measured runs: `full_gate_unit_timeout_s`; absent ⇒ `baseline_timeout_s` ⇒ UNIT_BASELINE_TIMEOUT, exactly as before.
# A budget only — the command, the files and every verdict rule are unchanged; route gates do not read it.
FULL_GATE_UNIT_TIMEOUT_KEY = "full_gate_unit_timeout_s"
# [FULLGATE-UNIT-BUDGET-1] one file's SIT isolation re-run (_sit_isolate): `sit_isolation_timeout_s`; absent ⇒ SIT_TIMEOUT.
SIT_ISOLATION_TIMEOUT_KEY = "sit_isolation_timeout_s"
# [ORCH-5] decision 1: the baseline for a given commit is IMMUTABLE, so measure it once and
# keep it, keyed by that commit's SHA. This is what turns ~28 min per route into ~14 min once
# per merge base. It does NOT weaken §2.2 below: the number is still MEASURED on the merge
# base, by us, from a real suite run — it is simply not re-measured for a commit that has not
# changed. What §2.2 forbids is a baseline that was never measured for the commit in hand:
# main's current tip, or a hand-entered figure. Neither is reachable from here.
# [ORCH-GATE-COST-1] D2 (D-S7CORE29-02): v2 keys an entry by the CONTENT of the commit it measured — its tree
# with briefs_subdir removed — not by the SHA. Every merge commits its brief and handback, so the next route's
# merge base was a new SHA over an identical tree, and the baseline was re-measured (8-9 min) every route
# (L-150). The number is still ours, measured on a commit with that exact tree. v1 entries are migrated on
# first load (_unit_cache_load); one whose commit is unreachable is dropped, and said.
UNIT_BASELINE_CACHE_FILE = "unit-baseline-cache.json"   # in the sit-archive dir, gitignored
# [ORCH-REPEAT-FLAKE-1] Kanban 836 (SESSION-BOOT rule #17 "same flaky test seen twice → bug row + fix row now", in
# code): every file a route's unit gate confirmed FLAKY is noted, by route, in this ledger (sit-archive dir, gitignored,
# beside the baseline cache). The lean gate's known-red baseline never reaches _unit_cache_record_flakes, so no
# cross-route count existed: sign-creates-final.test.ts passed alone in 10 route gates of 11-19…11-21 and nobody was
# told. A file noted by FLAKE_REPEAT_AT different routes within FLAKE_REPEAT_WINDOW_DAYS is a REPEAT FLAKE: the PASS
# line and one warning line name it, with its count and first date. Words only — the verdict is unchanged.
FLAKE_LEDGER_FILE = "flake-ledger.json"
FLAKE_LEDGER_VERSION = 1
FLAKE_REPEAT_AT = 2
FLAKE_REPEAT_WINDOW_DAYS = 14
UNIT_BASELINE_CACHE_VERSION = 2
# §2.2: the baseline is MEASURED on the MERGE BASE — never stored, never read off main's
# current tip. A stored number goes stale and becomes a lie; the `test_cmd` key in
# repos.yaml that sat unconsumed through this whole incident is the cautionary precedent.
# It is measured in a DETACHED worktree so a concurrently-running route in the target repo
# keeps its working tree and its branch untouched (brief §4 STOP trigger 1).
UNIT_BASELINE_WORKTREE_PREFIX = "orch-unit-baseline-"
# A fresh detached worktree has no installed dependencies, so the baseline would fail for
# reasons that have nothing to do with the code. These git-ignored paths are symlinked in
# from the gated checkout so both sides run the same suite. Read-only use — a concurrent
# route sharing them is unaffected. The repo's declared env_file (PRE_MERGE_GATES) is
# linked too; its NAME is used, its values are never read or logged (canon §23.9d).
UNIT_BASELINE_LINK_PATHS = ("node_modules", "venv", ".venv", "yorsie/node_modules")
# [ORCH-PREFIRE-RUNTIME-1] D3 · L-92: a brief's '## Isolated deps: true' — its route worktree and its
# unit-baseline worktree each build their own copy of those trees (_install_unit_deps) instead of the
# links. A dependency-upgrade route installed THROUGH the link into the tree yorsie-dev.service runs
# from, and its baseline leg ran on the route's new packages (route 143). run_batch sets the mode.
ISOLATED_DEPS = False
ISOLATED_DEPS_HEADER = re.compile(r'^##[ \t]*Isolated deps:[ \t]*(.*?)[ \t]*$', re.MULTILINE)
ISOLATED_DEPS_INSTALL_TIMEOUT_S = 900    # one `npm ci` / venv build; the daemon's wall slack is 900 s too
# A fully-green branch cannot be a regression against ANY baseline: 0 > n is false for
# every n >= 0, and an empty failing-file set cannot contain a newly-failing file. So the
# baseline run is skipped in that case and the gate costs one suite run, not two.
# Set False to always measure both sides.
UNIT_GATE_SKIP_BASELINE_WHEN_GREEN = True
# S7-CORE-9 [ORCH-7] AC-O7-04: named once is noise; named this many times is a file to
# quarantine. Never inline a number at a call site (CLAUDE.md).
UNIT_FLAKY_QUARANTINE_THRESHOLD = 2
# S7-CORE-16 [GATE-CLOCK-1]: the PLAUSIBLE wall durations of every gate leg, per (repo, leg kind) —
# the history behind canon_assert.check_clock_plausibility's outlier clause. Kept in the gate-record
# store (the archive dir beside orchestrator-sit-log.json and orchestrator-unit-log.json, gitignored):
# neither of those records a per-leg duration with the clocks that make it trustworthy, and the
# build gate records nothing at all. An implausible leg is never written here.
GATE_DURATIONS_FILE = "gate-durations.json"
GATE_DURATIONS_VERSION = 1
GATE_DURATIONS_KEEP = 20   # newest plausible samples kept per (repo, leg kind, bucket); the median reads them all
# [ORCH-CLOCKGUARD-1] K3: a leg that runs a list of files it was handed (a SIT batch, the isolation re-runs, the unit
# confirmation) is judged against legs of its kind over about as many files — route 282c's 1-file isolation leg must
# not be compared with a batch. (lo, hi, label), hi None = no bound; the label is the sample's "files". A sample
# stored without one (before K3) is its leg kind's, read by every bucket; none is rewritten. A whole-suite leg
# (build, sit-run, unit-branch, unit-baseline) has no file count and reads its whole kind, as before.
GATE_DURATIONS_BUCKETS = ((1, 1, "1"), (2, 10, "2-10"), (11, None, "11+"))
# [ORCH-GATE-COST-1] D1 (D-S7CORE29-02): a merge whose diff touches only briefs_subdir runs no build, SIT or
# unit leg — routes 267 and 268 paid 46 and 45 min of gates for a brief and a handback (L-150). The verdict
# names the files, at most this many, then how many more.
BRIEFS_ONLY_NAMED_FILES = 5
# [ORCH-GATE-COST-1] D4: `full-gate` — the FULL SIT and unit suites on a ref, nightly (the daemon, per
# `full_gate_nightly: "HH:MM"` in repos.yaml) and on demand before a tester session. Its log is
# logs/<log_subdir>/full-gate-<ts>.log, its result state/full-gate-<repo>.json; it never merges or pushes.
FULL_GATE_PREFIX = "full-gate-"
FULL_GATE_WORKTREE_PREFIX = "orch-full-gate-"
FULL_GATE_HISTORY_KEEP = 10   # results kept in the state file; the newest with a SIT measurement is "previous"
# [ORCH-FULLGATE-LOCAL-FILES-1] D1 (S7-CORE-31): `full_gate_link_files: [<repo-relative path>, ...]` in repos.yaml —
# git-ignored files the SIT suite reads that a fresh worktree lacks (clinical-mp: .medplum-admin-credentials.local,
# read by sit/integration/probe-identity.ts when ADMIN_PASSWORD is unset; the first full gate, 2026-10-16, spent
# 12 batches / 1421 s to find 31 files down at setup). Symlinked into the full gate's worktree beside
# _link_unit_deps, by path — never opened. A listed path not linked ⇒ the SIT leg BLOCKED before any batch (D2).
# Absent ⇒ nothing linked, as before.
FULL_GATE_LINK_FILES_KEY = "full_gate_link_files"

# ═══════════════════════════════════════════════════════
# PRE-MERGE GATE POLICY (S7-CORE-4 [ORCH-1] — gate-then-merge)
# Gates run ON THE ROUTE BRANCH, BEFORE the merge to MERGE_TARGET. A red gate leaves
# the branch unmerged and MERGE_TARGET untouched. (2026-09-09 incident: merge-then-gate
# let a red sit:gate land on main.)
# Eligibility is deliberately explicit per repo — there is no implicit
# "declares build_gate_cmd ⇒ gated" rule — so turning a gate on is a visible, ratified
# change. Repos absent from this table are UNGATED and that is a stated decision
# (run_pre_merge_gates returns PASS with reason "ungated by policy").
#   gates    : ordered tuple of "build" (run_build_gate) / "sit" (run_sit_post_merge)
#   env_file : dotenv sourced via GATE_ENV_SOURCE in the BUILD and SIT gate shells (never the
#              unit suite — see _run_unit_suite, [ORCH-9]), cwd = repo root,
#              values never logged (canon §23.9d). Declared-but-missing ⇒ BLOCKED(environment).
#              None ⇒ no sourcing and no requirement.
# The S7-CORE-8 [ORCH-3] unit baseline gate is deliberately NOT listed here: per that
# ruling's §2.3 its eligibility is DERIVED from each repo's `test_cmd` in config/repos.yaml
# (run_pre_merge_gates → run_unit_gate), so it covers repos with no entry in this table too.
PRE_MERGE_GATES = {
    # S6S47 / D-S6S46-B: build (tsc+build) then SIT (npm run sit:gate). Same set as before;
    # only the execution point moved (pre-merge).
    "clinical-mp":  {"gates": ("build", "sit"), "env_file": ".env"},
    # AC-ORCH1-09: meta-fire lane gated by build_gate_cmd (pytest -q). env_file=None on purpose:
    # the orchestrator's own .env.example declares ANTHROPIC_API_KEY, and sourcing that into the
    # gate shell would trip the CODE-GUARD (exit 3) inside every test that imports orchestrator.
    "orchestrator": {"gates": ("build",), "env_file": None},
    # ORCH-YORSIE-SAFETY-1 Y2 (S7-CORE-17, Yorsie PDLC plan Phase 0): Yorsie merges only what builds —
    # build_gate_cmd `cd yorsie && npm run build` (tsc -b && vite build) in repos.yaml, run on the
    # route's checkout. env_file=None on purpose: the build needs no secrets and yorsie/.env is never
    # sourced into a gate. No SIT leg yet (Phase 4); the unit leg is its test_cmd, as before.
    "yorsie":       {"gates": ("build",), "env_file": None},
    # ai-foundation / norra declare build_gate_cmd in repos.yaml but were never wired into the
    # gate lane (a836886 left the clinical-mp-only condition in place). Not widened here —
    # reported as a typed gap for ratification, not changed silently.
}
GATE_ENV_SOURCE = "set -a; . ./{env_file}; set +a"  # canon §23.9d: no set -x, no echo

# ── PDLC F-20 (first instance, defined by [ORCH-1]) ────────────────────────────────
# BLOCKED(environment) vs FAIL(product). A red gate is BLOCKED(environment) iff its combined
# stdout+stderr matches one of these signals, or a declared env_file is missing, or the gate
# names a required env var that IS a key in the repo's env_file (see _classify_gate_failure).
# Anything else red is FAIL(product). Extend F-20 by extending these tables only.
#   (signal id, regex over gate output, human description)
ENV_BLOCK_SIGNALS = (
    ("medplum-unreachable",
     r"ECONNREFUSED\s+(?:127\.0\.0\.1|localhost|\[::1\]):8103"
     r"|localhost:8103[^\n]*(?:ECONNREFUSED|fetch failed)"
     r"|(?:ECONNREFUSED|fetch failed)[^\n]*localhost:8103",
     "Medplum at http://localhost:8103 not answering"),
    ("docker-unavailable",
     r"Cannot connect to the Docker daemon|docker daemon is not running|Is the docker daemon running",
     "Docker not running"),
    ("port-in-use",
     r"\bEADDRINUSE\b",
     "required port already bound"),
    ("network-dns",
     r"\bENOTFOUND\b|\bEAI_AGAIN\b|getaddrinfo E[A-Z_]+",
     "network/DNS failure reaching a dependency"),
    ("toolchain-missing",
     r"\b(?:npx|npm|node|pytest|python3?|tsc|vitest|playwright): (?:command )?not found",
     "missing toolchain binary"),
    ("env-file-unsourceable",
     r"\./\.env: (?:line )?\d+:",
     ".env present but the shell could not source it"),
    # S7-CORE-10 [ORCH-11] AC-SR-02: transport-level refusals. 2026-09-15: Medplum answered
    # the harness login with HTTP 429 (`_consumedPoints 50090 / limit 50000`) and the gate
    # returned FAIL(product) because nothing above knew a 429 — the second false FAIL(product)
    # from this detector that night. A refusal at the transport is never a product verdict.
    # `429` is matched only in its HTTP shapes: a bare 429 is also a line number
    # (`harness.ts:429:5`), a tally (`429 passed (429)`) or an id (`obs-429`), and none of
    # those may turn a product failure into an environment one.
    ("rate-limited",
     r"Too Many Requests|_consumedPoints|\bHTTP[ /]?429\b|\bstatus(?:Code)?\W{0,3}429\b"
     r"|\bcode\W{0,3}429\b|\b429\s+Too Many",
     "upstream rate limit (HTTP 429) — the budget, not the product"),
    ("connection-refused",
     r"\bECONNREFUSED\b|\bECONNRESET\b|\bETIMEDOUT\b",
     "connection refused/reset by a dependency (any host)"),
    # The Medplum client raising for a SERVER-side refusal, before any assertion ran. Scoped
    # to the transport-class statuses on purpose: an OperationOutcomeError carrying a 400 for a
    # resource the PRODUCT built wrong is a product failure and must fall through.
    ("client-operation-outcome",
     r"^\s*OperationOutcomeError\b[^\n]*(?:Too Many Requests|Service Unavailable|Bad Gateway"
     r"|Gateway Timeout|Internal Server Error|Request Timeout|fetch failed|ECONN[A-Z]+)",
     "Medplum client raised OperationOutcomeError for a server/transport refusal, not an assertion"),
)
# A gate throw naming a required env var, e.g. "requires `MEDPLUM_CLIENT_ID`" (2026-09-09).
# Fires as signal "env-var-unsourced" only when the named var IS a key in the repo's env_file —
# the value exists but did not reach the gate shell. Key names are read; values never are.
ENV_VAR_MISSING_PATTERNS = (
    r"requires\s+[`'\"]?([A-Z][A-Z0-9_]{2,})[`'\"]?",
    r"[`'\"]?([A-Z][A-Z0-9_]{2,})[`'\"]?\s+(?:is|was)\s+(?:not set|not defined|missing|required|undefined)",
    r"[Mm]issing\s+(?:required\s+)?(?:env(?:ironment)?\s+var(?:iable)?)?\s*:?\s*[`'\"]?([A-Z][A-Z0-9_]{2,})",
)
# [ORCH-11] MULTILINE so a signal may anchor to the start of a runner error line; the
# classifier strips ANSI colour first, because vitest wraps the error name in it.
_ENV_BLOCK_SIGNALS_RE = [(sid, re.compile(rx, re.IGNORECASE | re.MULTILINE), desc) for sid, rx, desc in ENV_BLOCK_SIGNALS]
_ENV_VAR_MISSING_RE = [re.compile(rx) for rx in ENV_VAR_MISSING_PATTERNS]

# [ORCH-LANE-1] O5 · S7-CORE-19 route 108: ai-foundation's test_cmd `source venv/bin/activate && …` died in
# 0.1s under /bin/sh (`source: not found`, exit 127) and the unit gate said only `runner=unrecognised`. A
# gate command that fails this fast says how in its BLOCKED(environment) message: its exit code and the
# first lines of its stderr. The message only — which verdict a red gate gets is unchanged.
GATE_FAST_DEATH_S = 5
GATE_FAST_DEATH_STDERR_LINES = 5
GATE_STDERR_HEAD_CHARS = 4000     # what a gate leg keeps of its stderr's head, for the lines above
_GATE_STDERR_LINE_CHARS = 200


def _gate_fast_death(exit_code: int, duration_s: float, stderr_head: Optional[str],
                     elide: Optional[str] = None) -> Optional[str]:
    """`failed in 0.1s (exit 127); stderr: /bin/sh: 1: source: not found` for a gate command that exited
    non-zero in under GATE_FAST_DEATH_S; None otherwise. `stderr_head` None ⇒ no exit was observed (a
    timeout, a raise, a cached leg): None. Its first GATE_FAST_DEATH_STDERR_LINES non-blank lines, joined
    by ⏎; a line naming `elide` (the env_file a gate shell sources) is never quoted (canon §23.9d)."""
    if stderr_head is None or exit_code == 0 or duration_s >= GATE_FAST_DEATH_S:
        return None
    lines = [l.strip() for l in stderr_head.splitlines() if l.strip()][:GATE_FAST_DEATH_STDERR_LINES]
    said = " ⏎ ".join(f"<a line naming {elide}, elided — its values are never logged>" if elide and elide in l
                      else l[:_GATE_STDERR_LINE_CHARS] for l in lines)
    return f"failed in {duration_s:.1f}s (exit {exit_code}); " + (f"stderr: {said}" if said else "stderr empty")


class GateOutcome(str, Enum):
    PASS = "PASS"
    BLOCKED_ENV = "BLOCKED(environment)"
    FAIL_PRODUCT = "FAIL(product)"


@dataclass
class GateVerdict:
    outcome: GateOutcome
    gate: Optional[str] = None      # "build" | "sit" | "env" | None (ungated / all green)
    signal: Optional[str] = None    # F-20 signal id, or a short product reason
    detail: Optional[str] = None    # what triggered it — never a secret value
    collection: Optional[str] = None  # [ORCH-2] "7 files/18 tests, 6.6s" when the SIT summary parsed; None otherwise
    unit_collection: Optional[str] = None  # [ORCH-3] both sides of the unit baseline; None when the unit gate did not run
    # [ORCH-BASELINE-REUSE-1] R3: the unit gate's outcome, on a PASS that ran the unit gate — the landing stores its
    # branch run (_unit_cache_store_landed). None on every other verdict.
    unit: Optional["UnitGateOutcome"] = None

    @property
    def label(self) -> str:
        s = self.outcome.value
        if self.signal:
            s += f" — {self.gate or 'gate'}: {self.signal}"
        if self.detail:
            s += f" ({self.detail})"
        return s

PROTECTED_BRANCHES = {"main", "master", "develop", "staging"}

# ═══════════════════════════════════════════════════════
# DATA
# ═══════════════════════════════════════════════════════
class Status(str, Enum):
    PENDING="pending"; RUNNING="running"; PASSED="passed"
    FAILED="failed"; SKIPPED="skipped"; BLOCKED="blocked"
    # [ORCH-10] Neither `passed` nor `failed`: the route's own git state moved under it,
    # so nothing the run observed about the product can be trusted. See TAMPER_VERDICT.
    TAMPERED="tampered"
    # [ORCH-HANDBACK-GUARD-1] Neither `passed` nor `failed`: the executor's own closing words said
    # it had not finished, so no gate was run and nothing merged. See INCOMPLETE_VERDICT.
    INCOMPLETE="incomplete"
    # [ORCH-HANDBACK-STOP-STATUS-1] Ran clean and merged what `passed` would merge, but its own handback's
    # first STATUS line says STOP / PARTIAL. Only ever a demoted PASSED. See handback_status().
    STOPPED="stopped"
    # [ORCH-MERGE-HOLD-1] (route 757, 621 slice 2) Neither `passed` nor `failed`: the gates were green, but the route's
    # diff touches a path config/merge-hold.json lists, so it is held for a human merge — nothing merged, branch kept.
    HELD="held"

# [ORCH-HANDBACK-STOP-STATUS-1] G-5: the `run` / `queue` exit code of a STOPPED route (0-4 are taken).
# queue_daemon.py mirrors it (pinned equal by tests/test_handback_stop_status.py).
EXIT_STOPPED = 5
# [ORCH-MERGE-HOLD-1] the exit code of a HELD route (0-5 are taken); queue_daemon.py mirrors it (tests/test_merge_hold.py).
EXIT_HELD = 6

@dataclass
class Brief:
    id: str; title: str; status: str="pending"; depends_on: list=field(default_factory=list)

@dataclass
class Result:
    batch_file: str; status: Status; started: str; finished: str
    duration_s: float; exit_code: int; briefs: int
    playwright_ok: Optional[bool]=None; pw_tests: int=0
    new_migrations: list=field(default_factory=list)
    error: Optional[str]=None; log_file: Optional[str]=None
    worktree: Optional[str]=None; no_changes: bool=False
    gate_outcome: Optional[str]=None  # [ORCH-1] PASS | BLOCKED(environment) | FAIL(product) | None (gate not run)
    gate_collection: Optional[str]=None  # [ORCH-2] "7 files/18 tests, 6.6s" when the SIT summary parsed; None otherwise
    unit_collection: Optional[str]=None  # [ORCH-3] "baseline merge-base abc1234: ... → branch ...", None when the unit gate did not run
    tampered: Optional[str]=None  # [ORCH-10] one-line tamper label when the route's ref moved; None on every honest run

# ═══════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════
def ensure_log_subdir(subdir: str) -> Path:
    """Create and return the log subdirectory for a repo."""
    d = LOG_DIR / subdir
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_log_migration():
    """One-time migration: move top-level toni-*.log files into logs/yorsie/."""
    marker = LOG_DIR / ".migrated-v3.4"
    if marker.exists():
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    yorsie_dir = LOG_DIR / "yorsie"
    yorsie_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    moved = 0
    for f in LOG_DIR.glob("toni-*.log"):
        dest = yorsie_dir / f.name
        if not dest.exists():
            shutil.move(str(f), str(dest))
            moved += 1
    marker.write_text(f"Migrated {moved} files at {datetime.now().isoformat()}\n")


def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    lf = LOG_DIR / f"orch-{ts}.log"
    fmt = logging.Formatter("%(asctime)s [%(levelname)-7s] %(message)s", datefmt="%H:%M:%S")
    fh = logging.FileHandler(lf); fh.setFormatter(fmt)
    ch = logging.StreamHandler(); ch.setFormatter(fmt)
    logger = logging.getLogger("orch"); logger.setLevel(logging.INFO)
    logger.addHandler(fh); logger.addHandler(ch)
    return logger, lf

log, log_file = setup_logging()
run_log_migration()

# ═══════════════════════════════════════════════════════
# BRIEF PARSER
# ═══════════════════════════════════════════════════════
def parse_batch(filepath: Path) -> list[Brief]:
    content = filepath.read_text(encoding="utf-8")
    briefs = []
    id_pat = re.compile(r'^\s*-?\s*id:\s*(.+)', re.MULTILINE)
    title_pat = re.compile(r'^\s*title:\s*"?(.+?)"?\s*$', re.MULTILINE)
    deps_pat = re.compile(r'^\s*depends_on:\s*\[([^\]]*)\]', re.MULTILINE)
    ids_raw = id_pat.findall(content)
    ids = [i for i in ids_raw if not i.strip().strip('"').strip("'").lower() in ('string','number','boolean','integer','pending','true','false')]
    titles = title_pat.findall(content)
    for i, bid in enumerate(ids):
        bid = bid.strip().strip('"').strip("'")
        title = titles[i].strip() if i < len(titles) else bid
        start = content.find(f"id: {bid}")
        if start == -1: start = content.find(bid)
        nxt = len(content)
        for j, oid in enumerate(ids):
            if j > i:
                pos = content.find(f"id: {oid.strip()}", start+1)
                if pos != -1: nxt = pos; break
        section = content[start:nxt]
        dm = deps_pat.search(section)
        deps = [d.strip().strip('"').strip("'") for d in dm.group(1).split(",") if d.strip()] if dm else []
        briefs.append(Brief(id=bid, title=title, depends_on=deps))
    # If no YAML-style briefs found, try markdown ## Brief N: pattern
    if not briefs:
        brief_pat = re.compile(r'^## Brief (\d+)[:\s—–\-]+\s*(.+)', re.MULTILINE)
        matches = brief_pat.findall(content)
        for num, title in matches:
            briefs.append(Brief(id=f"brief-{num}", title=title.strip()[:80]))

    # Final fallback: count as single batch
    if not briefs:
        briefs.append(Brief(id=filepath.stem, title=f"Batch: {filepath.name}"))
    log.info(f"Parsed {filepath.name}: {len(briefs)} briefs")
    for b in briefs:
        dep = f" (deps: {b.depends_on})" if b.depends_on else ""
        log.info(f"  -> {b.id}: {b.title}{dep}")
    return briefs

# ═══════════════════════════════════════════════════════
# BRIEF TIMEOUT PARSING (A62)
# ═══════════════════════════════════════════════════════
def parse_brief_timeout(filepath: Path) -> Optional[int]:
    """Parse TONI_TIMEOUT_MIN advisory from brief file header.
    Returns timeout in minutes, or None if not declared.

    [ORCH-PREFIRE-RUNTIME-1] D1 · L-102: the '## Estimated runtime:' line is read by prefire's parse, the
    one the sizing floor reads (prefire.runtime_timeout: upper bound × 1.25). This function's own grammar
    read only '<n>-<m> m' / '<n> m', so route 225's '2-3 h' passed prefire at 120 min and ran under the
    45-min default.

    [ORCH-ADMISSION-PARSER-1] D1: the reading is admission.parse_brief_timeout, so the queue daemon's route
    wall (admission.route_wall) reads the brief the same way.
    """
    return admission.parse_brief_timeout(filepath)


def _requested_timeout(brief_path: Optional[Path] = None) -> tuple[int, str]:
    """(minutes, source) by precedence env-var > brief-declared > default, before the hard cap.
    [ORCH-ADMISSION-PARSER-1] D1: admission.requested_timeout, the precedence the daemon's wall applies."""
    return admission.requested_timeout(brief_path, os.environ)


def resolve_timeout(brief_path: Optional[Path] = None) -> tuple[int, str]:
    """Resolve timeout with precedence: env-var > brief-declared > default.
    Returns (timeout_minutes, source_label). Hard cap at 180m.
    """
    timeout, source = _requested_timeout(brief_path)

    if timeout > TIMEOUT_HARD_CAP_MIN:
        log.warning(
            f"Timeout {timeout}min ({source}) exceeds hard cap {TIMEOUT_HARD_CAP_MIN}min; clamping"
        )
        timeout = TIMEOUT_HARD_CAP_MIN

    return timeout, source


def prefire_timeout(brief_path: Path) -> Optional[tuple[int, str, int]]:
    """[ORCH-PREFIRE-RUNTIME-1] D2: what prefire's pass line names — (the minutes resolve_timeout gives this
    brief, their source, the minutes asked before the hard cap). None when TONI_TIMEOUT_MIN is not a number:
    the route then fails at its own resolve_timeout, as it always has."""
    try:
        asked, source = _requested_timeout(brief_path)
    except ValueError:
        return None
    return min(asked, TIMEOUT_HARD_CAP_MIN), source, asked


# ═══════════════════════════════════════════════════════
# DEPENDENCY CASCADE
# ═══════════════════════════════════════════════════════
def parse_batch_deps(filepath: Path) -> list[str]:
    """
    Parse batch-level dependencies from file header.
    Format: # depends_on_batches: [batch-a.md, batch-b.md]
    """
    try:
        content = filepath.read_text(encoding="utf-8")
        # Match comment-style or yaml-style
        pat = re.compile(r'#?\s*depends_on_batches:\s*\[([^\]]*)\]', re.IGNORECASE)
        m = pat.search(content[:2000])  # only scan first 2000 chars (header area)
        if m:
            deps = [d.strip().strip('"').strip("'") for d in m.group(1).split(",") if d.strip()]
            return deps
    except Exception:
        pass
    return []

def check_batch_deps(filepath: Path, state: dict = None) -> tuple[bool, list[str], list[str]]:
    """
    Check if all batch-level dependencies are satisfied.
    Returns (all_met, met_deps, unmet_deps).
    """
    deps = parse_batch_deps(filepath)
    if not deps:
        return True, [], []

    if state is None:
        state = load_state()

    completed_names = {b.get("batch_file", "") for b in state.get("completed", [])}

    met = [d for d in deps if d in completed_names]
    unmet = [d for d in deps if d not in completed_names]

    return len(unmet) == 0, met, unmet

def find_unblocked(state: dict = None) -> list[Path]:
    """
    Scan pending briefs and return those whose dependencies are now met.
    """
    if state is None:
        state = load_state()

    completed_names = {b.get("batch_file", "") for b in state.get("completed", [])}
    failed_names = {b.get("batch_file", "") for b in state.get("failed", [])}
    done_names = completed_names | failed_names

    unblocked = []
    if BRIEFS_DIR.exists():
        for f in sorted(BRIEFS_DIR.glob("*.md")):
            if f.name in done_names:
                continue
            deps = parse_batch_deps(f)
            if not deps:
                continue  # no deps = always eligible, not "unblocked"
            if all(d in completed_names for d in deps):
                unblocked.append(f)
                log.info(f"🔓 Unblocked: {f.name} (deps met: {deps})")
                if HAS_SLACK:
                    for d in deps:
                        slack_notify.notify_cascade(f.name, d)

    return unblocked

# ═══════════════════════════════════════════════════════
# APPROVAL GATE (D-184)
# ═══════════════════════════════════════════════════════
def approval_gate(batch_file: Path, briefs: list[Brief], approve: bool = False,
                  force: bool = False, skip_deps: bool = False) -> bool:
    if force:
        log.warning("⚠️  --force: ALL safety checks bypassed")
        return True

    if approve:
        # Show summary even when pre-approved
        print(f"\n{'━'*60}")
        print(f"  ✅ PRE-APPROVED (--approve)")
        print(f"{'━'*60}")
        print(f"  Batch:      {batch_file.name}")
        print(f"  Briefs:     {len(briefs)}")
        for b in briefs:
            dep = f"  ← deps: {b.depends_on}" if b.depends_on else ""
            print(f"    • {b.id}: {b.title}{dep}")

        # Dependency check
        if not skip_deps:
            all_met, met, unmet = check_batch_deps(batch_file)
            if not all_met:
                print(f"  Deps:       ❌ UNMET — {unmet}")
                print(f"\n  ⛔ BLOCKED by unmet dependencies. Use --skip-deps to override.")
                print(f"{'━'*60}\n")
                return False
            elif met:
                print(f"  Deps:       ✅ All met — {met}")

        # Rate check display
        ok, msg = rate_limiter.pre_flight(len(briefs))
        print(f"  Rate:       {msg}")
        print(f"  Timeout:    {TONI_TIMEOUT // 60}m")
        print(f"{'━'*60}")
        log.info("✅ Pre-approved via --approve flag")
        return True

    # Interactive approval
    print(f"\n{'━'*60}")
    print(f"  🔒 APPROVAL REQUIRED (D-184)")
    print(f"{'━'*60}")
    print(f"  Batch:      {batch_file.name}")
    print(f"  Briefs:     {len(briefs)}")
    for b in briefs:
        dep = f"  ← deps: {b.depends_on}" if b.depends_on else ""
        print(f"    • {b.id}: {b.title}{dep}")
    print(f"  Project:    {PROJECT_ROOT}")
    print(f"  Playwright: {'ON' if RUN_PLAYWRIGHT else 'OFF'}")
    print(f"  Timeout:    {TONI_TIMEOUT // 60}m")

    # Dependency check
    all_met, met, unmet = check_batch_deps(batch_file)
    if unmet:
        print(f"  Deps:       ❌ UNMET — {unmet}")
        if not skip_deps:
            print(f"\n  ⛔ BLOCKED by unmet dependencies. Use --skip-deps to override.")
            print(f"{'━'*60}\n")
            return False
        else:
            print(f"              (--skip-deps: proceeding anyway)")
    elif met:
        print(f"  Deps:       ✅ All met — {met}")
    else:
        print(f"  Deps:       — (none declared)")

    # Rate check
    ok, msg = rate_limiter.pre_flight(len(briefs))
    print(f"  Rate limit: {msg}")
    if not ok:
        print(f"\n  ⛔ BLOCKED by rate limiter.")
        print(f"{'━'*60}\n")
        return False

    print(f"{'━'*60}")
    try:
        answer = input("  Fire Toni? [y/N] ").strip().lower()
        approved = answer in ('y', 'yes')
        if approved:
            log.info("✅ Approved interactively")
        else:
            log.info("❌ Rejected by user")
        return approved
    except (EOFError, KeyboardInterrupt):
        print("\n  ❌ Cancelled")
        return False

# ═══════════════════════════════════════════════════════
# RATE LIMIT PRE-FLIGHT (non-interactive)
# ═══════════════════════════════════════════════════════
def rate_check(brief_count: int, force: bool = False) -> bool:
    if force:
        return True
    ok, msg = rate_limiter.pre_flight(brief_count)
    log.info(f"Rate check: {msg}")
    if not ok:
        log.error("⛔ Execution blocked by rate limiter")
        return False
    return True

# ═══════════════════════════════════════════════════════
# MIGRATION CHECK
# ═══════════════════════════════════════════════════════
def get_migrations() -> set:
    d = PROJECT_ROOT / "supabase" / "migrations"
    if not d.exists(): d = YORSIE_DIR / "supabase" / "migrations"
    if not d.exists(): return set()
    return {f.name for f in d.glob("*.sql")}

# ═══════════════════════════════════════════════════════
# TONI EXECUTOR
# ═══════════════════════════════════════════════════════
def bg_wait_ceiling_ms(route_timeout_s: int) -> int:
    """[TONI-BG-CEILING-1] The CLI's background-wait ceiling for a route of `route_timeout_s`:
    BG_WAIT_MARGIN_S below the route, or half of it for tiny (<= 600 s) env-override routes."""
    if route_timeout_s > 2 * BG_WAIT_MARGIN_S:
        return (route_timeout_s - BG_WAIT_MARGIN_S) * 1000
    return route_timeout_s * 1000 // 2


def toni_child_env(route_timeout_s: int, base: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """[TONI-BG-CEILING-1] The executor's explicit environment: a copy of `base` (os.environ, read
    now, when None) with BG_WAIT_CEILING_VAR OVERRIDDEN — an inherited value, 0 included, never
    survives. Mutates neither `base` nor os.environ.
    [ORCH-FOREGROUND-1] Likewise overridden: DISABLE_BG_TASKS_VAR = "1" (no background to lose),
    and the Bash tool's default and maximum timeouts — ONE bound for all of FOREGROUND_BOUND_VARS,
    bg_wait_ceiling_ms(T): a foreground command may run long, never past the route."""
    env = dict(os.environ if base is None else base)
    bound = str(bg_wait_ceiling_ms(route_timeout_s))
    for var in FOREGROUND_BOUND_VARS:
        env[var] = bound
    env[DISABLE_BG_TASKS_VAR] = "1"
    return env


# [ORCH-TONI-GUARDS-1] (S7-CORE-33) What ships without a Bash sandbox (330b STOP (b), its R3). Every fire gets
# `--settings <ORCH_DIR>/executor/settings/<repo>.json`. That file holds deny rules on credential and agent-control
# files, which the CLI honours under --dangerously-skip-permissions, and the PreToolUse kill hook. The fire's env
# loses the names below. A repo with no usable settings file is refused, never fired unguarded.
# TONI_GUARDS=off (any case) gives the fire as it was before this route, byte-for-byte, and says so on every fire.
# Bash commands are still unsandboxed: see README "Executor guards".
TONI_GUARDS_VAR = "TONI_GUARDS"
TONI_SETTINGS_DIR = ORCH_DIR / "executor" / "settings"
TONI_KILL_HOOK = "executor/hooks/kill_switch.sh"   # every settings file's PreToolUse command runs it
# Dropped from the fire's env: names logged, values never. TONI_GUARDS_HOME moves the kill hook's state dir. It is
# for the tests and the canary only, so a real fire's hook always reads the dir `queue_daemon.py kill` writes to.
TONI_ENV_DROP = frozenset({"SSH_AUTH_SOCK", "GH_TOKEN", "GITHUB_TOKEN", "GROQ_API_KEY",
                           "GOOGLE_APPLICATION_CREDENTIALS", "TONI_GUARDS_HOME"})
TONI_ENV_DROP_PREFIXES = ("AWS_",)
TONI_ENV_SET = {"npm_config_ignore_scripts": "true"}   # no install-time package scripts (the s1ngularity vector)


@dataclass(frozen=True)
class ToniGuards:
    """[ORCH-TONI-GUARDS-1] One fire's guards: the settings file, its sha256 (first 12 hex digits), its deny-rule
    count, and `refusal` (why the fire must not happen) when the file is missing or unusable."""
    repo: str
    settings: Path
    sha: str = ""
    deny: int = 0
    refusal: str = ""


def toni_guards_off(env: Optional[Mapping[str, str]] = None) -> bool:
    """TONI_GUARDS=off (any case, surrounding spaces ignored). Anything else, or unset, is on."""
    return (os.environ if env is None else env).get(TONI_GUARDS_VAR, "").strip().lower() == "off"


def toni_guards(repo: str) -> Optional[ToniGuards]:
    """[ORCH-TONI-GUARDS-1] None when TONI_GUARDS=off. Otherwise <TONI_SETTINGS_DIR>/<repo>.json, read now.
    It must be a JSON object with a non-empty permissions.deny list and an all-tools PreToolUse command that runs
    TONI_KILL_HOOK; otherwise `refusal` says which part is missing. Reason: in non-interactive mode the CLI ignores
    an invalid settings file without any error (its --help, under -p), and that would be an unguarded fire."""
    if toni_guards_off():
        return None
    path = TONI_SETTINGS_DIR / f"{repo}.json"
    if not repo:
        return ToniGuards(repo, path, refusal="no repo named, so there is no settings file to fire with")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return ToniGuards(repo, path, refusal=f"no settings file for repo {repo} ({path})")
    except OSError as e:
        return ToniGuards(repo, path, refusal=f"settings file {path} unreadable ({e.strerror or e})")
    sha = hashlib.sha256(raw).hexdigest()[:12]
    try:
        cfg = json.loads(raw)
    except ValueError as e:
        return ToniGuards(repo, path, sha, refusal=f"settings file {path} is not JSON ({e})")
    if not isinstance(cfg, dict):
        return ToniGuards(repo, path, sha, refusal=f"settings file {path} is not a JSON object")
    perms, hooks = cfg.get("permissions"), cfg.get("hooks")
    deny = perms.get("deny") if isinstance(perms, dict) else None
    if not isinstance(deny, list) or not deny:
        return ToniGuards(repo, path, sha, refusal=f"settings file {path} has no permissions.deny rules")
    pre = hooks.get("PreToolUse") if isinstance(hooks, dict) else None
    if not (isinstance(pre, list) and any(
            isinstance(m, dict) and m.get("matcher", "") in ("*", "") and isinstance(m.get("hooks"), list)
            and any(isinstance(h, dict) and TONI_KILL_HOOK in str(h.get("command", "")) for h in m["hooks"])
            for m in pre)):
        return ToniGuards(repo, path, sha, len(deny),
                          refusal=f"settings file {path} has no PreToolUse kill hook ({TONI_KILL_HOOK}, matcher \"*\")")
    return ToniGuards(repo, path, sha, len(deny))


def toni_guarded_env(env: Mapping[str, str]) -> tuple[dict[str, str], list[str]]:
    """[ORCH-TONI-GUARDS-1] A copy of `env` without the TONI_ENV_DROP names and TONI_ENV_DROP_PREFIXES names, with
    TONI_ENV_SET overriding; plus the sorted list of names it dropped (names only, never a value). Mutates nothing."""
    dropped = sorted(k for k in env if k in TONI_ENV_DROP or k.startswith(TONI_ENV_DROP_PREFIXES))
    gone = set(dropped)
    out = {k: v for k, v in env.items() if k not in gone}
    out.update(TONI_ENV_SET)
    return out, dropped


def _toni_guards_apply(guards: Optional[ToniGuards], env: dict[str, str]) -> Optional[dict[str, str]]:
    """[ORCH-TONI-GUARDS-1] The env the fire spawns with, after the fire's one `🛡 guards:` line: ON (scrubbed),
    OFF (TONI_GUARDS=off: `env` as given), or BLOCKED (None: the fire is refused)."""
    if guards is None:
        log.warning(f"🛡 guards: OFF ({TONI_GUARDS_VAR}=off) — no --settings, no kill hook, env not scrubbed: "
                    f"the unguarded fire")
        return env
    if guards.refusal:
        log.error(f"⛔ Toni NOT fired — guards: {guards.refusal}")
        log.error(f"🛡 guards: BLOCKED — {guards.refusal}; not fired ({TONI_GUARDS_VAR}=off fires without guards)")
        return None
    env, dropped = toni_guarded_env(env)
    log.info(f"🛡 guards: ON (settings {guards.repo} sha {guards.sha}, deny {guards.deny}, env dropped "
             f"[{', '.join(dropped)}], " + ", ".join(f"{k}={v}" for k, v in TONI_ENV_SET.items()) + ")")
    return env


def _toni_trailer(out_log: Path, exit_note: str):
    """[ORCH-TIMEOUT-HOLD-1] the trailer fire_toni's normal path writes, for the paths that never reach
    it: `Finished:` and `Exit: <code> (<why>)`, appended — so handback-scan, the guard's
    _executor_output and a human all see where the executor stopped and why."""
    try:
        with open(out_log, "a") as lf:
            lf.write(f"\n{'='*60}\nFinished: {datetime.now().isoformat()}\nExit: {exit_note}\n")
    except OSError as e:
        log.error(f"Toni log trailer not written ({out_log}): {e}")


# [TONI-STOP-GATE-1] (Kanban 2244; Anthropic guides review U-2; George 2026-12-22 08:53 ET "agree with all 8",
# D-S7CORE92-13): what executor/hooks/stop_gate.py asks before the executor's turn may end — the handback written in this
# fire, a type check after the last TypeScript change, and the preflight only while the prompt asks for one
# (ORCH-LEAN-GATE-1: by default it does not). The hook reads it from the fire's env; TONI_STOP_HOOK=off sets none, and
# the hook then lets every turn end, as before.
STOP_GATE_VAR = "TONI_STOP_GATE"                     # == executor/hooks/stop_gate.VAR (test-asserted)
STOP_HOOK_VAR = "TONI_STOP_HOOK"


def stop_gate_env(batch_file: Path, project: Path, preflight_asked: bool) -> Optional[str]:
    """The TONI_STOP_GATE value for this fire, or None (said): off, a brief that names no handback, or not readable."""
    if os.environ.get(STOP_HOOK_VAR, "").strip().lower() == "off":
        log.info(f"🛡 stop gate: OFF ({STOP_HOOK_VAR}=off) — the executor's turn may end at any time")
        return None
    try:
        if ".handback.md" not in batch_file.read_text(encoding="utf-8"):
            log.info("🛡 stop gate: not set — the brief names no handback")
            return None
        project = Path(project)
        d, stem = project / ACTIVE_REPO_CONFIG.get("briefs_subdir", "briefs"), batch_file.stem
        paths = [d / f"{stem}.handback.md"]
        if re.match(r"0+\d", stem):                       # the zero-less name route_handback_path accepts too
            paths.append(d / f"{re.sub(r'^0+(?=\d)', '', stem)}.handback.md")
        base = _git_read("git rev-parse HEAD", project)
        if not base:
            raise ValueError("the project's HEAD cannot be read")
        gate = {"handback": [str(p) for p in paths], "since": time.time() - 1, "project": str(project), "base": base,
                "typecheck": (project / "tsconfig.json").is_file(), "preflight": None}
        if preflight_asked:
            branch = _git_read("git rev-parse --abbrev-ref HEAD", project)
            gate["preflight"] = str(_running_marker_dir() / PREFLIGHT_DIR / f"{_marker_repo_slug(branch)}.json")
        log.info(f"🛡 stop gate: ON (handback{', type check' if gate['typecheck'] else ''}"
                 f"{', preflight' if gate['preflight'] else ''} before the turn may end; {STOP_HOOK_VAR}=off stops it)")
        return json.dumps(gate)
    except Exception as e:
        log.warning(f"🛡 stop gate: not set ({type(e).__name__}: {e}) — the turn may end at any time")
        return None


# [ORCH-TIMEOUT-PARKS] (S7-CORE-96 Lane TP; D-S7CORE96-05) The queue goes on after an executor's timeout, so nothing the executor
# started may live on beside the next build. The CLI starts each Bash command in a session of its own: a signal to the
# executor's group alone leaves a running command behind. Its processes are known by descent from the pid fire_toni started,
# each with its start time (a pid used again is not taken for it), read before the first signal, because the children of an
# ended parent lose their link to it. Every group they are in gets SIGTERM, then SIGKILL after 3 s as before; never by a
# name, never this process's own group. What had left the tree before the timeout is not seen here: the daemon looks for it
# (queue_daemon.route_leftovers) and stops the queue. TIMEOUT_PARKS=off leaves the signals to the executor's group alone.
TONI_TREE_GONE_S = 10


class _ExecutorTree:
    def __init__(self, leader: int):
        self.known: dict[int, str] = {}            # {pid: start time}
        self.leader = leader
        self.groups()

    def groups(self) -> set[int]:
        """The process groups of what lives of the tree now; children started since the last look are added."""
        stats, children = {}, {}
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    f = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
                    stats[int(d)] = (int(f[2]), f[19], f[0])              # group, start time, state
                    children.setdefault(int(f[1]), []).append(int(d))
                except (OSError, IndexError, ValueError):
                    continue
        if not self.known and self.leader in stats:
            self.known[self.leader] = stats[self.leader][1]
        todo = [p for p, start in self.known.items() if p in stats and stats[p][1] == start]
        out = set()
        while todo:
            p = todo.pop()
            if stats[p][2] != "Z":
                out.add(stats[p][0])
            for c in children.get(p, []):
                if self.known.get(c) != stats[c][1]:
                    self.known[c] = stats[c][1]
                    todo.append(c)
        return out - {os.getpgrp()}

    def signal(self, sig: int) -> int:
        groups = self.groups()
        for g in groups:
            try:
                os.killpg(g, sig)
            except (ProcessLookupError, PermissionError):
                pass
        return len(groups)

    def end(self, sig: int) -> None:
        """`sig` to every group; after SIGKILL wait and say what is left. Never raises: the timeout's own path goes on."""
        try:
            n = self.signal(sig)
            if sig == signal.SIGKILL:
                left = self.wait_gone(TONI_TREE_GONE_S)
                log.info(f"🧹 executor tree: {len(self.known)} process(es) signalled, {n} group(s) needed SIGKILL, "
                         + (f"STILL ALIVE: group(s) {', '.join(map(str, sorted(left)))}" if left else "none left"))
        except Exception as e:
            log.warning(f"executor tree not ended ({type(e).__name__}: {e})")

    def wait_gone(self, seconds: float) -> set[int]:
        """The groups still alive after at most `seconds`."""
        end = time.monotonic() + seconds
        while (left := self.groups()) and time.monotonic() < end:
            time.sleep(0.2)
        return left


def fire_toni(batch_file: Path, project: Path=PROJECT_ROOT) -> tuple[int, str]:
    route_timeout_s = TONI_TIMEOUT  # TONI-BG-CEILING-1: read once — the wait bound and the ceiling cannot diverge
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_subdir = ensure_log_subdir(LOG_SUBDIR)
    out_log = log_subdir / f"toni-{batch_file.stem}-{ts}.log"
    try:
        brief_rel = batch_file.relative_to(project)
    except ValueError:
        brief_rel = batch_file.name
    guards = toni_guards(ACTIVE_REPO_NAME)   # [ORCH-TONI-GUARDS-1] None when TONI_GUARDS=off
    settings_flag = f"--settings {shlex.quote(str(guards.settings))} " if guards and not guards.refusal else ""
    # [ORCH-RELIABILITY-1] F1.2: the executor runs the gate's related set before its handback. Backticks are escaped:
    # the prompt is a double-quoted bash word, and an unescaped one would run the preflight at fire time.
    pf_repo = parse_repo_from_brief(batch_file) or ACTIVE_REPO_NAME
    preflight_ask = ("" if os.environ.get(PREFLIGHT_VAR, "").strip().lower() != "on" or not pf_repo
                     else " " + PREFLIGHT_SENTENCE.format(repo=pf_repo).replace("`", "\\`"))
    preflight_ask = " " + TYPECHECK_SENTENCE + preflight_ask   # [ORCH-ROUTE-TIME-1] T-4: always, before the preflight
    cmd = (
        f"cd {project} && "
        f"stdbuf -oL "
        f"claude --dangerously-skip-permissions "
        f"{settings_flag}"
        f"--model {TONI_MODEL} --effort {TONI_EFFORT} "
        f'"Read {brief_rel} and execute all briefs in order. Run every command in the foreground and '
        f'wait for it to finish; never use run_in_background — background tasks are killed when your '
        f'turn ends and no follow-up turn will come.{preflight_ask}"'
    )
    # Update running.json with log file path
    try:
        if RUNNING_FILE.exists():
            rd = json.loads(RUNNING_FILE.read_text())
            rd["log_file"] = str(out_log)
            RUNNING_FILE.write_text(json.dumps(rd, indent=2))
    except Exception:
        pass
    log.info(f"Firing Toni: {batch_file.name}")
    log.info(f"  Project: {project}")
    log.info(f"  Timeout: {route_timeout_s // 60}m")
    env = _toni_guards_apply(guards, toni_child_env(route_timeout_s))
    if env is None:
        return -2, str(out_log)
    if guards is not None:
        # [ORCH-NPM-FROZEN-1] G-N4: the brief's George-approved dependency change, for executor/hooks/npm_frozen.py —
        # the one `npm install` it allows. An inherited value never survives; a read that fails sets nothing.
        env.pop("TONI_DEP_CHANGES", None)
        try:
            deps, problems = prefire.dependency_changes(batch_file)
            if deps and not problems:
                env["TONI_DEP_CHANGES"] = json.dumps(deps, separators=(",", ":"))
                log.info("Dependency change approved for this fire: "
                         + ", ".join(f"{d['pkg']}@{d['version']} ({d['kind']})" for d in deps))
        except Exception as e:
            env.pop("TONI_DEP_CHANGES", None)
            log.warning(f"Dependency change not read ({type(e).__name__}): no install is allowed for this fire")
        env.pop(STOP_GATE_VAR, None)                 # [TONI-STOP-GATE-1] an inherited value never survives
        stop_gate = stop_gate_env(batch_file, project, "orchestrator.py preflight" in preflight_ask)
        if stop_gate:
            env[STOP_GATE_VAR] = stop_gate
    v = check_bg_ceiling_invariants("orchestrator.fire_toni", env, route_timeout_s)
    if v:
        log.error(f"⛔ Toni NOT fired — bg-wait ceiling: {v[0]}")
        log.error(f"🛡 bg-wait-ceiling: BLOCKED — {v[0].reason}; not fired")
        return -2, str(out_log)
    fv = check_foreground_invariants("orchestrator.fire_toni", env, route_timeout_s)
    if fv:
        log.error(f"⛔ Toni NOT fired — foreground: {fv[0]}")
        log.error(f"🛡 bg-wait-ceiling: BLOCKED — {fv[0].reason} ({fv[0].var}); not fired")
        return -2, str(out_log)
    ceiling_ms = env[BG_WAIT_CEILING_VAR]
    foreground = f"{DISABLE_BG_TASKS_VAR}=1, " + ", ".join(f"{k}={env[k]}" for k in FOREGROUND_BOUND_VARS[1:])
    log.info(f"🛡 bg-wait-ceiling: CLEAN — {BG_WAIT_CEILING_VAR}={ceiling_ms} < {1000 * route_timeout_s} "
             f"(route timeout {route_timeout_s}s); foreground: {foreground}")
    log.info(f"  BG wait ceiling: {ceiling_ms}ms ({BG_WAIT_CEILING_VAR}; route timeout {route_timeout_s}s, margin {BG_WAIT_MARGIN_S}s)")
    log.info(f"  Log: {out_log}")
    try:
        with open(out_log, "w") as lf:
            lf.write(f"=== TONI EXECUTION ===\nBatch: {batch_file.name}\n")
            lf.write(f"Started: {datetime.now().isoformat()}\nCommand: {cmd}\n")
            lf.write(f"BgWaitCeilingMs: {ceiling_ms} (route timeout {route_timeout_s}s, margin {BG_WAIT_MARGIN_S}s)\n")
            lf.write(f"Foreground: {foreground}\n{'='*60}\n\n")
            lf.flush()
            proc = subprocess.Popen(cmd, shell=True, executable="/bin/bash",
                stdout=lf, stderr=subprocess.STDOUT, cwd=str(project),
                preexec_fn=os.setsid, env=env)
            ec = proc.wait(timeout=route_timeout_s)
            lf.write(f"\n{'='*60}\nFinished: {datetime.now().isoformat()}\nExit: {ec}\n")
        log.info(f"Toni finished: exit {ec}")
        return ec, str(out_log)
    except subprocess.TimeoutExpired:
        log.error(f"Toni TIMEOUT after {route_timeout_s//60}m")
        tree = None
        if os.environ.get("TIMEOUT_PARKS", "").strip().lower() != "off":      # queue_daemon.TIMEOUT_PARK_ENV
            try:
                tree = _ExecutorTree(proc.pid)
            except Exception as e:                # the executor's own group is ended below, as before
                log.warning(f"executor tree not read ({type(e).__name__}: {e})")
        try: os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError: pass
        if tree: tree.end(signal.SIGTERM)
        time.sleep(3)
        try: os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError: pass
        if tree: tree.end(signal.SIGKILL)
        _toni_trailer(out_log, f"-1 (TIMEOUT after {route_timeout_s // 60}m — SIGTERM, SIGKILL)")
        return -1, str(out_log)
    except Exception as e:
        log.error(f"Toni error: {e}")
        _toni_trailer(out_log, f"-2 ({type(e).__name__}: {e})")
        return -2, str(out_log)

# ═══════════════════════════════════════════════════════
# POST-EXECUTION
# ═══════════════════════════════════════════════════════
def run_playwright() -> tuple[bool, int]:
    log.info("Running Playwright...")
    try:
        r = subprocess.run(PLAYWRIGHT_CMD, shell=True, capture_output=True,
            text=True, timeout=300, cwd=str(PROJECT_ROOT))
        m = re.search(r'(\d+)\s+passed', r.stdout + r.stderr)
        cnt = int(m.group(1)) if m else 0
        ok = r.returncode == 0
        log.info(f"Playwright: {'PASSED' if ok else 'FAILED'} ({cnt} tests)")
        if not ok: log.warning(f"Stderr:\n{r.stderr[-500:]}")
        return ok, cnt
    except subprocess.TimeoutExpired:
        log.error("Playwright timed out"); return False, 0
    except Exception as e:
        log.error(f"Playwright error: {e}"); return False, 0

# ═══════════════════════════════════════════════════════
# [ORCH-10] ROUTE REF INTEGRITY — detect, never repair
# ═══════════════════════════════════════════════════════
# 2026-09-15: a `git checkout main` run by a human in a live route's working
# directory, 84s after the fire, sent the executor's commit onto `main` instead of
# onto the route branch. The orchestrator looked at its branch, correctly found no
# changes, and returned `passed | gate: not run` — so a commit reached `main` with
# no build gate, no SIT gate and no unit baseline gate.
#
# [ORCH-1] gate-then-merge was not violated; it was bypassed from outside, and the
# orchestrator could not tell. Two states must never look alike:
#   "I ran, and chose to change nothing."  -> passed (no changes), a good outcome
#   "My branch is not where I left it."    -> not passed at all
#
# This code makes the system NOTICE. It deliberately does not prevent (the operating
# rule — never run git in a repo with a live route — lives in LESSONS.md) and it
# deliberately does not repair: a wrong automatic reset on `main` is far worse than a
# loud stop. Every git command below is read-only.

TAMPER_VERDICT = "TAMPERED"  # greppable in the FINAL STATUS line and in orchestrator-unit-log.json
# [ORCH-CONFLICT-1] greppable in the FINAL STATUS gate field. Not a GateOutcome: the gate said PASS
# and was right; it is the merge that followed it that did not land.
MERGE_CONFLICT_VERDICT = "MERGE CONFLICT"
# [ORCH-HANDBACK-GUARD-1] greppable in the FINAL STATUS gate field. Not a GateOutcome: no gate ran.
# Neither product nor environment — the executor said it had not finished.
INCOMPLETE_VERDICT = "INCOMPLETE(executor)"
# [ORCH-TIMEOUT-HOLD-1] likewise Status.INCOMPLETE, not a GateOutcome: the executor did not exit 0 and
# left work on the tree — fire_toni killed it at the route timeout (-1), or anything else (-2, a
# signal, a non-zero exit). No gate ran; the work sits on its branch for a person to salvage.
INCOMPLETE_TIMEOUT_VERDICT = "INCOMPLETE(timeout)"
INCOMPLETE_EXECUTOR_ERROR_VERDICT = "INCOMPLETE(executor-error)"
# [ORCH-EXECUTOR-AUTH-PROBE-1] G-C4: a non-zero exit whose short output is a sign-in failure (602a, 2026-11-11).
INCOMPLETE_EXECUTOR_AUTH_VERDICT = "INCOMPLETE(executor-auth)"
HANDBACK_GUARD_CONFIG = ORCH_DIR / "config" / "handback-guard.json"


def _git_read(cmd: str, cwd: Path) -> str:
    """stdout of a read-only git command, stripped; "" on any failure."""
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=str(cwd))
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


# ── [ORCH-LEDGER-CHAIN-1] (route 623) the control ledger's orchestrator writers ──
# One record per gate verdict, hold and merge, appended where the route's outcome is final (the FINAL STATUS site),
# where a parallel worker is gated and merged, and where the self-mod lane merges. A record that cannot be written is
# a warning, never a changed outcome (OPEN (b)).
def _ledger(kind: str, **fields) -> Optional[dict]:
    try:
        rec = ledger_chain.append(kind, d=ledger_chain.ledger_dir(LOG_DIR), repo=ACTIVE_REPO_NAME, **fields)
    except Exception as e:   # a programming error in a call site must not change a route's outcome either
        log.warning(f"⚠️ ledger: {kind} record not appended ({e})")
        return None
    if rec is None:
        log.warning(f"⚠️ ledger: {kind} record not appended ({ledger_chain.ledger_path(ledger_chain.ledger_dir(LOG_DIR))} not writable)")
    return rec


def _ledger_route_outcome(batch: str, branch: Optional[str], lane: str, status: "Status", gate_outcome: Optional[str],
                          error: Optional[str], hold_verdict: Optional[str], merged: bool,
                          route_tip: Optional[str], target_tip: Optional[str]) -> list:
    """The route's records, in order: its gate verdict (when a gate ran), its hold (the handback guard's or the merge
    hold), its merge (when it landed). Returns the records written."""
    common = {"batch": batch, "branch": branch, "lane": lane, "status": status.value}
    out = []
    if gate_outcome is not None:
        out.append(_ledger("gate", **common, outcome=gate_outcome, detail=(error or "")[:300] or None))
    if hold_verdict is not None:
        out.append(_ledger("hold", **common, verdict=hold_verdict, detail=(error or "")[:300] or None))
    if merged:
        out.append(_ledger("merge", **common, route_tip=route_tip, target=MERGE_TARGET, target_tip=target_tip))
    return [r for r in out if r is not None]


def _snapshot_heads(proj: Path) -> dict:
    """Every local branch -> its SHA. The S3 baseline: anything that moves here and is
    not the route's own branch is a commit the route did not own."""
    out = _git_read("git show-ref --heads", proj)
    heads = {}
    for line in out.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            heads[parts[1]] = parts[0]
    return heads


@dataclass
class RouteHandoff:
    """[ORCH-10] S1 — the route's expected git state at the moment control passes to the
    executor. Captured once, immediately before fire_toni()."""
    branch: Optional[str]              # branch name the orchestrator resolved, or None
    branch_sha: Optional[str]          # that branch's SHA at hand-off
    head_ref: Optional[str]            # 'refs/heads/<x>'; None when HEAD was already detached
    head_sha: Optional[str]
    heads: dict = field(default_factory=dict)  # ref -> sha for every local branch


@dataclass
class TamperReport:
    """[ORCH-10] S2/S3 — a description of what moved. Never a repair instruction."""
    expected_ref: Optional[str]
    found_ref: Optional[str]
    branch: Optional[str]
    branch_sha_at_handoff: Optional[str]
    branch_sha_now: Optional[str]
    stray: list = field(default_factory=list)  # [{"ref","was","now","commits":[sha,...]}]

    @property
    def label(self) -> str:
        """One line for FINAL STATUS / notify / Result.tampered. Names both refs (AC-O10-01)."""
        s = (f"{TAMPER_VERDICT} — route ref moved: expected {self.expected_ref or '(none)'}, "
             f"found {self.found_ref or '(detached HEAD)'}")
        if self.stray:
            n = sum(len(x["commits"]) for x in self.stray)
            s += f"; {n} commit(s) on {len(self.stray)} ref(s) the route did not own"
        return s

    def log_lines(self) -> list:
        """The loud log. A human reading only this knows exactly what to look at."""
        out = [
            f"🚨 {TAMPER_VERDICT}: the route's git state moved between hand-off and return.",
            f"   expected HEAD on : {self.expected_ref or '(none — HEAD was detached at hand-off)'}",
            f"   found HEAD on    : {self.found_ref or '(detached HEAD)'}",
            f"   route branch     : {self.branch or '(none)'} "
            f"— was {(self.branch_sha_at_handoff or '(absent)')[:7]}, "
            f"now {(self.branch_sha_now or '(absent)')[:7]}",
        ]
        for x in self.stray:
            out.append(f"   ⚠️  commits on a ref this route did not own: {x['ref']} "
                       f"{x['was'][:7] if x['was'] else '(new)'} → {x['now'][:7]}")
            for sha in x["commits"]:
                out.append(f"        {sha}")
        out += [
            "   NO gate was run. NO merge was performed. NO ref was modified by the orchestrator.",
            "   This is neither `passed` nor `failed(product)` — the run observed a repo that is",
            "   not the one it was handed. Inspect by hand before trusting anything above.",
        ]
        return out


def capture_handoff(proj: Path, branch_name: Optional[str]) -> RouteHandoff:
    """[ORCH-10] S1. Called immediately before fire_toni(), in the route's working dir."""
    head_ref = _git_read("git symbolic-ref --quiet HEAD", proj) or None
    return RouteHandoff(
        branch=branch_name,
        branch_sha=_git_read(f"git rev-parse --verify {branch_name}", proj) or None if branch_name else None,
        head_ref=head_ref,
        head_sha=_git_read("git rev-parse HEAD", proj) or None,
        heads=_snapshot_heads(proj),
    )


def check_route_integrity(proj: Path, h: RouteHandoff) -> Optional[TamperReport]:
    """[ORCH-10] S2. Re-check name, SHA and HEAD ref on return — BEFORE the no-changes
    decision. Returns None on an honest run (S4: that path must stay byte-identical),
    a TamperReport when HEAD is no longer on the ref the route was handed.

    S3: the report also names commits that landed on refs the route did not own, with
    their SHAs. It does not move, reset, revert or delete anything."""
    head_ref_now = _git_read("git symbolic-ref --quiet HEAD", proj) or None
    if head_ref_now == h.head_ref:
        return None  # honest run — including the legitimate no-changes case

    branch_ref = f"refs/heads/{h.branch}" if h.branch else None
    report = TamperReport(
        expected_ref=h.head_ref,
        found_ref=head_ref_now,
        branch=h.branch,
        branch_sha_at_handoff=h.branch_sha,
        branch_sha_now=_git_read(f"git rev-parse --verify {h.branch}", proj) or None if h.branch else None,
    )

    # S3 — damage detection. Any local head other than the route's own that advanced.
    for ref, now in _snapshot_heads(proj).items():
        if ref == branch_ref:
            continue
        was = h.heads.get(ref)
        if was == now:
            continue
        rng = f"{was}..{now}" if was else now
        commits = _git_read(f"git log --oneline --no-decorate {rng}", proj).splitlines()
        report.stray.append({"ref": ref, "was": was, "now": now, "commits": commits})
    return report


def _log_tamper_outcome(archive: Path, repo_path: Path, report: TamperReport):
    """[ORCH-10] AC-O10-05 — the tampered verdict is persisted alongside the unit-gate
    entries, in the same file, carrying `verdict: TAMPERED`. Grep the archive for
    TAMPERED and every such run surfaces; no honest entry ever carries that key."""
    archive.mkdir(parents=True, exist_ok=True)
    log_file = archive / "orchestrator-unit-log.json"
    entries = []
    if log_file.exists():
        try:
            entries = json.loads(log_file.read_text())
        except (json.JSONDecodeError, IOError):
            entries = []
    entries.append({
        "timestamp": datetime.now().isoformat(),
        "repo": str(repo_path),
        "repo_name": ACTIVE_REPO_NAME,
        "verdict": TAMPER_VERDICT,
        "passed": False,
        "signal": "route-ref-moved",
        "detail": report.label,
        "expected_ref": report.expected_ref,
        "found_ref": report.found_ref,
        "branch": report.branch,
        "branch_sha_at_handoff": report.branch_sha_at_handoff,
        "branch_sha_now": report.branch_sha_now,
        "stray_commits": report.stray,
        "baseline": None,
        "branch_run": None,
    })
    log_file.write_text(json.dumps(entries, indent=2))


def _gate_status_label(gate_error: Optional[str], gate_outcome: Optional[str],
                       gate_collection: Optional[str], unit_collection: Optional[str] = None,
                       tampered: Optional[str] = None, incomplete: Optional[str] = None,
                       incomplete_verdict: str = INCOMPLETE_VERDICT) -> str:
    """[ORCH-2] `PASS (7 files/18 tests, 6.6s)` when the SIT summary parsed; the prior wording
    (`PASS` / verdict label / `not run`) when it did not.
    [ORCH-3] appends ` | unit: <baseline> → <branch>` when the unit baseline gate ran.
    [ORCH-10] a tampered run never ran a gate, and says so in a way that cannot be misread
    as the ordinary ungated `not run`.
    [ORCH-HANDBACK-GUARD-1] likewise an incomplete route: `incomplete` is "<rule> at line <n>".
    [ORCH-TIMEOUT-HOLD-1] or "exit <ec>", under its own `incomplete_verdict`."""
    if tampered:
        return f"not run ({TAMPER_VERDICT} — route ref moved)"
    if incomplete:
        return f"not run ({incomplete_verdict} — {incomplete})"
    s = gate_error or gate_outcome or "not run"
    if gate_collection:
        s = f"{s} ({gate_collection})"
    if unit_collection:
        s = f"{s} | unit: {unit_collection}"
    return s

def notify(result: Result):
    e = "✅" if result.status == Status.PASSED else ("🚧" if result.status == Status.BLOCKED else
        ("🚨" if result.status == Status.TAMPERED else ("🛑" if result.status == Status.STOPPED else ("⏸" if result.status == Status.HELD else "❌"))))
    status_label = "passed (no changes)" if result.no_changes and result.status == Status.PASSED else result.status.value
    msg = f"{e} {result.batch_file} — {status_label} | {result.briefs} briefs | {result.duration_s:.0f}s"
    if result.tampered:
        # [ORCH-10] the gate is named even though none ran — silence here is what made the
        # 2026-09-15 incident read as an ordinary halt-and-report.
        msg += f" | gate: {_gate_status_label(None, None, None, None, result.tampered)}"
    elif result.gate_outcome:
        msg += f" | gate: {_gate_status_label(None, result.gate_outcome, result.gate_collection, result.unit_collection)}"
    if result.error:
        msg += f"\n  {result.error}"
    if result.playwright_ok is not None:
        msg += f" | PW: {'✅' if result.playwright_ok else '❌'} ({result.pw_tests})"
    if result.new_migrations:
        msg += f"\n  ⚠️  {len(result.new_migrations)} migrations to apply manually"
        for m in result.new_migrations:
            msg += f"\n    npx supabase db query --linked -f supabase/migrations/{m}"
    log.info(f"\n{'━'*60}\n{msg}\n{'━'*60}")

    # Slack notification
    if HAS_SLACK:
        try:
            slack_notify.notify_batch(
                result.batch_file, result.status.value,
                briefs=result.briefs, duration_s=result.duration_s,
                migrations=result.new_migrations, exit_code=result.exit_code
            )
        except Exception as ex:
            log.warning(f"Slack notify failed: {ex}")

    # Rate limit warning via Slack
    if HAS_SLACK:
        caps = rate_limiter.load_caps()
        data = rate_limiter.load()
        today_key = rate_limiter.today_key()
        today = data.get("daily", {}).get(today_key, {})
        batch_pct = today.get("batches", 0) / caps["daily_batches"] * 100 if caps["daily_batches"] > 0 else 0
        if batch_pct >= 80:
            try:
                slack_notify.notify_rate_warning(
                    today.get("batches", 0), caps["daily_batches"],
                    today.get("briefs", 0), caps["daily_briefs"]
                )
            except Exception:
                pass

# ═══════════════════════════════════════════════════════
# STATE
# ═══════════════════════════════════════════════════════
def load_state() -> dict:
    if STATE_FILE.exists(): return json.loads(STATE_FILE.read_text())
    return {"queue":[], "completed":[], "failed":[], "stopped":[], "held":[], "watched":{}}
def save_state(s):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(s, indent=2, default=str))
def fhash(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()

def write_running(batch_file: Path, brief_count: int, log_file: str = ""):
    """Write running.json so dashboard knows what's executing. [QUEUE-PAUSE-OPAQUE] With the pid, so
    a marker a killed route leaves behind is judged dead by the queue daemon (P-STALE), not waited on."""
    RUNNING_FILE.write_text(json.dumps({
        "batch_file": batch_file.name,
        "briefs": brief_count,
        "started": datetime.now().isoformat(),
        "log_file": log_file,
        "pid": os.getpid(),
    }, indent=2))

def clear_running():
    """Remove running.json when execution completes."""
    try:
        RUNNING_FILE.unlink(missing_ok=True)
    except Exception:
        pass


# ── the fire lock (S7-CORE-8 [ORCH-4]) ────────────────────────────────────────────────
# The lock is PER REPO. System Prompt §5.19.1 holds that cross-repo parallel fires are safe —
# different worktrees, different merge targets, no collision — and that was true of the design
# and false of this implementation: one global `state/running.json` refused a clinical-mp route
# while an orchestrator meta-fire held it (observed 2026-09-12). Within a repo the lock is
# still serial; across repos it no longer refuses.
#
# Two files, deliberately:
#   state/running-<repo>.json  — the LOCK. One per repo. This is what is taken and released.
#   state/running.json         — a MIRROR of the newest live lock, maintained for the readers
#                                that predate per-repo locking and know only this path:
#                                qstat.sh, watchdog.sh, and show_status() below. A migration
#                                that orphans a reader is worse than the bug it fixes
#                                (brief decision 2), so the old path keeps working.
# The mirror is derived, never authoritative: every write and every clear rebuilds it from the
# per-repo locks, so it can go stale only for as long as one call takes.
_RUNNING_MARKER_GLOB = "running-*.json"


def _marker_repo_slug(repo_name: str) -> str:
    """Repo name → a filename component. Never empty, never a path traversal."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", (repo_name or "").strip()).strip("-.")
    return slug or "unknown"


def _running_marker_dir() -> Path:
    # Resolved per call, not at import: ORCH_DIR is patched in tests and the marker must
    # follow it.
    return ORCH_DIR / "state"


def _legacy_running_marker() -> Path:
    """state/running.json — the pre-[ORCH-4] path. Kept as a mirror, see above."""
    return _running_marker_dir() / "running.json"


def _running_marker_path(repo_name: Optional[str] = None) -> Path:
    """The lock file for `repo_name`. With no repo, the legacy path — that is the shape the
    pre-[ORCH-4] callers and tests use, and it still means "the fire", globally."""
    if not repo_name:
        return _legacy_running_marker()
    return _running_marker_dir() / f"running-{_marker_repo_slug(repo_name)}.json"


def _pid_alive(pid) -> Optional[bool]:
    """True / False / None where None is "exists but is not ours to signal" (PermissionError).
    None is treated as ALIVE by the lock — refusing a live fire we cannot prove is dead is the
    safe direction."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return None


def _read_marker(path: Path) -> Optional[dict]:
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, IOError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _refresh_legacy_running_mirror():
    """Rebuild state/running.json from the per-repo locks: the newest one, or nothing at all.

    Called after every write and every clear. A stale per-repo lock is NOT cleaned here —
    cleanup is the lock check's job and is scoped to one repo (brief decision 3); the mirror
    only reflects what the lock files say."""
    legacy = _legacy_running_marker()
    # A LIVE lock always wins over a dead one, whatever the timestamps say: the single-file
    # readers ask "is a fire running?", and answering with a corpse while a real fire burns
    # would be the [ORCH-4] bug again in miniature. With only dead locks left, the newest of
    # those is mirrored — qstat.sh's "stale PID" branch is a real, reachable report.
    newest = None
    newest_live = False
    for p in sorted(_running_marker_dir().glob(_RUNNING_MARKER_GLOB)):
        data = _read_marker(p)
        if data is None:
            continue
        live = _pid_alive(data.get("pid", 0)) is not False
        if newest is None or (live, str(data.get("started_at", ""))) > \
                (newest_live, str(newest.get("started_at", ""))):
            newest, newest_live = data, live
    try:
        if newest is None:
            legacy.unlink(missing_ok=True)
        else:
            legacy.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_text(json.dumps(newest, indent=2))
    except OSError:
        pass


def _write_running_marker(batch_file: Path, repo_name: str, repo_path: Path,
                          branch: str, meta_fire_worktree: Optional[Path],
                          is_self_mod: bool, route_worktree: Optional[Path] = None):
    """Take the fire lock for `repo_name`: state/running-<repo>.json, plus the mirror.
    [ORCH-CONTROL-SCOPE-1] `route_worktree`: the tree a `worktree_mode: parallel` route runs in — the
    route's tree for qstat.sh, and the daemon's sign that the main checkout was never the route's."""
    marker_dir = _running_marker_dir()
    marker_dir.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({
        "pid": os.getpid(),
        "batch_id": batch_file.stem,
        "repo": repo_name,
        "repo_path": str(repo_path),
        "branch": branch,
        "started_at": datetime.now().astimezone().isoformat(),
        "meta_fire_worktree": str(meta_fire_worktree) if meta_fire_worktree else None,
        "route_worktree": str(route_worktree) if route_worktree else None,
        "is_self_mod": is_self_mod,
    }, indent=2)
    _running_marker_path(repo_name).write_text(payload)
    _refresh_legacy_running_mirror()


def _clear_running_marker(repo_name: Optional[str] = None):
    """Release the fire lock.

    With a repo: release THAT repo's lock only — another repo's live fire is untouched.
    Without one (the pre-[ORCH-4] call shape): release every lock this process owns, plus the
    mirror. Either way the mirror is rebuilt afterwards, so a still-live fire in another repo
    reappears in state/running.json immediately."""
    if repo_name:
        try:
            _running_marker_path(repo_name).unlink(missing_ok=True)
        except OSError:
            pass
    else:
        me = os.getpid()
        for p in list(_running_marker_dir().glob(_RUNNING_MARKER_GLOB)):
            data = _read_marker(p)
            if data is None or data.get("pid") == me:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
        try:
            _legacy_running_marker().unlink(missing_ok=True)
        except OSError:
            pass
    _refresh_legacy_running_mirror()


def _lock_candidates(repo_name: Optional[str]) -> list:
    """The marker files the lock check must consider for `repo_name`.

    Scoped deliberately (brief decision 3): with a repo, only that repo's lock — and, when it
    has none yet, a pre-[ORCH-4] mirror that names it (or names nobody), so a marker written by
    the old code is still honoured and still cleaned. Repo B's lock is never in repo A's list,
    so a dead PID under A can never clear B."""
    if not repo_name:
        # Legacy/global shape: any live fire anywhere refuses.
        paths = sorted(_running_marker_dir().glob(_RUNNING_MARKER_GLOB))
        legacy = _legacy_running_marker()
        if legacy.exists():
            paths.append(legacy)
        return paths
    own = _running_marker_path(repo_name)
    if own.exists():
        return [own]
    legacy = _legacy_running_marker()
    if legacy.exists():
        data = _read_marker(legacy)
        if data is None or data.get("repo") in (None, "", repo_name):
            return [legacy]
    return []


def _check_stale_marker(repo_name: Optional[str] = None) -> bool:
    """Take-or-refuse the fire lock at startup, for `repo_name`.

    Returns True if safe to proceed. Exits with code 4 if a fire is already live FOR THIS REPO.
    A fire in a different repo is not this repo's business and does not refuse it (AC-O4-01).
    """
    for marker in _lock_candidates(repo_name):
        data = _read_marker(marker)
        if data is None:
            marker.unlink(missing_ok=True)
            continue

        pid = data.get("pid", 0)
        alive = _pid_alive(pid)
        if alive is False:
            log.warning(
                f"⚠️  Stale running.json from {data.get('started_at', '?')} "
                f"(pid {pid} no longer alive); cleaned up."
            )
            marker.unlink(missing_ok=True)
            continue

        # Alive, or alive-but-not-ours-to-signal. Refuse, and NAME THE REPO (AC-O4-02) —
        # "another fire" on line 2 of a log whose line 1 says `Executor: …` reads as progress.
        who = data.get("repo") or repo_name or "?"
        _refresh_legacy_running_mirror()
        print(
            f"❌ A fire is already in progress for repo '{who}' "
            f"(pid {pid}, batch {data.get('batch_id', '?')}, "
            f"started {data.get('started_at', '?')}). "
            f"Wait or kill the existing process. "
            f"Fires for OTHER repos are not blocked by this lock.",
            file=sys.stderr,
        )
        sys.exit(4)

    _refresh_legacy_running_mirror()
    return True


# ═══════════════════════════════════════════════════════
# WORKTREES (PARALLEL)
# ═══════════════════════════════════════════════════════
def create_worktree(name: str, wid: int) -> Optional[Path]:
    wt = WORKTREE_BASE / f"toni-{wid}"
    br = f"{BRANCH_PREFIX}-{name}-w{wid}"
    try:
        if wt.exists():
            subprocess.run(f"cd {PROJECT_ROOT} && git worktree remove {wt} --force",
                shell=True, capture_output=True)
        r = subprocess.run(f"cd {PROJECT_ROOT} && git worktree add {wt} -b {br}",
            shell=True, capture_output=True, text=True)
        if r.returncode != 0:
            r = subprocess.run(f"cd {PROJECT_ROOT} && git worktree add {wt} {br}",
                shell=True, capture_output=True, text=True)
        if r.returncode == 0:
            log.info(f"Worktree: {wt} (branch: {br})"); return wt
        log.error(f"Worktree fail: {r.stderr}"); return None
    except Exception as e:
        log.error(f"Worktree error: {e}"); return None

def cleanup_worktree(wt: Path):
    try:
        subprocess.run(f"cd {PROJECT_ROOT} && git worktree remove {wt} --force",
            shell=True, capture_output=True)
        log.info(f"Cleaned: {wt}")
    except: pass

def merge_branch(br: str) -> bool:
    r = subprocess.run(f"cd {PROJECT_ROOT} && git merge {br} --no-edit",
        shell=True, capture_output=True, text=True)
    if r.returncode == 0:
        log.info(f"Merged {br}")
        _ledger("merge", branch=br, lane="parallel-worker", target=MERGE_TARGET,
                target_tip=_git_read("git rev-parse HEAD", PROJECT_ROOT) or None)   # [ORCH-LEDGER-CHAIN-1]
        return True
    log.error(f"Merge conflict on {br} — MANUAL RESOLUTION NEEDED"); return False


def _gate_parallel_branch(wt: Path, br: str) -> "GateVerdict":
    """[ORCH-CONTROL-SCOPE-1] C5 / ORCH-PARALLEL-GATE-1: the route lane's pre-merge gate, for one
    `parallel` worker's branch, in its own worktree. The worker's uncommitted output is committed on
    its branch first — the route lane's `git add -A` — so the gate judges exactly what a merge would
    bring in. PASS merges; anything else preserves the branch, with a git note, as the route lane does."""
    subprocess.run("git add -A", shell=True, capture_output=True, cwd=str(wt))
    if subprocess.run("git diff --cached --quiet", shell=True, capture_output=True, cwd=str(wt)).returncode != 0:
        r = subprocess.run(f'git commit -m "fix: {br} — parallel worker output"', shell=True,
                           capture_output=True, text=True, cwd=str(wt))
        log.info(f"📦 Committed {br}'s uncommitted output before its gate" if r.returncode == 0
                 else f"⚠️ Commit failed on {br}: {r.stderr.strip()}")
    try:
        v = run_pre_merge_gates(wt, br)
    except Exception as e:
        v = _classify_gate_failure("build", str(e), wt, -1)
        log.error(f"⛔ Pre-merge gate raised on {br}: {e} → {v.label}")
    if v.outcome is not GateOutcome.PASS:
        subprocess.run(f'git notes add -m "PRE-MERGE GATE: {v.outcome.value} — {v.gate}: {v.signal}"',
                       shell=True, capture_output=True, cwd=str(wt))
        log.error(f"⛔ {v.outcome.value} — {MERGE_TARGET} NOT merged. Branch preserved: {br}. {v.label}")
    _ledger("gate", branch=br, lane="parallel-worker", outcome=v.outcome.value,
            detail=None if v.outcome is GateOutcome.PASS else (v.label or "")[:300])   # [ORCH-LEDGER-CHAIN-1]
    return v


# ── [ORCH-CONTROL-SCOPE-1] C4 · YORSIE-WORKTREE-1: the single route of a `worktree_mode: parallel` repo ──
# Yorsie's project_dir is the tree yorsie-dev.service (:5175) serves. Until this, a Yorsie route cut its
# branch there, the executor wrote there for the whole route and the gate built there: the dev server
# served a half-written, ungated branch (logs/yorsie/orch-97-*.log, orch-98-*.log: `Project:
# /home/gkassa/spectricom-dev-pipeline`), although repos.yaml declared `worktree_mode: parallel`.
# Now the route runs, is gated and merges in <worktree_base>/<route>. The main checkout's branch is never
# switched, and MERGE_TARGET moves there only by fast-forward, after a PASS.
ROUTE_NOT_LANDED_VERDICT = "NOT LANDED"

# ═══════════════════════════════════════════════════════
# [ORCH-MERGE-HOLD-1] (route 757; 621 slice 2 of 2; RM-OPS-01-F-02 + RM-OPS-03-F-01; T-OPX-02; C-OPX02)
# A GREEN ROUTE THAT TOUCHES THE SUPPLY CHAIN OR THE CONTROL PLANE IS HELD FOR A HUMAN MERGE
# ═══════════════════════════════════════════════════════
# A route whose diff against MERGE_TARGET touches a path config/merge-hold.json lists (lockfiles, dependency manifests,
# .npmrc, workflows, .claude, .mcp.json, hooks — the list is data) is not merged even when every gate is green: the
# branch is kept, a `MERGE HOLD:` line is appended to its tip's note, and the route ends HELD (EXIT_HELD) — the daemon
# says so and fires the next brief, it does not pause. George or Gemma release it with
# `queue_daemon.py release-hold <repo> <route branch> --by George|Gemma --reason "<why>"`, which appends a
# `MERGE HOLD RELEASE:` line to the same note and queues a gates-only re-gate of that tip (ORCH-REGATE-GATE-ONLY-1);
# the re-gate lands it through the normal landing — gates first, never a bare merge. A missing or invalid list holds
# every green route (fail closed, as config/handback-guard.json does for the handback guard).
MERGE_HOLD_FILE = ORCH_DIR / "config" / "merge-hold.json"
MERGE_HOLD_VERDICT = "HELD FOR HUMAN MERGE"
MERGE_HOLD_PREFIX = "MERGE HOLD:"
MERGE_HOLD_RELEASE_PREFIX = "MERGE HOLD RELEASE:"


def load_merge_hold(path: Optional[Path] = None) -> tuple:
    """(the listed path patterns, None) or (None, why the list cannot be read). Strict: a JSON object whose `paths`
    is a non-empty list of non-empty strings; anything else is unreadable (the caller holds every green route)."""
    p = path if path is not None else MERGE_HOLD_FILE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"{p.name} unreadable ({type(e).__name__})"
    paths = data.get("paths") if isinstance(data, dict) else None
    if not isinstance(paths, list) or not paths or not all(isinstance(x, str) and x.strip() for x in paths):
        return None, f"{p.name} has no non-empty `paths` list of path patterns"
    return [x.strip() for x in paths], None


def merge_hold_paths(changed: list, patterns: list) -> list:
    """The changed paths any listed pattern names (prefire.path_matches: a pattern with no '/' matches any one name in
    the path; one with a '/' matches the path or a directory it sits under). Pure; sorted, each once."""
    return sorted({c for c in changed if c and any(prefire.path_matches(c, pat) for pat in patterns)})


def _merge_hold_released(proj: Path, branch: str) -> Optional[str]:
    """The newest `MERGE HOLD RELEASE:` line on the route's held tip — the branch's own tip, or, in a gates-only
    re-gate, the tip it re-gates (REGATE.sha); None when there is none."""
    tips = [t for t in (REGATE.sha if REGATE is not None else None,
                        _git_read(f"git rev-parse --verify -q {shlex.quote('refs/heads/' + branch)}", proj)) if t]
    for tip in tips:
        lines = _git_read(f"git notes show {tip}", proj).splitlines()
        released = [l for l in lines if l.startswith(MERGE_HOLD_RELEASE_PREFIX)]
        if released:
            return released[-1]
    return None


def _merge_hold_verdict(proj: Path, branch: str) -> Optional[str]:
    """None — the route may land; else the `MERGE HOLD:` line naming why it is held. Read-only. The diff is the
    route's own against MERGE_TARGET (`git diff --name-only MERGE_TARGET...HEAD`, the branch checked out at `proj`).
    A released hold (`_merge_hold_released`) lands; an unreadable list or diff holds (fail closed)."""
    if _merge_hold_released(proj, branch) is not None:
        return None
    patterns, why = load_merge_hold()
    if why:
        return f"{MERGE_HOLD_PREFIX} {why} — every green route is held until it is fixed"
    r = subprocess.run(f"git diff --name-only {MERGE_TARGET}...HEAD", shell=True, capture_output=True, text=True,
                       cwd=str(proj))
    if r.returncode != 0:
        return f"{MERGE_HOLD_PREFIX} the route's diff against {MERGE_TARGET} could not be read — held (fail closed)"
    held = merge_hold_paths(r.stdout.splitlines(), patterns)
    if not held:
        return None
    shown = ", ".join(held[:8]) + (f" (+{len(held) - 8} more)" if len(held) > 8 else "")
    return f"{MERGE_HOLD_PREFIX} {shown} — listed in config/merge-hold.json; a human merges it"


def _create_route_worktree(batch_file: Path) -> tuple[Optional[Path], str]:
    """(<WORKTREE_BASE>/<route>, "") detached at MERGE_TARGET — _run_batch_inner cuts the route branch in
    it exactly as in a single-stream checkout — or (None, why). A worktree an earlier attempt of the same
    route left (kept on failure) is never reused or removed: this one gets a `-<ts>` suffix. The
    git-ignored dependency trees are linked from the main checkout (_link_unit_deps, the unit baseline's
    rule), so the executor and the gate see the node_modules the dev tree builds with."""
    if WORKTREE_BASE.resolve() == PROJECT_ROOT.resolve():
        return None, (f"worktree_mode: parallel needs a worktree_base outside {PROJECT_ROOT} "
                      f"(config/repos.yaml, repo {ACTIVE_REPO_NAME})")
    wt = WORKTREE_BASE / batch_file.stem
    if wt.exists():
        wt = WORKTREE_BASE / f"{batch_file.stem}-{datetime.now():%Y%m%d-%H%M%S}"
    try:
        WORKTREE_BASE.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return None, f"cannot create {WORKTREE_BASE}: {e}"
    r = subprocess.run(f"git -C {shlex.quote(str(PROJECT_ROOT))} worktree add --detach "
                       f"{shlex.quote(str(wt))} {shlex.quote(MERGE_TARGET)}",
                       shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        return None, f"git worktree add {wt} {MERGE_TARGET} failed: {r.stderr.strip()[-300:]}"
    links = _link_unit_deps(PROJECT_ROOT, wt, isolated=ISOLATED_DEPS)
    if not ISOLATED_DEPS:
        log.info(f"🌳 Route worktree: {wt} (from {MERGE_TARGET}; {len(links)} dependency path(s) linked from "
                 f"{PROJECT_ROOT}) — the main checkout is not the route's")
        return wt, ""
    # [ORCH-PREFIRE-RUNTIME-1] D3: a tree that cannot be built is a route that does not fire — never the link.
    built, why = _install_unit_deps(PROJECT_ROOT, wt)
    if why:
        for d in links:
            d.unlink(missing_ok=True)
        subprocess.run(f"git -C {shlex.quote(str(PROJECT_ROOT))} worktree remove --force {shlex.quote(str(wt))}",
                       shell=True, capture_output=True)
        subprocess.run(f"git -C {shlex.quote(str(PROJECT_ROOT))} worktree prune", shell=True, capture_output=True)
        return None, f"isolated deps: {why}"
    log.info(f"🌳 Route worktree: {wt} (from {MERGE_TARGET}; isolated deps — built its own "
             f"{_describe_built(wt, built)}; linked from {PROJECT_ROOT}: "
             f"{', '.join(str(d.relative_to(wt)) for d in links) or 'nothing'}) — the main checkout is not the "
             f"route's, nor are its dependency trees")
    return wt, ""


def _finish_route_worktree(wt: Path, result: Optional["Result"]):
    """A route that merged, or changed nothing, leaves no worktree; any other keeps it, named in the log.
    The dependency links are removed first, so the removal can never reach into the main checkout."""
    branch = _git_read("git rev-parse --abbrev-ref HEAD", wt) or "?"
    if result is None or result.status not in (Status.PASSED, Status.STOPPED):   # STOPPED merged as PASSED (G-3)
        log.warning(f"🌳 Route worktree preserved: {wt} (branch {branch}). After review: "
                    f"git -C {PROJECT_ROOT} worktree remove {wt}")
        return
    env_name, _ = _gate_env_file(PROJECT_ROOT)
    for rel in list(UNIT_BASELINE_LINK_PATHS) + ([env_name] if env_name else []):
        if (wt / rel).is_symlink():
            try:
                (wt / rel).unlink()
            except OSError as e:
                log.warning(f"⚠️ Route worktree: could not unlink {rel}: {e}")
    subprocess.run(f"git -C {shlex.quote(str(PROJECT_ROOT))} worktree remove --force {shlex.quote(str(wt))}",
                   shell=True, capture_output=True)
    subprocess.run(f"git -C {shlex.quote(str(PROJECT_ROOT))} worktree prune", shell=True, capture_output=True)
    if ISOLATED_DEPS and wt.exists():
        log.warning(f"⚠️ Route worktree: {wt} is still on disk after `git worktree remove`, with the dependency "
                    f"trees it built. After review: git -C {PROJECT_ROOT} worktree remove --force {wt}")
        return
    log.info(f"🌳 Route worktree removed: {wt}" + (" (with the dependency trees it built)" if ISOLATED_DEPS else ""))


def _checkout_holding(branch: str, repo: Path) -> Optional[Path]:
    """The checkout (main or linked worktree) that has refs/heads/<branch> checked out, or None."""
    path = None
    for line in _git_read("git worktree list --porcelain", repo).splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line == f"branch refs/heads/{branch}" and path is not None:
            return path
    return None


def _leave_route_branch(proj: Path, route_wt: Optional[Path], detach: bool = False):
    """The route lane's `git checkout MERGE_TARGET` once a route is done with its branch. A route
    worktree stays on its branch instead (kept, named, for inspection) — or, `detach`, lets go of it so
    the branch can be deleted; MERGE_TARGET belongs to the main checkout, which a route never switches."""
    if route_wt is None:
        subprocess.run(f"git checkout {MERGE_TARGET}", shell=True, capture_output=True, cwd=str(proj))
    elif detach:
        subprocess.run("git checkout -q --detach", shell=True, capture_output=True, cwd=str(proj))


def _land_from_route_worktree(wt: Path, branch: str, toni_commits: int) -> Optional[str]:
    """Merge a gated route branch into MERGE_TARGET from its worktree. None when it landed; else the
    verdict, with the branch checked out again in the kept worktree and MERGE_TARGET untouched.

    The merge is made in the worktree, on a detached HEAD at MERGE_TARGET's tip, so a conflict is met
    and aborted there, never in the main checkout. MERGE_TARGET then moves by fast-forward only: in the
    checkout that holds it (`git merge --ff-only`, which refuses rather than overwrite a local change),
    or by a compare-and-swap `update-ref` when no checkout holds it."""
    def git(cmd: str, cwd: Path = wt) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=str(cwd))

    pre = _git_read(f"git rev-parse {MERGE_TARGET}", wt)
    d = git(f"git checkout -q --detach {MERGE_TARGET}")
    if d.returncode != 0:
        git(f"git checkout -q {branch}")
        return f"{ROUTE_NOT_LANDED_VERDICT} — the route worktree {wt} could not detach at {MERGE_TARGET}: {d.stderr.strip()[-300:]}"
    r = git(f"git merge {branch} --no-edit -m \"Merge branch '{branch}'\"")
    if r.returncode != 0:
        unmerged = git("git diff --name-only --diff-filter=U").stdout.split()
        a = git("git merge --abort")
        if a.returncode != 0:
            log.error(f"❌ git merge --abort failed in {wt}: {a.stderr.strip()}")
        git(f"git checkout -q {branch}")
        log.error(f"⚠️ Merge conflict on {branch}, met in the route worktree {wt} — MANUAL RESOLUTION NEEDED")
        return f"{MERGE_CONFLICT_VERDICT} — {branch} → {MERGE_TARGET} ({', '.join(unmerged)})"
    merged = _git_read("git rev-parse HEAD", wt)
    ff_ref = branch if merged == _git_read(f"git rev-parse {branch}", wt) else merged
    holder = _checkout_holding(MERGE_TARGET, wt)
    if holder is not None:
        r, how = git(f"git merge --ff-only {ff_ref}", cwd=holder), f"fast-forwarded in {holder}"
    else:
        r = git(f'git update-ref -m "merge {branch}: Fast-forward" refs/heads/{MERGE_TARGET} {merged} {pre}')
        how = "ref moved (no checkout holds it)"
    post = _git_read(f"git rev-parse {MERGE_TARGET}", wt)
    if r.returncode != 0 or (post == pre and toni_commits > 0):
        git(f"git checkout -q {branch}")
        where = f"checked out at {holder}" if holder else "checked out nowhere"
        why = (r.stderr or r.stdout).strip()[-300:] if r.returncode != 0 else f"its tip is unchanged ({pre[:7]})"
        return (f"{ROUTE_NOT_LANDED_VERDICT} — {MERGE_TARGET} is {where} and did not fast-forward to the merged "
                f"commit {merged[:7]}: {why}")
    log.info(f"🔀 Merged {branch} → {MERGE_TARGET} ({pre[:7]} → {post[:7]}) from the route worktree; "
             f"{MERGE_TARGET} {how}")
    return None


def retire_batch_file(batch_file: Path) -> Optional[Path]:
    """Retire a QUEUED batch file to queue/done/ — part of the merge's own completion.

    D-S7CORE14-02: the process that merges is the only process that knows the merge happened.
    Until QUEUE-RETIRE-1 the scheduler owned this half of the transaction and did it only after
    `self.current_process.wait()` returned (queue_daemon.py:325). Everything between the merge
    inside this process and that line was an unguarded window, and a kill in it left an
    already-merged brief queued: RESOLVER-1 merged as f1359634 on 21 Sep, sat in queue/ for five
    days, and was re-fired on the 26th. Widening the window was never the fix; moving the
    retirement to the side that knows is.

    BOUNDED — and the bound is the point. Only a batch file whose parent IS queue/ moves. A
    batch passed by path from anywhere else (the DATE-7 shape,
    `orchestrator.py run ~/spectricom-clinical-mp/briefs/41-….md --repo clinical-mp`) is never
    touched and this returns None: that invocation behaves byte-identically to before.
    queue/done/, queue/failed/ and queue/held/ are the scheduler's trays, not the queue, so a
    file already parked in one of them is not queued and does not move either.

    Never raises. A failed retirement must not turn a good merge into a failed route.
    """
    try:
        src = Path(batch_file)
        if not src.is_file():
            return None
        if src.resolve().parent != QUEUE_DIR.resolve():
            return None            # not queued — the path lane, untouched
        QUEUE_DONE.mkdir(parents=True, exist_ok=True)
        dst = QUEUE_DONE / src.name
        src.replace(dst)           # same filesystem by construction — atomic rename
        log.info(f"🗃️  Retired {src.name} → queue/done/ (the merge retires its own brief)")
        return dst
    except Exception as e:
        log.warning(f"⚠️ Could not retire batch file {batch_file}: {e}")
        return None


def _self_mod_auto_merge(orch_dir: Path, branch_name: str, gate_outcome: Optional[str] = None,
                         batch_file: Optional[Path] = None) -> bool:
    """Auto-merge meta-fire branch to main after successful self-mod fire.

    Returns True if merge succeeded (or no commits to merge), False on failure.
    Note: after auto-merge, the orchestrator's loaded Python modules are unchanged
    in memory; new code on disk takes effect on next invocation.

    S7-CORE-4 [ORCH-1]: this lane is GATED. run_batch (the only production caller) runs
    run_pre_merge_gates on the worktree checkout first and passes the verdict as
    gate_outcome; anything but PASS is refused here and the branch preserved.
    gate_outcome=None means the caller made no gate claim (tests / manual use) and is
    honoured as-is — the production path always passes the verdict.

    QUEUE-RETIRE-1: batch_file is the brief this route came from. A REAL merge retires it
    before returning success (retire_batch_file — a no-op unless it is sitting in queue/).
    The `no commits to bring in` path deliberately does NOT retire: nothing merged there, so
    the trunk invariant has nothing to say and the scheduler's bookkeeping still owns it.
    """
    if gate_outcome is not None and gate_outcome != GateOutcome.PASS.value:
        log.error(
            f"⛔ Self-mod auto-merge REFUSED — pre-merge gate {gate_outcome}. "
            f"Branch preserved: {branch_name}. After review: cd {orch_dir} && git merge --ff-only {branch_name}"
        )
        return False
    try:
        r = subprocess.run(
            f"git -C {orch_dir} rev-list --count main..{branch_name}",
            shell=True, capture_output=True, text=True
        )
        count = int(r.stdout.strip()) if r.returncode == 0 else 0
    except (ValueError, Exception):
        count = 0

    if count == 0:
        log.info("Self-mod auto-merge: no commits to bring in; skipping")
        return True

    r = subprocess.run(
        f"git -C {orch_dir} merge --ff-only {branch_name}",
        shell=True, capture_output=True, text=True
    )
    if r.returncode == 0:
        log.info(f"✅ Self-mod auto-merge: brought {count} commits to main")
        _ledger("merge", batch=batch_file.name if batch_file is not None else None, branch=branch_name, lane="meta",
                commits=count, target="main", target_tip=_git_read(f"git -C {orch_dir} rev-parse main", orch_dir) or None)
        if batch_file is not None:
            retire_batch_file(batch_file)
        return True
    else:
        log.warning(
            f"⚠️  Self-mod auto-merge failed (non-ff). Branch preserved: {branch_name}. "
            f"Run: cd {orch_dir} && git merge --ff-only {branch_name}"
        )
        return False

# ═══════════════════════════════════════════════════════
# BUILD GATE (S6S47 P1 hardening — D-S6S46-B)
# Post-merge tsc + build. BLOCKING: failure → caller sets Status.FAILED,
# existing run_queue halt-on-fail (line ~1208) stops the queue.
# Root cause it addresses: no between-brief build gate → 30 TS errors
# accumulated silently across the Phase 2 autopilot (S6S46 cleanup 055aab6).
# ═══════════════════════════════════════════════════════
@dataclass
class BuildGateOutcome:
    passed: bool
    exit_code: int
    error: Optional[str] = None
    duration_s: float = 0.0
    output: str = ""  # [ORCH-1] combined stdout+stderr tail for F-20 classification (never logged whole)
    clock: Optional[ClockViolation] = None  # [GATE-CLOCK-1] the leg's clocks disagree; None = plausible
    stderr_head: Optional[str] = None  # [ORCH-LANE-1] O5: the command's stderr head; None = no exit observed


# ── GATE-CLOCK-1 · every gate leg reads three clocks (S7-CORE-16) ───────────────────────────
# L, the legs the orchestrator times — each judged exactly once, by _judge_leg, as it ends:
#   build          run_build_gate
#   sit-run        run_sit_post_merge, when the SIT gate runs in one invocation
#   sit-batch      _run_sit_batched, once per batch
#   sit-batch-related  the same, for a batch of a RELATED set ([ORCH-GATE-COST-1] D3) — its own history
#   sit-isolation  _sit_isolate, the alone re-runs after the refill pause (the pause is not measured)
#   unit-branch    run_unit_gate, the branch leg
#   unit-baseline  _unit_baseline_measure_or_reuse, only when MEASURED — a cache hit is not a leg;
#                  an implausible one is re-measured once, a second leg (BASELINE-TRUST-1); and
#                  full_gate's unit leg, the same suite in the same kind of detached worktree
#   unit-confirm   run_unit_gate, the isolation confirmation of newly-failing files
# The verdict clause is one rule in _classify_gate_failure; the predicate is canon_assert's.
def _leg_clocks() -> LegClocks:
    """[GATE-CLOCK-1] wall, monotonic and boot time, read together. boottime is None where
    CLOCK_BOOTTIME does not exist (non-Linux) — the suspend clause is then skipped, never guessed."""
    try:
        boot = time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError):
        boot = None
    return LegClocks(wall=time.time(), monotonic=time.monotonic(), boottime=boot)


def _gate_durations_load(archive: Path) -> dict:
    """{repo: {leg kind: [{"at", "d_wall", "d_monotonic"}, ...]}} from the store; {} when absent,
    unreadable or another version (the history then restarts — it never invents a sample)."""
    f = archive / GATE_DURATIONS_FILE
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text())
    except (OSError, ValueError):
        log.warning(f"⚠️  Gate duration history unreadable at {f} — treated as empty (it will be rewritten)")
        return {}
    repos = data.get("repos") if isinstance(data, dict) and data.get("version") == GATE_DURATIONS_VERSION else None
    return repos if isinstance(repos, dict) else {}


def _gate_files_bucket(files: Optional[int]) -> Optional[str]:
    """[ORCH-CLOCKGUARD-1] K3: the GATE_DURATIONS_BUCKETS label of a leg over `files` files; None = no file count."""
    if files is None:
        return None
    for lo, hi, label in GATE_DURATIONS_BUCKETS:
        if files >= lo and (hi is None or files <= hi):
            return label
    return None


def _gate_durations_in(sample: dict, bucket: Optional[str]) -> bool:
    """[ORCH-CLOCKGUARD-1] K3: whether a leg in `bucket` reads `sample` — its own bucket's samples and the kind's
    unbucketed ones; a leg with no bucket reads the whole kind."""
    return bucket is None or sample.get("files") in (None, bucket)


def _gate_durations_history(archive: Path, kind: str, files: Optional[int] = None) -> list:
    """The recorded plausible wall durations of (ACTIVE_REPO_NAME, kind), oldest first — [ORCH-CLOCKGUARD-1] K3:
    of a leg over `files` files, those of its bucket (_gate_durations_in)."""
    bucket = _gate_files_bucket(files)
    samples = ((_gate_durations_load(archive).get(ACTIVE_REPO_NAME) or {}).get(kind)) or []
    return [float(s["d_wall"]) for s in samples
            if isinstance(s, dict) and isinstance(s.get("d_wall"), (int, float)) and _gate_durations_in(s, bucket)]


def _gate_durations_record(archive: Path, kind: str, d_wall: float, d_mono: float, files: Optional[int] = None):
    """Append one PLAUSIBLE sample to (ACTIVE_REPO_NAME, kind), keeping the newest GATE_DURATIONS_KEEP.
    [ORCH-CLOCKGUARD-1] K3: a leg over `files` files stores its bucket as "files", and the cap is on what that
    bucket reads — another bucket's samples are kept; an unbucketed one ages out as the bucket fills."""
    repos = _gate_durations_load(archive)
    kinds = repos.get(ACTIVE_REPO_NAME)
    if not isinstance(kinds, dict):
        kinds = repos[ACTIVE_REPO_NAME] = {}
    bucket = _gate_files_bucket(files)
    samples = [s for s in (kinds.get(kind) or []) if isinstance(s, dict)]
    samples.append({"at": datetime.now().isoformat(), "d_wall": round(d_wall, 2), "d_monotonic": round(d_mono, 2),
                    **({} if bucket is None else {"files": bucket})})
    read = [i for i, s in enumerate(samples) if _gate_durations_in(s, bucket)]
    old = set(read[:-GATE_DURATIONS_KEEP])
    kinds[kind] = [s for i, s in enumerate(samples) if i not in old]
    try:
        archive.mkdir(parents=True, exist_ok=True)
        (archive / GATE_DURATIONS_FILE).write_text(
            json.dumps({"version": GATE_DURATIONS_VERSION, "repos": repos}, indent=2))
    except OSError as e:
        log.warning(f"⚠️  Gate duration history not written ({e}) — the outlier clause keeps its old history")


def _judge_leg(kind: str, clocks: Optional[tuple], archive: Path, *, red: bool,
               completed: bool = True, files: Optional[int] = None) -> Optional[ClockViolation]:
    """[GATE-CLOCK-1] P-CLOCK and P-SAY for ONE leg that ran: exactly one `🛡 clock-plausibility:`
    line, CLEAN, SLOW or IMPLAUSIBLE, green or red. The leg's wall duration joins the (repo, kind) history
    iff it is plausible and ran to completion (a timeout's duration is its budget, not a sample).
    `clocks` is (start, end) LegClocks; None ⇒ the leg was not measured now (a cache hit, a stub) —
    not engaged, no line. Returns the violation, or None when plausible.
    [ORCH-CLOCKGUARD-1] K1: SLOW (clock_slow_note) is a plausible leg on agreeing measured clocks that is
    clause 3's outlier — said, recorded, and None: the verdict is what the leg measured. K3: `files` is how
    many files the leg ran when it was handed a list; its history is that bucket's (_gate_files_bucket)."""
    if clocks is None:
        return None
    start, end = clocks
    history = _gate_durations_history(archive, kind, files)
    found = check_clock_plausibility(kind, start, end, history)
    d_boot = ("n/a (no CLOCK_BOOTTIME)" if start.boottime is None or end.boottime is None
              else f"{end.boottime - start.boottime:.1f}s")
    bucket = _gate_files_bucket(files)
    of = "" if bucket is None else f"bucket: {bucket} file{'' if bucket == '1' else 's'}"
    hist = (f"outlier clause against the median of {len(history)} plausible samples{f' ({of})' if of else ''}"
            if len(history) >= CLOCK_HISTORY_MIN else
            f"outlier clause dormant ({len(history)} < {CLOCK_HISTORY_MIN} plausible samples{f'; {of}' if of else ''})")
    if found:
        v = found[0]
        what = "red: not a product verdict" if red else "green: stays green"
        log.warning(f"🛡 clock-plausibility: IMPLAUSIBLE — {v}; Δboottime {d_boot}; {hist} "
                    f"[{what}; not recorded]")
        return v
    d_wall, d_mono = end.wall - start.wall, end.monotonic - start.monotonic
    slow = clock_slow_note(kind, start, end, history)
    if slow:
        log.info(f"🛡 clock-plausibility: SLOW — {slow} (Δmonotonic {d_mono:.1f}s, Δboottime {d_boot}); {hist} "
                 f"[{'red' if red else 'green'}: the verdict is what the leg measured]")
    else:
        log.info(f"🛡 clock-plausibility: CLEAN — {kind} Δwall {d_wall:.1f}s, Δmonotonic {d_mono:.1f}s, "
                 f"Δboottime {d_boot}; {hist}")
    if completed:
        _gate_durations_record(archive, kind, d_wall, d_mono, files)
    return None


# [ORCH-GATE-LEG-TREE-KILL-1] (Kanban 880; SCA-ORCH-GATE-TIMEOUT-ORPHANS-1): subprocess.run's timeout kills only the shell
# it started; the shell's children (npm exec -> node tsc, vitest and its workers) are reparented and keep running — route
# 853's build leg (2026-11-22 07:12:06, its 1200 s budget) left `tsc --noEmit` and the SIT listing running at ~220 % CPU
# into its own recheck, in the daemon's process group. A gate command now runs in its own session (its own process
# group); on its timeout — or any other error while it runs — the whole group gets SIGTERM, then SIGKILL after
# GATE_TREE_KILL_GRACE_S, and the same TimeoutExpired is raised as before (callers unchanged). A subprocess.run that a
# test has replaced stands for the whole call and is called exactly as before.
GATE_TREE_KILL_GRACE_S = 3
_STDLIB_RUN = subprocess.run


def _kill_tree(proc: "subprocess.Popen") -> None:
    """SIGTERM, then SIGKILL, to the process group `proc` leads (start_new_session: its pgid is its pid)."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        if sig == signal.SIGTERM:
            try:
                proc.wait(timeout=GATE_TREE_KILL_GRACE_S)
            except subprocess.TimeoutExpired:
                pass
            time.sleep(0.2)  # members other than the leader: the SIGKILL below reaches any still alive


def _run_tree(cmd, **kwargs) -> subprocess.CompletedProcess:
    """subprocess.run(cmd, **kwargs) for a gate command, its timeout ending the command's whole process tree."""
    if subprocess.run is not _STDLIB_RUN:
        return subprocess.run(cmd, **kwargs)
    timeout = kwargs.pop("timeout", None)
    given = kwargs.pop("input", None)
    check = kwargs.pop("check", False)
    if kwargs.pop("capture_output", False):
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
    if given is not None:
        kwargs["stdin"] = subprocess.PIPE
    with subprocess.Popen(cmd, start_new_session=True, **kwargs) as proc:
        try:
            out, err = proc.communicate(given, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            _kill_tree(proc)
            try:
                out, err = proc.communicate(timeout=GATE_TREE_KILL_GRACE_S)
            except subprocess.TimeoutExpired:
                out, err = exc.output, exc.stderr  # a process that left the group still holds a pipe
            raise subprocess.TimeoutExpired(proc.args, timeout, output=out, stderr=err) from None
        except BaseException:
            _kill_tree(proc)
            raise
    done = subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
    if check:
        done.check_returncode()
    return done


def _run_leg(kind: str, archive: Path, cmd: str, *, files: Optional[int] = None, **kwargs) -> tuple:
    """[GATE-CLOCK-1] subprocess.run(cmd, **kwargs) as one timed leg of `kind`: returns
    (CompletedProcess, ClockViolation | None). A leg that raises — its timeout included — is judged
    as incomplete and red, the verdict is attached to the exception as `gate_clock`, and the
    exception propagates to the caller's own handler. `files`: _judge_leg's (ORCH-CLOCKGUARD-1 K3)."""
    c0 = _leg_clocks()
    try:
        r = _run_tree(cmd, **kwargs)  # [ORCH-GATE-LEG-TREE-KILL-1]: a timeout ends the leg's whole process tree
    except Exception as e:
        e.gate_clock = _judge_leg(kind, (c0, _leg_clocks()), archive, red=True, completed=False, files=files)
        raise
    return r, _judge_leg(kind, (c0, _leg_clocks()), archive, red=r.returncode != 0, files=files)


def _gate_env_file(repo_path: Path) -> tuple[Optional[str], Optional[Path]]:
    """(declared env_file name or None, its Path under repo_path or None) per PRE_MERGE_GATES."""
    policy = PRE_MERGE_GATES.get(ACTIVE_REPO_NAME) or {}
    name = policy.get("env_file")
    return name, (repo_path / name if name else None)


def _gate_shell_cmd(cmd: str, repo_path: Path) -> str:
    """Prefix a gate command with dotenv sourcing (GATE_ENV_SOURCE) when the repo policy
    declares an env_file and it exists. cwd is repo_path, so `. ./.env` resolves to the gated
    repo root. A declared-but-missing env_file is caught before any gate runs
    (run_pre_merge_gates), so the sourcing line can never abort the run silently.
    Secrets-silent: no set -x, no echo; values are never read by the orchestrator.

    [ORCH-9]: the BUILD and SIT gates only. The unit suite is deliberately NOT run through
    this — see _run_unit_suite for the measurement that settled it."""
    name, path = _gate_env_file(repo_path)
    if name and path.is_file():
        return f"{GATE_ENV_SOURCE.format(env_file=name)}; {cmd}"
    return cmd


def run_build_gate(repo_path: Path) -> BuildGateOutcome:
    """Run tsc --noEmit && npm run build on the route branch, BEFORE merge ([ORCH-1]). BLOCKING gate.

    Returns BuildGateOutcome; caller promotes a fail to Status.FAILED.
    Disable via DISABLE_BUILD_GATE env (emergency bypass only).
    """
    if not BUILD_GATE_ENABLED:
        log.info("⏭️  Build gate disabled (DISABLE_BUILD_GATE)")
        return BuildGateOutcome(passed=True, exit_code=0, error="disabled")

    # Per-repo build gate: repos.yaml may declare `build_gate_cmd` (e.g. "pytest -q"
    # for Python repos). Falls back to the global TS default, preserving every TS repo.
    gate_cmd = ACTIVE_REPO_CONFIG.get("build_gate_cmd", BUILD_GATE_CMD)
    log.info(f"🔧 Running build gate [{ACTIVE_REPO_NAME or 'default'}]: {gate_cmd}")
    started = time.time()
    budget = _unit_repo_timeout(BUILD_GATE_TIMEOUT_KEY, BUILD_GATE_TIMEOUT)
    # [GATE-PHASE-MACHINE-CLEAR-1] L-718: say it while the build is still running when it passes 80% of its budget,
    # and after it, when it took more than 80% — so a budget that is getting tight is seen before a timeout
    early = threading.Timer(budget * BUILD_GATE_WARN_FRACTION, lambda: log.warning(
        f"⚠️  BUILD GATE at {BUILD_GATE_WARN_FRACTION:.0%} of its {budget}s budget ({budget * BUILD_GATE_WARN_FRACTION:.0f}s) "
        f"and still running — {_machine_note()}"))
    early.daemon = True
    early.start()
    try:
        r, clock = _run_leg(
            "build", SIT_ARCHIVE_DIR,
            _gate_shell_cmd(gate_cmd, repo_path), shell=True, capture_output=True, text=True,
            cwd=str(repo_path), timeout=budget
        )
        duration = time.time() - started
        if duration > budget * BUILD_GATE_WARN_FRACTION:
            log.warning(f"⚠️  BUILD GATE took {duration:.1f}s = {duration / budget:.0%} of its {budget}s budget "
                        f"(over {BUILD_GATE_WARN_FRACTION:.0%}; L-718) — {_machine_note()}")
        passed = r.returncode == 0
        if passed:
            log.info(f"✅ BUILD GATE PASSED ({duration:.1f}s)")
            return BuildGateOutcome(passed=True, exit_code=0, duration_s=duration, clock=clock)
        log.error(f"❌ BUILD GATE FAILED (exit {r.returncode}, {duration:.1f}s) — BLOCKING, queue will halt")
        tail = (r.stdout or "")[-800:] + "\n" + (r.stderr or "")[-800:]
        log.error(f"   {tail.strip()[-1000:]}")
        return BuildGateOutcome(passed=False, exit_code=r.returncode,
                                error=tail.strip()[-1000:], duration_s=duration,
                                output=((r.stdout or "") + "\n" + (r.stderr or ""))[-20000:], clock=clock,
                                stderr_head=(r.stderr or "")[:GATE_STDERR_HEAD_CHARS])
    except subprocess.TimeoutExpired as e:
        duration = time.time() - started
        log.error(f"❌ BUILD GATE TIMEOUT after {duration:.1f}s — BLOCKING")
        return BuildGateOutcome(passed=False, exit_code=-1, error="timeout", duration_s=duration,
                                clock=getattr(e, "gate_clock", None))
    except Exception as e:
        duration = time.time() - started
        log.error(f"❌ BUILD GATE ERROR: {e} — BLOCKING")
        return BuildGateOutcome(passed=False, exit_code=-1, error=str(e), duration_s=duration, output=str(e),
                                clock=getattr(e, "gate_clock", None))
    finally:
        early.cancel()
        early.join(timeout=2)


# ═══════════════════════════════════════════════════════
# SIT POST-MERGE INTEGRATION (A58a — advisory v1)
# ═══════════════════════════════════════════════════════
@dataclass
class SitIsolation:
    """[GATE-SIT-2] The evidence of the isolation leg: each file that failed in its batch,
    re-run ALONE after the refill pause. A measurement, not a retry — the verdict is decided
    from it by _classify_gate_failure rule 3, never here."""
    contaminated: tuple = ()   # failed in the batch, PASSED alone
    confirmed: tuple = ()      # failed alone too
    neighbours: dict = field(default_factory=dict)  # file -> the other files of its batch, listing order
    batch_of: dict = field(default_factory=dict)    # file -> 1-based batch index
    duration_s: float = 0.0
    pause_s: int = 0
    error: Optional[str] = None    # "isolation-unmeasurable" ⇒ fail closed (BLOCKED(environment))
    detail: Optional[str] = None
    skipped: Optional[str] = None  # why isolation was owed-shaped but not attempted (the cap)
    batches: Optional[int] = None  # how many batches the gate ran, for `batch 2/3`
    alone: dict = field(default_factory=dict)       # file -> `3/3` tests passed alone
    at_base: str = ""              # [SIT-RED-AT-BASE-1] _sit_red_at_base's words about the confirmed files
    clock: Optional[ClockViolation] = None          # [GATE-CLOCK-1] the leg's clocks disagree

    def where(self, f: str) -> str:
        """`batch 2/3, neighbours: a, b` — the evidence the harness fix needs."""
        nb = ", ".join(self.neighbours.get(f, ())) or "none"
        return f"batch {self.batch_of.get(f, '?')}/{self.batches or '?'}, neighbours: {nb}"

    def as_log(self) -> dict:
        return {"contaminated": list(self.contaminated), "confirmed": list(self.confirmed),
                "neighbours": {k: list(v) for k, v in self.neighbours.items()},
                "batch_of": dict(self.batch_of), "error": self.error, "detail": self.detail,
                "skipped": self.skipped, "duration_s": round(self.duration_s, 2)}


@dataclass
class SitOutcome:
    passed: bool
    exit_code: int
    report_path: Optional[str] = None
    error: Optional[str] = None
    duration_s: float = 0.0
    output: str = ""  # [ORCH-1] combined stdout+stderr tail for F-20 classification (never logged whole)
    # [ORCH-2] what the gate collected, parsed from the vitest summary already in its output.
    # None = summary not parsed. NEVER 0 for "unknown" — 0 is a real, blocking, empty collection.
    test_files_total: Optional[int] = None
    test_files_passed: Optional[int] = None
    tests_total: Optional[int] = None
    tests_passed: Optional[int] = None
    # [ORCH-11] the tally the verdict turns on. None = the summary did not state it and the
    # named tallies did not reconcile (UNKNOWN, never 0 — §2.4); 0 = the runner's own line says
    # every executed assertion passed.
    tests_failed: Optional[int] = None
    tests_skipped: Optional[int] = None
    # [SIT-RATE-1] how many gate invocations produced these counts; None = one unbatched run.
    batches: Optional[int] = None
    detail: Optional[str] = None  # the sentence behind a machinery `error` (never a secret)
    # [GATE-SIT-2] the isolation leg's evidence; None = the leg was not owed (or not batched).
    isolation: Optional[SitIsolation] = None
    # [GATE-CLOCK-1] the first implausible leg of this gate (run, batch or isolation); None = all plausible.
    clock: Optional[ClockViolation] = None
    # [ORCH-GATE-COST-1] D3: which files the per-merge leg ran — "related 2/113" or "full 113" — named in the
    # verdict line as `sit[related 2/113 files]`; None when no selection was asked (a direct call, full-gate).
    scope: Optional[str] = None
    # D3: the sentence of a leg declared not applicable (no SIT file relates to the diff); nothing ran.
    not_applicable: Optional[str] = None
    # [ORCH-SIT-ENUM-PARALLEL-1] 1a: how the enumeration was had — "beside the build, 12.3s saved" or "serial — <why
    # the worker's result was not used>"; None when no worker was started (today's serial path, said nowhere).
    enumeration: Optional[str] = None

    @property
    def files_failed(self) -> Optional[int]:
        """Files that did not finish green — down at setup or carrying a failed test."""
        if self.test_files_total is None or self.test_files_passed is None:
            return None
        return self.test_files_total - self.test_files_passed

    @property
    def collection(self) -> Optional[str]:
        """`7 files/18 tests, 6.6s` for FINAL STATUS / batch summary; None when nothing parsed.
        [SIT-RATE-1] `19 files/60 tests in 2 batches, 110.2s` when the gate ran batched.
        [ORCH-GATE-COST-1] D3: `sit[related 2/113 files] 2 files/5 tests in 1 batches, 21.0s` when the per-merge
        leg selected its files, and the not-applicable sentence when it ran none.
        [ORCH-SIT-ENUM-PARALLEL-1] ` | enumeration: beside the build, 12.3s saved` (or `serial — why`) at the end."""
        if self.enumeration:
            s = replace(self, enumeration=None).collection
            return f"{s} | enumeration: {self.enumeration}" if s else f"enumeration: {self.enumeration}"
        if self.not_applicable:
            return self.not_applicable
        mode = f"sit[{self.scope} files]" if self.scope else None
        if self.test_files_total is None and self.tests_total is None:
            return mode
        if mode:
            return f"{mode} {replace(self, scope=None).collection}"
        f = "?" if self.test_files_total is None else self.test_files_total
        t = "?" if self.tests_total is None else self.tests_total
        b = f" in {self.batches} batches" if self.batches else ""
        s = f"{f} files/{t} tests{b}, {self.duration_s:.1f}s"
        iso = self.isolation
        if iso is not None and iso.contaminated:
            # [GATE-SIT-2] named on every path, the way UnitGateOutcome names its flakes
            s += " | contaminated, passed alone (not blocking): " + \
                 "; ".join(f"{c} ({iso.where(c)})" for c in iso.contaminated)
        if iso is not None and iso.confirmed:
            s += f" | confirmed failing alone: {', '.join(iso.confirmed)}"
        return s


# [ORCH-2] vitest summary as the SIT gate prints it (captured 2026-09-11 from clinical-mp, tests/fixtures/):
#      Test Files  7 passed (7)
#           Tests  18 passed (18)
# Mixed shape: `Test Files  2 failed | 5 passed (7)`. Tolerant of ANSI colour and leading space.
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_VITEST_SUMMARY_RE = {
    "test_files": re.compile(r"^\s*Test Files\s+(.+?)\s*$", re.MULTILINE),
    "tests": re.compile(r"^\s*Tests\s+(.+?)\s*$", re.MULTILINE),
}
_VITEST_TOTAL_RE = re.compile(r"\((\d+)\)\s*$")
_VITEST_PASSED_RE = re.compile(r"(\d+) passed\b")
_VITEST_NO_FILES_RE = re.compile(r"^\s*No test files found", re.MULTILINE)
# S7-CORE-9 [ORCH-8]: vitest's `Tests` line carries FOUR named tallies, not two —
#      Tests  9 failed | 7267 passed | 8 skipped | 4 todo (7288)
# `total - passed` reads 21 there, not 9. Skipped and todo are not failures; on clinical-mp
# that was a constant +12 on every unit-gate number since [ORCH-3] shipped. Parse the count
# vitest itself states, in the same style as the two segments above.
_VITEST_FAILED_RE = re.compile(r"(\d+) failed\b")
_VITEST_SKIPPED_RE = re.compile(r"(\d+) skipped\b")
_VITEST_TODO_RE = re.compile(r"(\d+) todo\b")
# S7-CORE-15 [ORCH-TALLY-1]: and a FIFTH — a `test.fails(...)` that failed as expected, which
# vitest (4.1.4, getStateString) prints between `passed` and `skipped` and EXCLUDES from
# `passed`. `failed\b` never matches `1 expected fail`, so it was silently dropped.
_VITEST_EXPECTED_FAIL_RE = re.compile(r"(\d+) expected fail\b")
_VITEST_TALLY_RES = {"failed": _VITEST_FAILED_RE, "expected_fail": _VITEST_EXPECTED_FAIL_RE,
                     "skipped": _VITEST_SKIPPED_RE, "todo": _VITEST_TODO_RE}


def _parse_vitest_summary(raw: str) -> dict:
    """[ORCH-2] The four collection counts from the vitest summary already in `raw`. Parse,
    never re-run. Absent / unrecognised ⇒ None, NEVER 0: a fabricated 0 would trip the
    zero-collection block and turn a reporting gap into a false BLOCKED."""
    out = {"test_files_total": None, "test_files_passed": None, "tests_total": None, "tests_passed": None}
    text = _ANSI_RE.sub("", raw or "")
    for key, rx in _VITEST_SUMMARY_RE.items():
        for m in rx.finditer(text):  # last match wins — the summary block is at the end
            t = _VITEST_TOTAL_RE.search(m.group(1))
            if not t:
                continue
            p = _VITEST_PASSED_RE.search(m.group(1))
            out[f"{key}_total"] = int(t.group(1))
            out[f"{key}_passed"] = int(p.group(1)) if p else 0  # line parsed; no "passed" segment ⇒ none passed
    if out["test_files_total"] is None and _VITEST_NO_FILES_RE.search(text):
        # vitest's explicit empty run ("No test files found, exiting with code 0" under passWithNoTests)
        out.update(test_files_total=0, test_files_passed=0, tests_total=0, tests_passed=0)
    return out


def _parse_vitest_tallies(raw: str) -> dict:
    """[ORCH-8] The NAMED tallies on vitest's `Tests` line: failed / expected fail / skipped /
    todo ([ORCH-TALLY-1] added the second).

    Kept separate from _parse_vitest_summary so [ORCH-2]'s four-key contract — which the SIT
    gate and its tests depend on — is untouched. A segment the summary does not carry is
    None, not 0: `Tests  7288 passed (7288)` states nothing about failures, and the caller
    (not this parser) decides what to make of that absence (§2.4)."""
    out = {"failed": None, "expected_fail": None, "skipped": None, "todo": None}
    text = _ANSI_RE.sub("", raw or "")
    for m in _VITEST_SUMMARY_RE["tests"].finditer(text):  # last match wins, as above
        seg = m.group(1)
        if not _VITEST_TOTAL_RE.search(seg):
            continue
        for key, rx in _VITEST_TALLY_RES.items():
            hit = rx.search(seg)
            out[key] = int(hit.group(1)) if hit else None
    return out


def _describe_collection(c: dict) -> str:
    """Run-log wording: `collected 7 test files / 18 tests` or `collection unknown (summary not parsed)`."""
    if c["test_files_total"] is None and c["tests_total"] is None:
        return "collection unknown (summary not parsed)"
    f = "?" if c["test_files_total"] is None else c["test_files_total"]
    t = "?" if c["tests_total"] is None else c["tests_total"]
    s = f"collected {f} test files / {t} tests"
    if c["tests_passed"] is not None and c["tests_passed"] != c["tests_total"]:
        s += f" ({c['tests_passed']} passed)"
    return s


def _sit_tests_failed(counts: dict, tallies: dict) -> Optional[int]:
    """[ORCH-11] The failed-assertion count the vitest summary STATES. `Tests 51 passed | 9
    skipped (60)` carries no `failed` segment; it is read as 0 only when the tallies it does
    carry reconcile against its own total (51 + 9 = 60). Anything else is None — unknown is
    not zero (§2.4), and unknown never earns an environment verdict."""
    if tallies.get("failed") is not None:
        return tallies["failed"]
    total, passed = counts.get("tests_total"), counts.get("tests_passed")
    if total is None or passed is None:
        return None
    if passed + (tallies.get("skipped") or 0) + (tallies.get("todo") or 0) == total:
        return 0
    return None


@dataclass
class SitPlan:
    """[SIT-RATE-1] What the suite enumerates, before anything runs. `files` in listing order;
    `tests_expected` None when the list command printed files only."""
    files: list = field(default_factory=list)
    tests_expected: Optional[int] = None
    batch_files: int = SIT_BATCH_FILES
    pause_s: int = SIT_BATCH_PAUSE_S
    timeout_s: int = SIT_TIMEOUT           # [SIT-BATCH-BUDGET-1] one batch's budget
    error: Optional[str] = None
    detail: Optional[str] = None
    tests_per_file: dict = field(default_factory=dict)   # [ORCH-GATE-COST-1] D3: a related set's expected tests
    alone: tuple = ()                      # [NIGHTLY-SIT-ISOLATE-MEMBER-BFF-1] files run in a batch of their own

    @property
    def batches(self) -> list:
        n = max(1, self.batch_files)
        # [NIGHTLY-SIT-ISOLATE-MEMBER-BFF-1] each `alone` file the plan holds is a batch of one, first; the rest as before
        solo = [[f] for f in self.files if f in self.alone]
        rest = [f for f in self.files if f not in self.alone]
        return solo + [rest[i:i + n] for i in range(0, len(rest), n)]


def _sit_batch_alone() -> tuple:
    """[NIGHTLY-SIT-ISOLATE-MEMBER-BFF-1] the repo's `sit_batch_alone` files, () when absent, off or malformed (one
    warning: nothing moves)."""
    if os.environ.get(SIT_BATCH_ALONE_ENV, "").strip().lower() == "off":
        return ()
    raw = ACTIVE_REPO_CONFIG.get(SIT_BATCH_ALONE_KEY)
    if raw is None:
        return ()
    if not (isinstance(raw, list) and all(isinstance(f, str) and f.strip() for f in raw)):
        log.warning(f"⚠️  SIT gate: repos.yaml {SIT_BATCH_ALONE_KEY} is not a list of SIT file paths "
                    f"(got {str(raw)[:120]!r}) — ignored; the batches are as before")
        return ()
    return tuple(f.strip() for f in raw)


_LISTING_PROJECT_RE = re.compile(r"^\[[^\]\s]+\] ")


def _strip_listing_project(line: str) -> tuple:
    """[ORCH-UNIT-LISTING-PREFIX-1] (line, stripped): a vitest workspace prints each listing line as
    `[project] file > test` — the leading `[project] ` is removed, nothing else."""
    out = _LISTING_PROJECT_RE.sub("", line, count=1)
    return out, out != line


def _parse_sit_listing(text: str) -> tuple:
    """([file, ...] in listing order, {file: tests listed}) from a list command's stdout — `file > test` per
    line, or `file` alone (files only), either behind a workspace's `[project] `. Banners and blank lines are never
    a path."""
    files, per_file, prefixed = [], {}, 0
    for line in _ANSI_RE.sub("", text or "").splitlines():
        line, stripped = _strip_listing_project(line.strip())
        prefixed += stripped
        if not line or " " in line.split(" > ", 1)[0]:
            continue  # banners / blank lines are never a path
        f = line.split(" > ", 1)[0]
        if f not in files:
            files.append(f)
            per_file[f] = 0
        if " > " in line:
            per_file[f] += 1
    if prefixed:
        log.debug(f"listing: {prefixed} workspace-prefixed line(s) read past their `[project] `")
    return files, per_file


def _sit_plan(repo_path: Path, files_only: bool = False) -> Optional[SitPlan]:
    """[SIT-RATE-1] None ⇒ batching is not configured for this repo (no `sit_list_cmd`) and
    the gate runs exactly as before, in one invocation. Otherwise enumerate the suite with the
    repo's own list command so the batches are cut from the same file set the runner would
    collect — no glob is duplicated here. A list that fails or enumerates nothing is an
    environment error (`sit-list-failed`): the gate would otherwise run unbatched into the
    very rate limit this exists to avoid.

    [ORCH-LEAN-GATE-1] `files_only`: the file list alone (`--filesOnly`, nothing collected, seconds instead of minutes)
    — for the brief's GATE PRE-LIST, which needs names, not batches."""
    list_cmd = (ACTIVE_REPO_CONFIG.get(SIT_LIST_CMD_KEY) or "").strip()
    if not list_cmd:
        return None
    if files_only:
        list_cmd += " --filesOnly"
    plan = SitPlan(batch_files=_unit_repo_timeout(SIT_BATCH_FILES_KEY, SIT_BATCH_FILES),
                   timeout_s=_unit_repo_timeout(SIT_BATCH_TIMEOUT_KEY, SIT_TIMEOUT))
    raw_pause = ACTIVE_REPO_CONFIG.get(SIT_BATCH_PAUSE_KEY)
    try:  # 0 is a legitimate pause (none); a non-integer is not
        plan.pause_s = SIT_BATCH_PAUSE_S if raw_pause in (None, "") else max(0, int(raw_pause))
    except (TypeError, ValueError):
        log.warning(f"⚠️  SIT gate: repos.yaml {SIT_BATCH_PAUSE_KEY}={raw_pause!r} is not an integer — using {SIT_BATCH_PAUSE_S}s")
    try:
        r = _run_tree(_gate_shell_cmd(list_cmd, repo_path), shell=True, capture_output=True,
                      text=True, cwd=str(repo_path), timeout=SIT_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError) as e:
        plan.error, plan.detail = "sit-list-failed", f"{list_cmd!r}: {type(e).__name__}"
        return plan
    files, per_file = _parse_sit_listing(r.stdout)
    tests = sum(per_file.values())
    if r.returncode != 0 or not files:
        plan.error = "sit-list-failed"
        plan.detail = (f"{list_cmd!r} exit {r.returncode}, {len(files)} files enumerated: "
                       f"{((r.stderr or r.stdout or '').strip()[-300:]) or 'no output'}")
        return plan
    plan.files, plan.tests_expected, plan.tests_per_file = files, (tests or None), per_file
    plan.alone = _sit_batch_alone()                                       # [NIGHTLY-SIT-ISOLATE-MEMBER-BFF-1]
    solo = [f for f in files if f in plan.alone]
    if solo:
        log.info(f"🧪 SIT plan: {', '.join(solo)} — a batch of its own ({SIT_BATCH_ALONE_KEY})")
    return plan


def _sit_config_file(list_cmd: str) -> Optional[str]:
    """The `--config`/`-c` file a list command names, or None. vitest's own force-rerun triggers name only
    vitest.config.* / vite.config.* / package.json, so a diff to a differently named SIT config relates no file
    — and changes every one."""
    try:
        toks = shlex.split(list_cmd)
    except ValueError:
        return None
    for i, t in enumerate(toks):
        if t in ("--config", "-c") and i + 1 < len(toks):
            return toks[i + 1]
        if t.startswith("--config="):
            return t.split("=", 1)[1]
    return None


# [SIT-DATA-MAP-1] (L-744 / D-S7CORE77-16; George 2026-12-09 19:18 ET "Yes to P1–P5"): SIT files the
# one-hop rule (a) cannot relate — they read the cadence table, a baseline template or its seed through src/ modules,
# not server/ — so 1306r and 1287r gated "sit: no SIT file relates" and the 12-09 nightly found 3 NEW FAILURES.
# repos.yaml `sit_related_extra`: the shape of `unit_related_extra` ({when: [globs], add: [SIT files], when_named_in:
# <doc>}); a diff path matching a `when` glob (or named in the doc) adds the `add` files the suite enumerates.
SIT_RELATED_EXTRA_KEY = "sit_related_extra"


def _sit_related_extra(repo_path: Path, changed: set, suite: set, chosen: set) -> tuple:
    """(the SIT files the declared rules add for `changed`, `; + N declared (sit_related_extra: …)` or ""). A malformed
    entry is one warning and adds nothing; a named file the suite does not enumerate is said and skipped."""
    raw = ACTIVE_REPO_CONFIG.get(SIT_RELATED_EXTRA_KEY)
    if raw is None:
        return set(), ""
    ok = isinstance(raw, list) and all(
        isinstance(r, dict) and set(r) <= {"when", "add", "when_named_in"}
        and isinstance(r.get("add"), list) and r["add"] and all(isinstance(a, str) and a.strip() for a in r["add"])
        and isinstance(r.get("when", []), list) and all(isinstance(w, str) and w.strip() for w in r.get("when", []))
        and (r.get("when") or isinstance(r.get("when_named_in"), str))
        and (r.get("when_named_in") is None or (isinstance(r["when_named_in"], str) and r["when_named_in"].strip()))
        for r in raw)
    if not ok:
        log.warning(f"⚠️  SIT gate: repos.yaml {SIT_RELATED_EXTRA_KEY} is malformed (a list of {{when: [globs], add: "
                    f"[SIT files], when_named_in: <doc>}} expected; got {str(raw)[:120]!r}) — ignored; the related set "
                    f"is as before")
        return set(), ""
    try:
        added, said = set(), []
        for r in raw:
            globs = [str(w).strip() for w in r.get("when") or ()]
            hit = sorted(p for p in changed if any(_unit_trigger_hit(p, g) for g in globs))
            doc = (r.get("when_named_in") or "").strip()
            if doc and not hit:
                named = _unit_named_in(repo_path, doc)
                hit = sorted(p for p in changed if p in named)
            if not hit:
                continue
            adds = [_norm_test_path(a) for a in r["add"]]
            unknown = [a for a in adds if a not in suite]
            if unknown:
                log.warning(f"⚠️  SIT gate: {SIT_RELATED_EXTRA_KEY} names file(s) the suite does not enumerate — "
                            f"skipped: {', '.join(unknown)}")
            new = [a for a in adds if a in suite and a not in chosen and a not in added]
            added |= set(new)
            rule = (", ".join(globs) or "-") + (f" or named in {doc}" if doc else "") + " → " + ", ".join(adds)
            said.append(f"+ {len(new)} declared ({SIT_RELATED_EXTRA_KEY}: {rule}; touched {hit[0]}"
                        + (f" +{len(hit) - 1} more" if len(hit) > 1 else "") + ")")
        return added, "".join(f"; {s}" for s in said)
    except Exception as e:   # a declared extra never breaks the gate: the set as before
        log.warning(f"⚠️  SIT gate: {SIT_RELATED_EXTRA_KEY} not applied ({type(e).__name__}: {e}) — the related "
                    f"set is as before")
        return set(), ""


def _sit_related_files(repo_path: Path, plan: SitPlan, diff: "BranchDiff") -> tuple:
    """[ORCH-LEAN-GATE-1] (files, how) — the related set, in the suite's listing order — or (None, why) when the
    diff is unknown, which means the FULL suite. An empty list is "no SIT file relates".

    (a) the SIT files that DIRECTLY import a changed file under SIT_DIRECT_ROOTS (`server/`) — one hop
        (_direct_importers), never vitest's transitive `--changed` graph.
    (b) the SIT files the branch's diff itself adds or changes.
    (c) sit_core_files from repos.yaml — a name the suite does not enumerate is said and skipped.
    (d) [SIT-DATA-MAP-1] sit_related_extra from repos.yaml — the declared map; said only when a rule applies.
    (e) [GATE-RELATED-LINKS-1] related_helper_links — SIT files sharing a mock / fixture helper with the change.
    (f) [GATE-RELATED-LINKS-1] sit_member_policy_links — the member-token SITs for a member AccessPolicy change.
    (g) [MEMBER-SIT-SWEEP-GATE-1] sit_member_read_links — every member-token SIT for a member read-path change;
        [MEMBER-SWEEP-USED-CODE-1] of a file the read proxy only imports: when code it uses changed or it cannot be told.
    (h) [GATE-NAMED-TESTS-1] the SIT files the route's own brief names under `## GATE TESTS`.
    A diff that changes the SIT config named by `--config` is said; the nightly full gate runs the whole suite on it."""
    if diff is None or diff.paths is None or not diff.base:
        return None, f"the branch's diff is unknown ({diff.error if diff else 'not computed'})"
    list_cmd = (ACTIVE_REPO_CONFIG.get(SIT_LIST_CMD_KEY) or "").strip()
    changed = {_norm_test_path(p) for p in diff.paths}
    config = _sit_config_file(list_cmd)
    cfg_said = (f"; the diff changes the SIT config {config} — the nightly full gate runs the whole suite on it"
                if config and _norm_test_path(config) in changed else "")
    suite = set(plan.files)
    affected = [f for f in plan.files if f in _direct_importers(repo_path, plan.files, changed, SIT_DIRECT_ROOTS)]
    touched = [f for f in plan.files if f in changed]
    core_cfg = ACTIVE_REPO_CONFIG.get(SIT_CORE_FILES_KEY) or []
    core_cfg = [core_cfg] if isinstance(core_cfg, str) else list(core_cfg)
    core = [_norm_test_path(str(f)) for f in core_cfg]
    unknown = [f for f in core if f not in suite]
    if unknown:
        log.warning(f"⚠️  SIT gate: {SIT_CORE_FILES_KEY} names file(s) the suite does not enumerate — "
                    f"skipped: {', '.join(unknown)}")
    chosen = set(affected) | set(touched) | {f for f in core if f in suite}
    extra, extra_said = _sit_related_extra(repo_path, changed, suite, chosen)   # (d) [SIT-DATA-MAP-1]
    chosen |= extra
    links, links_said = _helper_links(repo_path, plan.files, suite, changed, chosen, "SIT", "; ")   # (e)
    chosen |= links
    policy, policy_said = _sit_policy_links(repo_path, plan.files, changed, chosen)   # (f) [GATE-RELATED-LINKS-1]
    chosen |= policy
    reads, reads_said = _sit_member_read_links(repo_path, plan.files, changed, chosen, diff.base)   # (g) [MEMBER-SIT-SWEEP-GATE-1]
    chosen |= reads
    named, named_said = _gate_named_tests(repo_path, changed, suite, chosen, "SIT")   # (h) [GATE-NAMED-TESTS-1]
    chosen |= named
    files = [f for f in plan.files if f in chosen]
    return files, (f"{len(affected)} directly import a changed {'/'.join(SIT_DIRECT_ROOTS)} file (one hop), "
                   f"{len(touched)} changed by the branch, "
                   f"{len([f for f in core if f in suite])} core ({SIT_CORE_FILES_KEY})" + extra_said + links_said + policy_said + reads_said
                   + named_said + cfg_said)


# ── [ORCH-SIT-ENUM-PARALLEL-1] 1a · the SIT enumeration beside the build (D-S7CORE33-36 fix #4) ──────────────────
# `_sit_plan` + `_sit_related_files` read the tree and nothing the build writes, yet ran only after the build
# returned (31 min/day on clinical-mp). A worker runs the same two calls on the same diff while the build runs; the
# SIT leg takes its result only if the tree it saw is still the tree, else enumerates serially as before and says why.
SIT_ENUM_PARALLEL_VAR = "ORCH_SIT_ENUM_PARALLEL"   # `off` ⇒ the serial enumeration after the build, as before


def _sit_tree_state(repo_path: Path) -> Optional[str]:
    """HEAD plus `git status` (untracked included): what the repo's `sit_list_cmd` reads with `--changed`. None
    when git cannot say."""
    try:
        h = subprocess.run(["git", "-C", str(repo_path), "rev-parse", "HEAD"], capture_output=True, text=True,
                           timeout=60)
        st = subprocess.run(["git", "-C", str(repo_path), "--no-optional-locks", "status", "--porcelain",
                             "--untracked-files=all", "-z"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if h.returncode != 0 or st.returncode != 0:
        return None
    return f"{h.stdout.strip()}:{hashlib.sha256((st.stdout or '').encode()).hexdigest()[:16]}"


@dataclass
class _SitEnumJob:
    """One enumeration run beside the build: exactly the serial path's `_sit_plan` and `_sit_related_files` calls."""
    repo_path: Path
    diff: Optional["BranchDiff"]
    tree: Optional[str] = None
    plan: Optional[SitPlan] = None
    related: Optional[list] = None
    how: Optional[str] = None
    error: Optional[str] = None      # the exception the worker raised, as text
    started: float = 0.0
    finished: Optional[float] = None
    future: object = None
    files_only: bool = False         # [ORCH-LEAN-GATE-1] the pre-list's file-names-only enumeration

    def _run(self):
        self.started = time.time()
        try:
            self.tree = _sit_tree_state(self.repo_path)
            self.plan = _sit_plan(self.repo_path, files_only=self.files_only)
            if self.plan is not None and not self.plan.error and self.diff is not None:
                self.related, self.how = _sit_related_files(self.repo_path, self.plan, self.diff)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self.finished = time.time()

    def wait(self) -> float:
        """Block until the worker is done; the seconds this call waited."""
        t0 = time.time()
        if self.future is not None:
            self.future.result()
        return max(0.0, time.time() - t0)

    def discard(self, why: str):
        self.wait()   # never leave a `sit_list_cmd` listing running into the next route's checkout
        log.info(f"⏩ SIT enumeration discarded — {why}; nothing of it is used")

    def take(self, repo_path: Path) -> tuple:
        """(self, note) when the SIT leg may use this result; (None, note) when it must enumerate serially."""
        waited = self.wait()
        why = None
        if self.error:
            why = f"the worker raised {self.error}"
        elif self.plan is None:
            why = "the worker produced no plan"
        elif self.plan.error:
            why = f"the worker's enumeration failed ({self.plan.error})"
        elif self.tree is None:
            why = "the tree it enumerated could not be read"
        else:
            now = _sit_tree_state(repo_path)
            if now != self.tree:
                why = (f"the tree moved under it (HEAD/status {str(self.tree)[:7]}… → "
                       f"{str(now)[:7] if now else '?'}…)")
        if why:
            note = f"serial — {why}"
            log.warning(f"⏩ SIT enumeration re-run serially — {why}; the serial enumeration decides, as before")
            return None, note
        saved = max(0.0, (self.finished or self.started) - self.started - waited)
        log.info(f"⏩ SIT enumeration ran beside the build ({saved:.1f} s saved)")
        return self, f"beside the build, {saved:.1f}s saved"


def _sit_enum_start(repo_path: Path, diff: Optional["BranchDiff"]) -> Optional[_SitEnumJob]:
    """Start the worker, or None when the serial path is the one: no sit_list_cmd, --skip-sit, or the kill switch."""
    if SKIP_SIT or not (ACTIVE_REPO_CONFIG.get(SIT_LIST_CMD_KEY) or "").strip():
        return None
    if os.environ.get(SIT_ENUM_PARALLEL_VAR, "").strip().lower() == "off":
        log.info(f"⏩ SIT enumeration: {SIT_ENUM_PARALLEL_VAR}=off — serial, after the build, as before")
        return None
    job = _SitEnumJob(repo_path=repo_path, diff=diff)
    ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sit-enum")
    job.future = ex.submit(job._run)
    ex.shutdown(wait=False)
    return job


@dataclass
class _SitBatchedRun:
    """[SIT-RATE-1] The aggregate of every batch — one gate result, never a partial one."""
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""
    red_output: str = ""   # tails of the RED batches only, for F-20 classification
    # [ORCH-SIT-ISOLATION-ATTRIBUTED-1] D1: the files the RED batches name (_sit_named_files), read from each WHOLE batch
    # text — vitest prints its FAIL lines before the unhandled-error blocks, so red_output's tail can hold none of them
    named: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    tallies: dict = field(default_factory=dict)
    batches: int = 0
    mismatch: Optional[str] = None
    clock: Optional[ClockViolation] = None   # [GATE-CLOCK-1] the first implausible batch leg
    # [SIT-BATCH-TIMEOUT-CONTINUES-1] (Kanban 805): each batch that exceeded its budget, said with its files; the
    # other batches still ran, and the reconciliation is against the files that were not in a timed-out batch.
    timed_out: list = field(default_factory=list)


def _add_count(agg: dict, key: str, val: Optional[int], unknown: set):
    if val is None:
        unknown.add(key)
    else:
        agg[key] = agg.get(key, 0) + val


def _run_sit_batched(sit_cmd: str, repo_path: Path, plan: SitPlan,
                     archive: Optional[Path] = None, kind: str = SIT_BATCH_LEG) -> _SitBatchedRun:
    """[SIT-RATE-1] Run `sit_cmd -- <files>` once per batch, pausing `plan.pause_s` between,
    and add the per-batch vitest summaries up. Every batch runs (no early exit, and a BATCH is
    NEVER re-run — a re-run against an unrefilled budget is dirtier than the first, measured
    2026-09-15: 5 files down instead of 3). [GATE-SIT-2] A single failing file may afterwards
    be re-measured ALONE, after the refill pause, by run_sit_post_merge (_sit_isolate) — a
    measurement, not a retry, and never of a batch. A batch that collects a different number of files
    than it was handed, or an aggregate that does not equal the enumeration, is `mismatch`:
    the [ORCH-8] failure in a new costume, and not a verdict.
    [ORCH-GATE-COST-1] D3: `kind` is the leg the batches are judged as — a related batch (SIT_RELATED_BATCH_LEG)
    holds 1-10 files and is never measured against the history of full ones."""
    out = _SitBatchedRun()
    agg, unknown = {}, set()
    batches = plan.batches
    out.batches = len(batches)
    notes = []
    for i, files in enumerate(batches, 1):
        if i > 1 and plan.pause_s > 0:
            log.info(f"⏸️  SIT batch pause {plan.pause_s}s (rate-limit window refill) before batch {i}/{len(batches)}")
            time.sleep(plan.pause_s)
        cmd = f"{sit_cmd} -- {' '.join(shlex.quote(f) for f in files)}"
        started = time.time()
        try:
            r, clock = _run_leg(kind, archive or SIT_ARCHIVE_DIR, _gate_shell_cmd(cmd, repo_path), files=len(files),
                                shell=True, capture_output=True, text=True, cwd=str(repo_path), timeout=plan.timeout_s)
        except subprocess.TimeoutExpired as e:
            # [SIT-BATCH-TIMEOUT-CONTINUES-1]: one batch over its budget no longer ends the leg (11-20 / 11-21: batch 1
            # timed out and batches 2-23 never ran). It is said by name and its files leave the reconciliation.
            out.clock = out.clock or getattr(e, "gate_clock", None)
            shown = ", ".join(files[:SIT_TIMED_OUT_FILES_SHOWN]) + (" …" if len(files) > SIT_TIMED_OUT_FILES_SHOWN else "")
            out.timed_out.append({"batch": i, "files": list(files),
                                  "said": f"batch {i}/{len(batches)} ({len(files)} files: {shown}) exceeded its "
                                          f"{plan.timeout_s}s budget"})
            out.stdout += f"── SIT batch {i}/{len(batches)} ({len(files)} files) ── TIMED OUT after {plan.timeout_s}s\n"
            log.error(f"🟠 SIT batch {i}/{len(batches)}: TIMED OUT after {time.time() - started:.1f}s "
                      f"(budget {plan.timeout_s}s) — {shown}; the other batches still run")
            continue
        out.clock = out.clock or clock
        d = time.time() - started
        raw = (r.stdout or "") + "\n" + (r.stderr or "")
        c, t = _parse_vitest_summary(raw), _parse_vitest_tallies(raw)
        head = f"── SIT batch {i}/{len(batches)} ({len(files)} files) ──\n"
        out.stdout += head + (r.stdout or "")
        out.stderr += head + (r.stderr or "")
        if r.returncode != 0:
            out.returncode = out.returncode or r.returncode
            out.red_output += head + raw[-10000:]
            for f, src in _sit_named_files(raw).items():
                out.named[f] = list(dict.fromkeys(out.named.get(f, []) + src))
        status = "PASS" if r.returncode == 0 else f"exit {r.returncode}"
        log.info(f"🧪 SIT batch {i}/{len(batches)}: {status} — {_describe_collection(c)} in {d:.1f}s")
        if c["test_files_total"] != len(files):
            notes.append(f"batch {i} was handed {len(files)} files and collected "
                         f"{'?' if c['test_files_total'] is None else c['test_files_total']}")
        for k in ("test_files_total", "test_files_passed", "tests_total", "tests_passed"):
            _add_count(agg, k, c[k], unknown)
        # `failed` per batch by the same rule as a single run (_sit_tests_failed): a line with
        # no `failed` segment that reconciles states 0. skipped/todo are printed only when
        # non-zero, so absent IS 0 for them.
        _add_count(agg, "t_failed", _sit_tests_failed(c, t), unknown)
        for k in ("skipped", "todo"):
            _add_count(agg, f"t_{k}", t[k] or 0, unknown)
    out.counts = {k: (None if k in unknown else agg.get(k, 0))
                  for k in ("test_files_total", "test_files_passed", "tests_total", "tests_passed")}
    # A batch whose failed count is UNKNOWN makes the aggregate unknown — a partial sum is not
    # a count (§2.4).
    out.tallies = {k: (None if f"t_{k}" in unknown else agg.get(f"t_{k}", 0))
                   for k in ("failed", "skipped", "todo")}
    got_f, got_t = out.counts["test_files_total"], out.counts["tests_total"]
    # [SIT-BATCH-TIMEOUT-CONTINUES-1]: what the batches that finished were handed — the suite less the timed-out files.
    gone = {f for t in out.timed_out for f in t["files"]}
    want_f = len([f for f in plan.files if f not in gone])
    want_t = plan.tests_expected
    if gone and want_t is not None:
        want_t = (want_t - sum(plan.tests_per_file.get(f, 0) for f in gone)) if plan.tests_per_file else None
    if got_f != want_f:
        notes.append(f"batches collected {got_f} files, the suite enumerates {want_f}"
                     + (f" outside the timed-out batches" if gone else ""))
    if want_t is not None and got_t != want_t:
        notes.append(f"batches collected {got_t} tests, the suite enumerates {want_t}"
                     + (f" outside the timed-out batches" if gone else ""))
    out.mismatch = "; ".join(notes) or None
    return out


def _sit_env_signal(text: str) -> Optional[str]:
    """[GATE-SIT-2] The first F-20 ENV_BLOCK_SIGNALS id matching `text` (ANSI stripped, as the
    classifier reads it), or None. Rule 2's table, read — never copied."""
    text = _ANSI_RE.sub("", text or "")
    for sid, rx, _ in _ENV_BLOCK_SIGNALS_RE:
        if rx.search(text):
            return sid
    return None


def _sit_failing_files(text: str) -> list:
    """[GATE-SIT-2] The failing files the runner output names (`FAIL sit/x.test.ts`), normalised,
    in first-seen order, each once."""
    out = []
    for f in _GATE_FAIL_FILE_RE.findall(_ANSI_RE.sub("", text or "")):
        f = _norm_test_path(f)
        if f not in out:
            out.append(f)
    return out


# [ORCH-SIT-ISOLATION-ATTRIBUTED-1] D3: where an isolation suspect was named from
SIT_NAMED_FAIL = "FAIL line"
SIT_NAMED_ERROR = "error attribution"


def _sit_named_files(text: str) -> dict:
    """[ORCH-SIT-ISOLATION-ATTRIBUTED-1] D1: every file the runner output names for a failure or an error — a
    `FAIL <file>` / `FAIL <file> > <test>` line (_sit_failing_files) or vitest's attribution of an unhandled error
    (`This error originated in "<file>" test file`) — normalised, each once, mapped to where it was named from
    (SIT_NAMED_FAIL and/or SIT_NAMED_ERROR). _sit_failing_files itself is unchanged: V2 and the full gate read it."""
    named = {f: [SIT_NAMED_FAIL] for f in _sit_failing_files(text)}
    for f in _GATE_ERROR_FILE_RE.findall(_ANSI_RE.sub("", text or "")):
        src = named.setdefault(_norm_test_path(f), [])
        if SIT_NAMED_ERROR not in src:
            src.append(SIT_NAMED_ERROR)
    return named


def _sit_file_alone(sit_cmd: str, root: Path, f: str, budget: int) -> tuple:
    """One SIT file, alone, in the tree `root`: (True passed / False failed / None not measured, `3/4`, why not measured).
    The one reading of such a run: _sit_isolate on the branch, _sit_red_at_base at the merge base."""
    cmd = f"{sit_cmd} -- {shlex.quote(f)}"
    try:
        r = _run_tree(_gate_shell_cmd(cmd, root), shell=True, capture_output=True,
                      text=True, cwd=str(root), timeout=budget)
    except (subprocess.TimeoutExpired, OSError) as e:
        return None, "", (f"timeout — exceeded its {budget}s budget"
                          if isinstance(e, subprocess.TimeoutExpired) else type(e).__name__)
    raw = (r.stdout or "") + "\n" + (r.stderr or "")
    c, t = _parse_vitest_summary(raw), _parse_vitest_tallies(raw)
    tf, sig = _sit_tests_failed(c, t), _sit_env_signal(raw)
    tally = f"{c['tests_passed']}/{c['tests_total']}"
    if sig:
        return None, "", f"F-20 signal '{sig}' in its own output"
    if c["test_files_total"] != 1:
        return None, "", f"collected {'?' if c['test_files_total'] is None else c['test_files_total']} files, not 1"
    if r.returncode == 0 and tf == 0:
        return True, tally, None
    if r.returncode != 0 and tf is not None and tf >= 1:
        return False, tally, None
    return None, "", f"exit {r.returncode} with {'unknown' if tf is None else tf} failed assertions"


# [SIT-RED-AT-BASE-1] S7-CORE-94: a live test confirmed failing alone on the route's branch runs once more, alone, at the
# route's merge base. It answers "was it red before this route?" and changes no verdict: the red stays FAIL(product).
SIT_BASE_CHECK_VAR = "ORCH_SIT_BASE_CHECK"      # `off` ⇒ no merge-base run, the verdict's words as before
SIT_BASE_CHECK_SAID = "live-test merge-base check"
SIT_BASE_WORKTREE_PREFIX = "orch-sit-base-"


def _sit_red_at_base(repo_path: Path, base_sha: str, sit_cmd: str, files: tuple) -> str:
    """The words the verdict carries: which of `files` are red at `base_sha` too and which are green there, each run alone
    in one detached worktree (its dependency trees and local files linked, as the full gate's). A file that is not at the
    base, or a run that cannot be read, is named as such. Never raises; "" when the switch is off."""
    if os.environ.get(SIT_BASE_CHECK_VAR, "").strip().lower() == "off":
        return ""
    sha, started = str(base_sha)[:7], time.time()

    def not_measured(why: str) -> str:
        note = f"{SIT_BASE_CHECK_SAID}: not measured at merge-base {sha} ({why})"
        log.warning(f"⚠️  SIT gate: {note}")
        return note
    if ISOLATED_DEPS:
        return not_measured("this route builds its own dependencies")
    links = []

    def git(*args) -> subprocess.CompletedProcess:
        return subprocess.run(" ".join(["git", "-C", shlex.quote(str(repo_path)), *(shlex.quote(str(a)) for a in args)]),
                              shell=True, capture_output=True, text=True)     # as _run_unit_baseline
    try:
        there = [f for f in files if git("cat-file", "-e", f"{base_sha}:{f}").returncode == 0]
        if not there:
            return not_measured(f"none of {', '.join(files)} exists there — new on this route")
        budget = _unit_repo_timeout(SIT_ISOLATION_TIMEOUT_KEY, SIT_TIMEOUT)
        with tempfile.TemporaryDirectory(prefix=SIT_BASE_WORKTREE_PREFIX) as td:
            wt = Path(td) / "wt"
            add = git("worktree", "add", "--detach", wt, base_sha)
            try:
                if add.returncode != 0:
                    return not_measured("the detached worktree could not be made")
                links = _link_unit_deps(repo_path, wt)
                links += _link_full_gate_files(repo_path, wt).links
                red, green, unread = [], [], []
                for f in there:
                    ok, _, why = _sit_file_alone(sit_cmd, wt, f, budget)
                    if why:
                        unread.append(f"{f}: {why}")
                    else:
                        (green if ok else red).append(f)
            finally:
                _unit_links_forget(wt)
                for d in links:
                    d.unlink(missing_ok=True)
                git("worktree", "remove", "--force", wt)
                git("worktree", "prune")
        if unread:
            return not_measured("; ".join(unread).replace(";", ","))
        new = [f for f in files if f not in there]
        note = (f"{SIT_BASE_CHECK_SAID}: merge-base {sha} run of {len(there)} file(s), each alone, in "
                f"{time.time() - started:.1f}s — red there too: {', '.join(red) or 'none'}; green there: "
                f"{', '.join(green) or 'none'}" + (f"; not there, new on this route: {', '.join(new)}" if new else ""))
        log.info(f"🔬 SIT gate: {note}")
        return note
    except Exception as e:  # noqa: BLE001 — a question about the base never changes or loses the verdict
        return not_measured(f"{type(e).__name__}")


def _sit_isolate(sit_cmd: str, repo_path: Path, plan: SitPlan, files: list,
                 archive: Optional[Path] = None, named_from: Optional[dict] = None) -> SitIsolation:
    """[GATE-SIT-2] Re-run each failing file ALONE — one `sit_cmd -- <file>` invocation per file,
    in listing order, after ONE refill pause. Copies the [ORCH-6] unit-gate shape: a file that
    passes alone was its batch's (`contaminated`), a file that fails alone is the product's
    (`confirmed`), and a measurement that cannot be read stops the leg with `error` — fail
    closed, never a verdict about the file. More failing files than a batch holds is not
    contamination-shaped: recorded as `skipped`, nothing re-run.
    [ORCH-SIT-ISOLATION-ATTRIBUTED-1] D3: `named_from` (file -> where it was named from, _sit_named_files) is said
    beside each file in the leg's line; None ⇒ the files alone, as before."""
    said = ", ".join(f"{f} ({' + '.join(named_from[f])})" if named_from and named_from.get(f) else f for f in files)
    iso = SitIsolation(pause_s=plan.pause_s, batches=len(plan.batches))
    if len(files) > plan.batch_files:
        iso.skipped = (f"{len(files)} failing files exceed the batch size {plan.batch_files} — "
                       f"not contamination-shaped, not re-run")
        log.warning(f"⚠️  SIT gate isolation skipped: {iso.skipped}: {said}")
        log.warning(f"🛡 sit-isolation: SKIPPED — {iso.skipped}")
        return iso
    log.info(f"🔬 SIT gate: {len(files)} failing file(s) — confirming in isolation before verdict: {said}")
    for i, batch in enumerate(plan.batches, 1):
        for f in files:
            if f in batch:
                iso.batch_of[f] = i
                iso.neighbours[f] = tuple(x for x in batch if x != f)
    started = time.time()
    if plan.pause_s > 0:
        log.info(f"⏸️  SIT batch pause {plan.pause_s}s (rate-limit window refill) before the isolation leg")
        time.sleep(plan.pause_s)
    c0 = _leg_clocks()   # [GATE-CLOCK-1] the leg is the re-runs; the refill pause measures nothing
    contaminated, confirmed = [], []
    budget = _unit_repo_timeout(SIT_ISOLATION_TIMEOUT_KEY, SIT_TIMEOUT)   # [FULLGATE-UNIT-BUDGET-1] one file, alone
    for f in files:
        green, tally, why = _sit_file_alone(sit_cmd, repo_path, f, budget)
        if green is not None:
            (contaminated if green else confirmed).append(f)
            iso.alone[f] = tally
        if why:
            iso.error = "isolation-unmeasurable"
            iso.detail = f"{f} could not be measured alone ({why}) — batch contamination cannot be told from a product failure"
            log.error(f"⛔ SIT gate isolation: {iso.detail}")
            break
    iso.contaminated, iso.confirmed = tuple(contaminated), tuple(confirmed)
    iso.duration_s = time.time() - started
    log.info(f"🔬 SIT gate isolation — {len(files)} file(s) in {iso.duration_s:.1f}s; "
             f"contaminated: {', '.join(iso.contaminated) or '(none)'}; "
             f"confirmed: {', '.join(iso.confirmed) or '(none)'}")
    iso.clock = _judge_leg("sit-isolation", (c0, _leg_clocks()), archive or SIT_ARCHIVE_DIR,
                           red=bool(iso.error or iso.confirmed), completed=iso.error is None, files=len(files))
    # [ORCH-HANDBACK-SILENT-PASS] P-SAY: exactly one verdict line per engagement, on every path.
    if iso.error:
        log.error(f"🛡 sit-isolation: BLOCKED — {iso.error}: {iso.detail}")
    elif iso.confirmed:
        log.error(f"🛡 sit-isolation: FAIL — confirmed failing alone: {', '.join(iso.confirmed)}; "
                  f"contaminated: {', '.join(iso.contaminated) or '(none)'}")
    else:
        log.info(f"🛡 sit-isolation: CLEAN — every failing file passed alone (batch contamination): "
                 f"{', '.join(iso.contaminated)}")
    return iso


def run_sit_post_merge(repo_path: Path, archive_path: Optional[Path] = None,
                       diff: Optional["BranchDiff"] = None,
                       enumerated: Optional[_SitEnumJob] = None) -> SitOutcome:
    """Run SIT smoke tests, then apply the MANY-or-SEVERE halt rule.

    [ORCH-1] Name retained for its call sites (tests import it by name); since S7-CORE-4 this
    runs on the route branch BEFORE the merge via run_pre_merge_gates, not after.

    Baseline (SIT_KNOWN_FAILING) failures never block. Among NEW failures: a CRITICAL spec
    (SIT_CRITICAL_SPECS) blocks on any 1; non-critical failures block only at SIT_MANY_THRESHOLD
    or more. Timeout / unparseable failure -> advisory (surfaced, not blocking). SitOutcome.passed
    encodes block-worthiness; the caller blocks iff not passed and SIT_BLOCKING.

    [ORCH-GATE-COST-1] D3: `diff` is the per-merge gate's (run_pre_merge_gates): a batched repo then runs the
    files RELATED to it (_sit_related_files) — batching, pauses, isolation and GATE-SIT-2 unchanged on that set —
    or the full suite when the set cannot be computed, or declares the leg not applicable when it is empty.
    None (a direct call, full-gate) ⇒ the whole suite, exactly as before.

    [ORCH-SIT-ENUM-PARALLEL-1] 1a: `enumerated` — the worker run_pre_merge_gates started beside the build. Its plan and
    related set are used iff it finished cleanly on the tree this leg runs on (_SitEnumJob.take); else the serial
    `_sit_plan` / `_sit_related_files` below run as before, and the outcome's `enumeration` says which.
    """
    if SKIP_SIT:
        if enumerated is not None:
            enumerated.discard("--skip-sit")
        log.info("⏭️  SIT skipped (--skip-sit)")
        return SitOutcome(passed=True, exit_code=0, error="skipped")

    archive = archive_path or SIT_ARCHIVE_DIR
    archive.mkdir(parents=True, exist_ok=True)

    # Playwright config uses env var NO_AUTO_SPAWN (not a CLI flag); with
    # reuseExistingServer: true, no orchestrator-side suppression needed.
    sit_cmd = "npm run sit:gate"  # S6S78: deterministic headless T1 (vitest); exit-code = pass/fail
    # [SIT-RATE-1] None ⇒ one invocation, exactly as before. A plan ⇒ batches of `batch_files`
    # with `pause_s` between, added up and reconciled against the enumeration.
    pre, enum_note = enumerated.take(repo_path) if enumerated is not None else (None, None)
    plan = pre.plan if pre is not None else _sit_plan(repo_path)
    if plan is not None and plan.error:
        log.error(f"⛔ SIT gate: could not enumerate the suite for batching — {plan.error} ({plan.detail}) "
                  f"— BLOCKED(environment), not run unbatched into the rate limit")
        _log_sit_outcome(archive, repo_path, False, -1, 0.0, None, error=plan.error, error_excerpt=plan.detail,
                         enumeration=enum_note)
        return SitOutcome(passed=False, exit_code=-1, error=plan.error, detail=plan.detail, output=plan.detail or "",
                          enumeration=enum_note)
    # [ORCH-GATE-COST-1] D3: the per-merge leg runs the related set, or the full suite and says why.
    scope, suite_n, leg = None, (len(plan.files) if plan is not None else 0), SIT_BATCH_LEG
    if plan is not None and diff is not None:
        related, how = ((pre.related, pre.how) if pre is not None and pre.diff is diff
                        else _sit_related_files(repo_path, plan, diff))
        if related is None:
            scope = f"full {suite_n}"
            log.warning(f"🧪 SIT gate: related set not computed — {how} — running the FULL suite "
                        f"(sit[{scope} files])")
        elif not related:
            said = f"sit: no SIT file relates to this diff ({len(diff.paths)} changed files)"
            log.info(f"🧪 SIT gate: not applicable — {said} — {how}; nothing run, PASS for this leg "
                     f"(not zero-collection: no file was asked to run)")
            _log_sit_outcome(archive, repo_path, True, 0, 0.0, None, scope="none", not_applicable=said,
                             enumeration=enum_note)
            return SitOutcome(passed=True, exit_code=0, not_applicable=said, enumeration=enum_note)
        else:
            plan = replace(plan, files=related,
                           tests_expected=(sum(plan.tests_per_file.get(f, 0) for f in related) or None
                                           if plan.tests_expected is not None else None),
                           tests_per_file={f: plan.tests_per_file.get(f, 0) for f in related})
            scope, leg = f"related {len(related)}/{suite_n}", SIT_RELATED_BATCH_LEG
            log.info(f"🧪 SIT gate: sit[{scope} files] — {how}")
    if plan is None:
        log.info(f"🧪 Running SIT post-merge: {sit_cmd}")
    else:
        log.info(f"🧪 Running SIT post-merge: {sit_cmd} — {len(plan.files)} files"
                 f"{'' if plan.tests_expected is None else f' / {plan.tests_expected} tests'} enumerated, "
                 f"in {len(plan.batches)} batches of ≤{plan.batch_files} files, {plan.pause_s}s pause between"
                 + (f" — sit[{scope} files]" if scope else ""))
    started = time.time()
    batch_mismatch: Optional[str] = None
    batches: Optional[int] = None

    try:
        if plan is None:
            r, clock = _run_leg(
                "sit-run", archive,
                _gate_shell_cmd(sit_cmd, repo_path), shell=True, capture_output=True, text=True,
                cwd=str(repo_path), timeout=SIT_TIMEOUT
            )
            raw = (r.stdout or "") + "\n" + (r.stderr or "")
            counts, tallies = _parse_vitest_summary(raw), _parse_vitest_tallies(raw)
        else:
            b = _run_sit_batched(sit_cmd, repo_path, plan, archive, kind=leg)
            r = subprocess.CompletedProcess(sit_cmd, b.returncode, stdout=b.stdout, stderr=b.stderr)
            raw = b.red_output or (b.stdout + "\n" + b.stderr)
            counts, tallies, batches, batch_mismatch = b.counts, b.tallies, b.batches, b.mismatch
            clock = b.clock
            if b.timed_out and b.returncode == 0 and batch_mismatch is None:
                # [SIT-BATCH-TIMEOUT-CONTINUES-1]: the advisory as before, now with what timed out and what the rest said;
                # a red batch beside it is judged below as any red run (the timed-out batch is in the log and stdout).
                duration = time.time() - started
                rest = len(b.timed_out)
                detail = (f"{'; '.join(t['said'] for t in b.timed_out)}; the other {b.batches - rest} batches: "
                          f"{_describe_collection(counts)}, green")
                log.error(f"🟠 SIT TIMEOUT — {detail} — ADVISORY (not blocking); surfacing for review.")
                _log_sit_outcome(archive, repo_path, True, -1, duration, None, error="timeout-advisory", scope=scope,
                                 enumeration=enum_note)
                return SitOutcome(passed=True, exit_code=-1, error="timeout-advisory", detail=detail,
                                  duration_s=duration, scope=scope, enumeration=enum_note, batches=batches, **counts)
            if b.timed_out:
                log.error(f"🟠 SIT: {'; '.join(t['said'] for t in b.timed_out)} — judged with the red batches below")
        duration = time.time() - started
        # S6S47: baseline-aware. Block only on NEW failures, not pre-existing
        # known-failing specs (BUG-018/BUG-026). Parse failing spec basenames
        # from playwright output; if every failing spec is in SIT_KNOWN_FAILING,
        # treat as pass-with-known-failures.
        # S6S78: sit:gate is the deterministic headless T1 (vitest). Pass/fail is
        # exit-code based — a nonzero exit is a real regression and BLOCKS. The old
        # Playwright spec-name / known-failing / critical parsing does NOT apply to
        # the vitest gate (its failure format differs); relying on it here would
        # mis-read a real vitest failure as "no specs parsed -> advisory" and
        # silently pass. (When T2 browser smoke lands in sit:gate, revisit whether
        # any tier warrants a retry/known-failing carve-out.)
        passed = (r.returncode == 0)
        # S7-CORE-7 [ORCH-2]: declare what the gate collected. Parsed from `raw` — the summary is
        # already in hand; nothing is re-run. (2026-09-10: a 2.3s PASS over a directory holding two
        # unrelated files promoted three Longevity capabilities. A gate must say what it tested.)
        # [SIT-RATE-1] batched: `counts` is the per-batch sum, already parsed above.
        tests_failed = _sit_tests_failed(counts, tallies)
        collection = _describe_collection(counts)
        if batches:
            collection += f" in {batches} batches"
        # [GATE-SIT-2] a red batched run with ≥1 failed assertion, no F-20 signal and named
        # failing files: re-measure those files alone before anything decides. A run that
        # D-S7CORE10-02 already calls environment (0 failed / a transport signal) is never
        # re-run. `passed` stays False whatever this finds — the classifier decides.
        # [ORCH-SIT-ISOLATION-ATTRIBUTED-1] D1: "named" = by a FAIL line or an error attribution, in a red batch's
        # WHOLE text (b.named) — `raw` keeps 10,000 chars of each, which can hold neither. No extra run.
        isolation: Optional[SitIsolation] = None
        if (plan is not None and r.returncode != 0 and batch_mismatch is None
                and isinstance(tests_failed, int) and tests_failed >= 1 and _sit_env_signal(raw) is None):
            named = b.named
            suspects = [f for f in plan.files if _norm_test_path(f) in named]
            if suspects:
                isolation = _sit_isolate(sit_cmd, repo_path, plan, suspects, archive,
                                         named_from={f: named[_norm_test_path(f)] for f in suspects})
                if isolation.confirmed and not isolation.error and diff is not None:     # [SIT-RED-AT-BASE-1]
                    isolation.at_base = _sit_red_at_base(repo_path, diff.base, sit_cmd, isolation.confirmed)
                clock = clock or isolation.clock
            else:
                # D2: owed-shaped, and no file to re-run — the verdict below is HEAD's, and the log says why
                stray = list(named)
                also = (f"; named, not a file of this run: {', '.join(stray[:BRIEFS_ONLY_NAMED_FILES])}"
                        f"{' …' if len(stray) > BRIEFS_ONLY_NAMED_FILES else ''}") if stray else ""
                log.warning(f"⚠️  SIT gate: isolation not engaged: no failing file named — {tests_failed} failed "
                            f"assertion(s), no F-20 signal, and no red batch names a file of this run by a FAIL line "
                            f"or an error attribution{also}; nothing re-run alone")
        error, detail = None, None
        if batch_mismatch:
            # AC-SR-05: the batches do not add up to the suite. Not a verdict about anything.
            passed, error, detail = False, "batch-incomplete", batch_mismatch
            log.error(f"⛔ SIT gate batching does not sum to the suite — {batch_mismatch} — "
                      f"BLOCKED(environment), not PASS, not FAIL(product) ({collection}, {duration:.1f}s)")
        elif passed and (counts["test_files_total"] == 0 or counts["tests_total"] == 0):
            # §4.5: green exit over an empty collection tested nothing. Environment, never product.
            passed, error = False, "zero-collection"
            log.error(f"⛔ SIT gate collected NOTHING — treating as BLOCKED(environment), not PASS "
                      f"(exit 0, {collection}, {duration:.1f}s)")
        elif passed:
            whole = (f"the enumerated related set: {len(plan.files)} of {suite_n} files" if leg == SIT_RELATED_BATCH_LEG
                     else f"the enumerated suite: {len(plan.files)} files") if plan is not None else ""
            recon = "" if plan is None else f" (equals {whole}" + \
                    ("" if plan.tests_expected is None else f" / {plan.tests_expected} tests") + ")"
            log.info(f"🧪 SIT gate: PASS — {collection}{recon} in {duration:.1f}s")
        else:
            fl = "?" if tests_failed is None else tests_failed
            iso = "" if isolation is None else (
                f" (isolation: contaminated {len(isolation.contaminated)}, confirmed {len(isolation.confirmed)}"
                f"{', ' + (isolation.error or isolation.skipped) if (isolation.error or isolation.skipped) else ''}"
                f" — the verdict is the classifier's)")
            log.error(f"⛔ SIT gate FAILED (exit {r.returncode}) — {collection}, {fl} failed assertions{iso} — BLOCKING.\n{raw[-800:]}")
        if (SIT_MIN_TEST_FILES is not None and counts["test_files_total"] is not None
                and counts["test_files_total"] < SIT_MIN_TEST_FILES):
            # §4.6: warning only, never blocking
            log.warning(f"⚠️  SIT gate thin: {counts['test_files_total']} test files (floor {SIT_MIN_TEST_FILES})")

        # Archive SIT report if it exists
        report_path = None
        sit_reports_dir = repo_path / "sit-reports"
        if sit_reports_dir.exists():
            import shutil, glob as _glob
            reports = sorted(sit_reports_dir.glob("alex-mp-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            if reports:
                dest = archive / reports[0].name
                shutil.copy2(reports[0], dest)
                report_path = str(dest)
                log.info(f"📋 SIT report archived: {dest.name}")

        error_excerpt = None
        if not passed:
            # [ORCH-1] since 448e0c4 a red gate blocks the merge (gate-then-merge); wording fixed in [ORCH-2]
            log.warning(f"⛔ SIT {error or 'FAILED'} (exit {r.returncode}, {duration:.1f}s) — BLOCKING merge")
            if r.stdout:
                log.warning(f"   stdout: {r.stdout[-500:]}")
            error_excerpt = (r.stderr or r.stdout or "")[-1000:].strip() or None

        # Log to orchestrator-sit-log.json
        green = (_sit_green_record(repo_path, plan.files, counts, tallies)     # [RED-ON-MAIN-LIFTS-1] by name, on a commit
                 if passed and leg == SIT_RELATED_BATCH_LEG and not (plan is None or error) else None)
        _log_sit_outcome(archive, repo_path, passed, r.returncode, duration, report_path, green=green,
                         error=error, error_excerpt=error_excerpt, tests_failed=tests_failed,
                         batches=batches, isolation=None if isolation is None else isolation.as_log(),
                         scope=scope, enumeration=enum_note, **counts)

        return SitOutcome(passed=passed, exit_code=r.returncode, report_path=report_path, duration_s=duration,
                          enumeration=enum_note,
                          error=error, detail=detail, output="" if passed else raw[-20000:],
                          tests_failed=tests_failed, tests_skipped=tallies.get("skipped"),
                          batches=batches, isolation=isolation, clock=clock, scope=scope, **counts)

    except subprocess.TimeoutExpired:
        duration = time.time() - started
        log.error(f"🟠 SIT TIMEOUT after {duration:.1f}s — ADVISORY (not blocking); surfacing for review.")
        _log_sit_outcome(archive, repo_path, True, -1, duration, None, error="timeout-advisory", scope=scope,
                         enumeration=enum_note)
        return SitOutcome(passed=True, exit_code=-1, error="timeout-advisory", duration_s=duration, scope=scope,
                          enumeration=enum_note)
    except Exception as e:
        duration = time.time() - started
        log.warning(f"⚠️  SIT ERROR: {e} — advisory only")
        _log_sit_outcome(archive, repo_path, False, -1, duration, None, error=str(e), scope=scope,
                         enumeration=enum_note)
        return SitOutcome(passed=False, exit_code=-1, error=str(e), duration_s=duration, output=str(e),
                          enumeration=enum_note,
                          clock=getattr(e, "gate_clock", None), scope=scope)


# ═══════════════════════════════════════════════════════
# UNIT SUITE BASELINE GATE (S7-CORE-8 [ORCH-3])
# Runs the repo's `test_cmd` (config/repos.yaml) on the route branch AND on the merge base,
# and halts only on a REGRESSION: more failures than the baseline, or a test FILE that is
# failing now and was not failing at the fork point. Added ALONGSIDE run_build_gate and the
# SIT block — neither is touched (brief §4 STOP trigger 3).
# ═══════════════════════════════════════════════════════
@dataclass
class UnitSuiteRun:
    """One execution of the unit suite, on one ref."""
    ref: str                       # "merge-base abc1234" | branch name — what was measured
    exit_code: int
    duration_s: float = 0.0
    runner: Optional[str] = None   # "vitest" | "pytest" | None (summary not recognised)
    # None means UNKNOWN, never 0. A fabricated 0 would trip the zero-collection block
    # (§2.4) and turn a reporting gap into a false BLOCKED — the same rule [ORCH-2] set.
    test_files_total: Optional[int] = None
    tests_total: Optional[int] = None
    tests_passed: Optional[int] = None
    failures: Optional[int] = None
    # [ORCH-8] the other two tallies the runner states. None ⇒ the summary carried no such
    # segment, which is NOT the same as zero and is rendered as an omission, never as a 0.
    tests_skipped: Optional[int] = None
    tests_todo: Optional[int] = None
    # [ORCH-TALLY-1] vitest's `N expected fail` (a `test.fails` that failed as expected). Same
    # discipline: None ⇒ no such segment (and always None on pytest), never rendered as 0.
    tests_expected_fail: Optional[int] = None
    # [ORCH-ADMISSION-PARSER-1] D3: pytest's `N xfailed` / `N xpassed`, which its total counts. Same
    # discipline: None ⇒ no such segment (and always None on vitest), never rendered as 0.
    tests_xfailed: Optional[int] = None
    tests_xpassed: Optional[int] = None
    # [ORCH-8] AC-O8-03: "reported" ⇒ the runner stated the failure count and we read it;
    # "derived" ⇒ there was no `failed` segment and it came from the fallback subtraction.
    # A reader of the log must never have to guess which of the two produced the number.
    failures_source: Optional[str] = None
    failing_files: tuple = ()      # sorted, repo-relative; the SET half of the §2.1 comparison
    # [ORCH-UNIT-FAIL-LABEL-1] F2: `<path> > <suite> > <test>` (vitest) / `<path>::<test>` (pytest), sorted; None ⇒ not
    # named at all (a cache entry written before F2, or no runner parsed).
    failing_tests: Optional[tuple] = None
    output: str = ""               # combined stdout+stderr tail, for F-20 classification
    error: Optional[str] = None    # "timeout" | subprocess error text
    # [GATE-CLOCK-1] (start, end) LegClocks of THIS execution; None ⇒ not measured now (cache, stub).
    clocks: Optional[tuple] = None
    clock: Optional[ClockViolation] = None   # set by _judge_leg when the clocks disagree
    stderr_head: Optional[str] = None        # [ORCH-LANE-1] O5: the command's stderr head; None = no exit observed
    # [ORCH-UNIT-RELATED-1] False on a baseline made from another measurement (a full-suite entry restricted to the
    # related files, or no related file at the base): its `failures` counts FILES, so no count is compared with it.
    count_comparable: bool = True
    # [ORCH-FULLGATE-WT-FSDENY-1] G-B1, read from the UNTRUNCATED output before `output` is capped: (a) the test
    # files vitest could not load because Vite denied a path under a node_modules link _link_unit_deps made for this
    # run — ((file, denied path), …), first first; (b) per failing file its first ≤5 error lines. () / None ⇒ none
    # seen (a cached or stubbed run carries neither).
    load_denied: tuple = ()
    linked_realpaths: tuple = ()
    file_errors: Optional[dict] = None
    test_errors: Optional[dict] = None   # [GATE-ERROR-ARCHIVE-1] {failing test id: its first error line}; None ⇒ unread

    @property
    def collection(self) -> Optional[str]:
        """`789 files/7288 tests, 9 failed, 7267 passed, 8 skipped, 4 todo` — what this run
        actually collected. None when nothing parsed.

        [ORCH-8] AC-O8-05: every tally the runner STATED is repeated here, so the reader can
        add them up against the runner's own summary line without re-running anything — the
        reconciliation that `total - passed` made impossible. A tally the runner did not
        state is omitted rather than printed as 0, and a failure count that came from the
        fallback says so."""
        if self.test_files_total is None and self.tests_total is None:
            return None
        f = "?" if self.test_files_total is None else self.test_files_total
        t = "?" if self.tests_total is None else self.tests_total
        s = f"{f} files/{t} tests"
        if self.failures is not None:
            s += f", {self.failures} failed"
            if self.failures_source == "derived":
                s += " (derived)"
        for n, label in ((self.tests_passed, "passed"), (self.tests_expected_fail, "expected fail"),
                         (self.tests_skipped, "skipped"), (self.tests_todo, "todo"),
                         (self.tests_xfailed, "xfailed"), (self.tests_xpassed, "xpassed")):
            if n is not None:
                s += f", {n} {label}"
        return s

    @property
    def tally_sum(self) -> Optional[int]:
        """[ORCH-9] failed + passed + expected fail + skipped + todo + xfailed + xpassed, over the
        tallies THIS run carries ([ORCH-TALLY-1] added expected fail — vitest counts it in its
        total; [ORCH-ADMISSION-PARSER-1] D3 added xfailed and xpassed — pytest counts them in
        its total. pytest's errors are inside `failures`, as they always were). A
        tally the runner did not state contributes 0 — it was not counted anywhere else
        either. None when there is nothing to add up, or no stated total to check it
        against: an UNKNOWN is not a disagreement (§2.4)."""
        if self.tests_total is None or self.failures is None or self.tests_passed is None:
            return None
        return (self.failures + self.tests_passed + (self.tests_expected_fail or 0)
                + (self.tests_skipped or 0) + (self.tests_todo or 0)
                + (self.tests_xfailed or 0) + (self.tests_xpassed or 0))

    @property
    def tally_note(self) -> Optional[str]:
        """[ORCH-9] AC-O9-03 — None when the tallies add up to the total the runner stated
        (or when there is not enough to check); otherwise the sentence that says they do not.

        This is the assertion §4 asks for, and the one that would have caught [ORCH-8]'s
        `total - passed` three sessions earlier: 7288 - 7267 = 21 reconciles against nothing,
        while 9 + 7267 + 8 + 4 = 7288 reconciles against vitest's own parenthesised total. A
        number that does not add up is not evidence, and the verdict must not quote it
        silently."""
        s = self.tally_sum
        if s is None or s == self.tests_total:
            return None
        parts = [f"{self.failures} failed", f"{self.tests_passed} passed"]
        for n, label in ((self.tests_expected_fail, "expected fail"), (self.tests_skipped, "skipped"),
                         (self.tests_todo, "todo"), (self.tests_xfailed, "xfailed"),
                         (self.tests_xpassed, "xpassed")):
            if n is not None:
                parts.append(f"{n} {label}")
        return (f"TALLY MISMATCH on {self.ref}: {' + '.join(parts)} = {s}, but the runner "
                f"states {self.tests_total} — these counts do not all come from one run, or "
                f"one of them was not read from the runner's own summary")

    @property
    def describe(self) -> str:
        return f"{self.ref}: {self.collection or 'collection unknown (summary not parsed)'} in {self.duration_s:.1f}s"


@dataclass
class UnitGateOutcome:
    """Verdict of the baseline comparison. `passed` encodes merge-worthiness; `env` says
    whether a red verdict is an environment problem (BLOCKED) rather than a product one."""
    passed: bool
    signal: Optional[str] = None    # "ungated" | "disabled" | "not-applicable" | "regression" | ...
    detail: Optional[str] = None
    env: bool = False               # True ⇒ BLOCKED(environment), never FAIL(product)
    ran: bool = False               # did the gate actually measure the branch?
    baseline: Optional[UnitSuiteRun] = None
    branch: Optional[UnitSuiteRun] = None
    baseline_note: Optional[str] = None  # how the baseline was obtained, or why there isn't one
    # [ORCH-5] AC-O5-05: "measured" | "cache" | "ancestor-cache" | "unmeasurable" | None;
    # [BASELINE-TRUST-1] "implausible" — measured twice, both legs on an implausible clock.
    # The verdict must never leave "was this measured now, or read off disk?" unanswered.
    baseline_source: Optional[str] = None
    duration_s: float = 0.0
    # [ORCH-6] AC-O6-02/06: newly-failing files that PASSED the isolation confirmation —
    # order/load-dependent, not a regression. Never empty on a FAIL(product) verdict alone.
    flaky_files: tuple = ()
    confirm: Optional[UnitSuiteRun] = None   # [GATE-CLOCK-1] the confirmation leg, when it ran
    # [ORCH-BASELINE-REUSE-1] R3 · R2e: the commit the branch leg ran on (HEAD before it), and why the tree it measured
    # was NOT that commit (HEAD moved during it, or something uncommitted outside briefs_subdir before it) — None
    # when it was. Both None when the branch leg did not run. No verdict reads either.
    branch_sha: Optional[str] = None
    branch_tree_why: Optional[str] = None
    # [ORCH-UNIT-RELATED-1] what the branch leg ran, when run_pre_merge_gates handed a diff to a repo whose related set
    # is computable: "related 3/1543" | "full 1543" | "none" (no unit file relates; nothing ran). `scope_reason` is the
    # why (the full-suite trigger, or how the set was made); `related_files` the set; `branch_cmd` the command run.
    # All None/() on every other call — today's full suite, said nowhere.
    scope: Optional[str] = None
    scope_reason: Optional[str] = None
    related_files: tuple = ()
    branch_cmd: Optional[str] = None
    # [ORCH-FULLGATE-WT-FSDENY-1] G-B1: {newly-failing file: its first ≤5 error lines from the whole-suite run that
    # named it} — written to the unit-log entry as `confirm_errors`. None ⇒ no file was newly failing.
    confirm_errors: Optional[dict] = None
    # [ORCH-REPEAT-FLAKE-1] ((file, routes in the window, first seen), …) for each flaky file the ledger has seen from
    # FLAKE_REPEAT_AT or more routes in FLAKE_REPEAT_WINDOW_DAYS, this one included. () when none; no verdict reads it.
    repeat_flakes: tuple = ()
    # [GATE-OVERLOAD-CLASSIFY-1] overload_judgement of this gate's newly-failing files (None ⇒ not engaged, or
    # ORCH_OVERLOAD=off); [GATE-OVERLOAD-RERUN-1] its `request`, or a re-gate's `rerun`. Written to the unit log.
    overload: Optional[dict] = None

    @property
    def clock(self) -> Optional[ClockViolation]:
        """[GATE-CLOCK-1] the first implausible leg this gate measured NOW — branch, baseline,
        confirm. A cached baseline carries no clocks and is never judged."""
        return next((r.clock for r in (self.branch, self.baseline, self.confirm)
                     if r is not None and r.clock is not None), None)

    @property
    def collection(self) -> Optional[str]:
        """`baseline merge-base abc1234: 6 files/79 tests, 2 failed → branch route-br:
        6 files/81 tests, 2 failed, 24.1s` — the [ORCH-2] shape, both sides declared.
        [ORCH-6] AC-O6-06: a confirmed flake is named here too, so it reaches FINAL STATUS
        on the PASS path (where flakes alone land) as well as the FAIL path."""
        if self.scope == "none":
            return self.detail   # [ORCH-UNIT-RELATED-1] nothing ran, and why
        if self.signal == UNIT_REUSED_SIGNAL:   # [ORCH-ROUTE-TIME-1] T-1: nothing ran here; the preflight's run vouched
            return f"{self.scope} files — {self.detail}"
        if not self.ran or self.branch is None:
            return None
        base = self.baseline.describe if self.baseline else (self.baseline_note or "not measured")
        if self.baseline is not None and self.baseline_source:
            base += f" [{self.baseline_source}]"
        s = f"baseline {base} → branch {self.branch.describe}, {self.duration_s:.1f}s"
        if self.flaky_files:
            s += f" | flaky, confirmed in isolation (not blocking): {', '.join(self.flaky_files)}"
        if self.scope:   # [ORCH-UNIT-RELATED-1]
            s += (f" | unit scope: related {self.scope.split(' ', 1)[1]} files ({self.scope_reason})"
                  if self.scope.startswith("related") else f" | unit scope: full suite: {self.scope_reason}")
        return s

    @property
    def tally_note(self) -> Optional[str]:
        """[ORCH-9] AC-O9-03: whichever leg's tallies do not add up to the total its runner
        stated, named. None when both reconcile — or when neither could be checked."""
        notes = [n for n in ((self.branch.tally_note if self.branch else None),
                             (self.baseline.tally_note if self.baseline else None)) if n]
        return "; ".join(notes) or None


# ── suite-output parsing ───────────────────────────────────────────────────────────────
# vitest/jest failing FILES: ` FAIL  src/lib/synth/seed.test.ts > wipe > keeps Patients`
# and the per-file listing ` ❯ src/lib/synth/seed.test.ts (3 tests | 2 failed)`.
# [ORCH-UNIT-FAIL-LABEL-1] F1: both capture what follows, label and all — _unit_strip_project drops it.
_UNIT_VITEST_FAIL_RE = re.compile(r"^\s*(?:❯\s+)?FAIL\s+(.+?)\s*$", re.MULTILINE)
_UNIT_VITEST_FILE_FAILED_RE = re.compile(r"^\s*❯\s+(.+?)\s+\(\d+\s+tests?\s*\|\s*\d+\s+failed", re.MULTILINE)
# [ORCH-UNIT-FAIL-LABEL-1] F1: a vitest workspace prints the project before the path — `|app| ` without colour,
# ` app ` on a coloured background with it (the ANSI strip leaves the bare token: the 219 `['app']` cache entries),
# `[app] ` in a listing. A bare token is a label only when it holds no `/` and a path, not `>` or `[`, follows it.
_UNIT_PROJECT_LABEL_RE = re.compile(r"^(?:\|[^|\s]+\||\[[^\]\s]+\]|[^\s/|\[\]>]+(?=\s+[^\s>\[]))\s+")
# pytest tallies: `2 failed, 1 passed in 0.01s` (-q) or `==== 2 failed, 1 passed in 0.01s ====`.
_UNIT_PYTEST_SUMMARY_RE = re.compile(
    r"^[=\s]*((?:\d+\s+(?:passed|failed|errors?|skipped|deselected|xfailed|xpassed|warnings?)"
    r"(?:,\s*)?)+)\s+in\s+[\d.]+s", re.MULTILINE)
_UNIT_PYTEST_TALLY_RE = re.compile(r"(\d+)\s+(passed|failed|errors?|skipped|deselected|xfailed|xpassed|warnings?)\b")
_UNIT_PYTEST_NO_TESTS_RE = re.compile(r"^[=\s]*no tests ran in [\d.]+s", re.MULTILINE)
_UNIT_PYTEST_COLLECTED_RE = re.compile(r"^\s*collected (\d+) items?", re.MULTILINE)
# `FAILED tests/test_x.py::TestY::test_z - AssertionError` / `ERROR tests/test_x.py`
_UNIT_PYTEST_FAILED_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+?\.py)(?:::|\s|$)", re.MULTILINE)
# [ORCH-UNIT-FAIL-LABEL-1] F2: the failing test itself — `tests/test_x.py::TestY::test_z`
_UNIT_PYTEST_FAILED_TEST_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+?\.py(?:::\S+)?)(?:\s|$)", re.MULTILINE)
# traceback tail `tests/test_x.py:2: AssertionError` — fallback when the short summary is off
_UNIT_PYTEST_TRACEBACK_RE = re.compile(r"^(\S+\.py):\d+:\s+\w", re.MULTILINE)
# non-quiet per-file progress `tests/test_x.py .FF   [100%]` — the only source of a FILE count
_UNIT_PYTEST_PROGRESS_RE = re.compile(r"^(\S+\.py)\s+[.FEsxXpPu]+\s*(?:\[\s*\d+%\])?\s*$", re.MULTILINE)


def _norm_test_path(p: str) -> str:
    """Repo-relative-ish normalisation so the two sides of the comparison are comparable."""
    p = p.strip().strip('"\'')
    while p.startswith("./"):
        p = p[2:]
    return p


def _unit_strip_project(s: str) -> str:
    """[ORCH-UNIT-FAIL-LABEL-1] F1: `s` without a leading vitest project label (`|app| `, `[app] `, `app `)."""
    return _UNIT_PROJECT_LABEL_RE.sub("", s.strip(), count=1)


def _unit_test_file(test: str) -> str:
    """[ORCH-UNIT-FAIL-LABEL-1] F4: the file a failing test id names — `<path> > …` or `<path>::…`."""
    return _norm_test_path(test.split(" > ", 1)[0].split("::", 1)[0].split()[0] if test.strip() else "")


def _unit_is_test_path(p: str) -> bool:
    """[ORCH-UNIT-FAIL-LABEL-1] F3: a repo-relative test path — a `/` in it, and a vitest/jest test suffix or `.py`."""
    return "/" in p and bool(_UNIT_TEST_FILE_RE.search(p) or p.endswith(".py"))


def _unit_is_blind(failures: Optional[int], failing_files) -> bool:
    """[ORCH-UNIT-FAIL-LABEL-1] F3: failures, and a failing set that names no test path or holds a token that is not
    one (`app`, `|app|`) — UNKNOWN: it vouches for nothing."""
    return bool(failures) and (not failing_files or not all(_unit_is_test_path(f) for f in failing_files))


def _parse_unit_summary(raw: str) -> dict:
    """Collection counts + the failing-FILE set from a unit-suite run. Understands the two
    runners this fleet declares in repos.yaml (vitest/jest and pytest). An unrecognised
    runner yields all-None — UNKNOWN, never 0 (§2.4)."""
    text = _ANSI_RE.sub("", raw or "")
    out = {"runner": None, "test_files_total": None, "tests_total": None,
           "tests_passed": None, "failures": None, "tests_skipped": None,
           "tests_todo": None, "tests_expected_fail": None, "tests_xfailed": None,
           "tests_xpassed": None, "failures_source": None, "failing_files": (), "failing_tests": None}

    v = _parse_vitest_summary(text)
    if v["tests_total"] is not None or v["test_files_total"] is not None:
        out["runner"] = "vitest"
        out["test_files_total"] = v["test_files_total"]
        out["tests_total"] = v["tests_total"]
        out["tests_passed"] = v["tests_passed"]
        # [ORCH-8] S1/S2: the failure count is the one vitest STATES. `total - passed` counts
        # skipped and todo as failures — 7288-7267 reads 21 where vitest says 9 — so it is the
        # fallback, used only when there is no `failed` segment to read, and it subtracts the
        # named tallies that are demonstrably not failures.
        t = _parse_vitest_tallies(text)
        out["tests_skipped"] = t["skipped"]
        out["tests_todo"] = t["todo"]
        out["tests_expected_fail"] = t["expected_fail"]  # [ORCH-TALLY-1]
        if t["failed"] is not None:
            out["failures"] = t["failed"]
            out["failures_source"] = "reported"
        elif v["tests_total"] is not None and v["tests_passed"] is not None:
            # [ORCH-TALLY-1] an expected fail is not a failure either.
            out["failures"] = max(0, v["tests_total"] - v["tests_passed"] - (t["expected_fail"] or 0)
                                  - (t["skipped"] or 0) - (t["todo"] or 0))
            out["failures_source"] = "derived"
        fails = [_unit_strip_project(m) for m in _UNIT_VITEST_FAIL_RE.findall(text)]
        files = {_unit_test_file(m) for m in fails}
        files |= {_unit_test_file(_unit_strip_project(m)) for m in _UNIT_VITEST_FILE_FAILED_RE.findall(text)}
        out["failing_files"] = tuple(sorted(f for f in files if f))
        out["failing_tests"] = tuple(sorted({f"{_unit_test_file(m)} > {m.split(' > ', 1)[1]}"
                                             for m in fails if " > " in m}))
        return out

    m = _UNIT_PYTEST_SUMMARY_RE.search(text)
    collected = _UNIT_PYTEST_COLLECTED_RE.search(text)
    if m or collected or _UNIT_PYTEST_NO_TESTS_RE.search(text):
        out["runner"] = "pytest"
        tally = {}
        if m:
            for n, kind in _UNIT_PYTEST_TALLY_RE.findall(m.group(1)):
                tally[kind.rstrip("s") if kind.startswith("error") else kind] = \
                    tally.get(kind.rstrip("s") if kind.startswith("error") else kind, 0) + int(n)
        passed = tally.get("passed", 0)
        # [ORCH-8] S5/AC-O8-07: THIS is the line that decides it — pytest's failure count has
        # always come from its own NAMED tallies, and `other` (skipped/xfailed/xpassed) is
        # folded into the total, never into the failures. The vitest defect does not exist
        # here, so nothing on this path changes but the reporting fields below.
        failed = tally.get("failed", 0) + tally.get("error", 0)
        other = sum(tally.get(k, 0) for k in ("skipped", "xfailed", "xpassed"))
        out["failures"] = failed
        out["failures_source"] = "reported" if m else "derived"
        out["tests_skipped"] = tally.get("skipped") if m else None
        # [ORCH-ADMISSION-PARSER-1] D3: the total below counts them, so the tally must too.
        out["tests_xfailed"] = tally.get("xfailed") if m else None
        out["tests_xpassed"] = tally.get("xpassed") if m else None
        out["tests_passed"] = passed
        out["tests_total"] = int(collected.group(1)) if collected else passed + failed + other
        progress = {_norm_test_path(f) for f in _UNIT_PYTEST_PROGRESS_RE.findall(text)}
        if progress:
            out["test_files_total"] = len(progress)
        files = {_norm_test_path(f) for f in _UNIT_PYTEST_FAILED_RE.findall(text)}
        if not files and failed:
            files = {_norm_test_path(f) for f in _UNIT_PYTEST_TRACEBACK_RE.findall(text)}
        out["failing_files"] = tuple(sorted(f for f in files if f))
        out["failing_tests"] = tuple(sorted({_norm_test_path(t) for t in _UNIT_PYTEST_FAILED_TEST_RE.findall(text)}))
        return out

    return out


def _is_git_work_tree(p: Path) -> bool:
    """True iff p is inside a git working tree. False ⇒ there is no route branch to baseline."""
    if not p.is_dir():
        return False
    r = subprocess.run(f"git -C {shlex.quote(str(p))} rev-parse --is-inside-work-tree",
                       shell=True, capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def _unit_merge_base(repo_path: Path, branch_name: Optional[str]) -> Optional[str]:
    """The commit the branch forked from — `git merge-base <merge_target> <branch>`.

    §2.2: this is the fork point, NOT main's current tip. When main has advanced past the
    fork point, merge-base still returns the fork commit, which is exactly the baseline the
    ruling asks for. Falls back to HEAD when the branch ref is not resolvable here (meta-fire
    worktrees are checked out detached in some lanes)."""
    for rev in [r for r in (branch_name, "HEAD") if r]:
        r = subprocess.run(
            f"git -C {shlex.quote(str(repo_path))} merge-base "
            f"{shlex.quote(MERGE_TARGET)} {shlex.quote(rev)}",
            shell=True, capture_output=True, text=True)
        sha = (r.stdout or "").strip()
        if r.returncode == 0 and re.fullmatch(r"[0-9a-f]{7,40}", sha):
            return sha
    return None


def _link_unit_deps(src: Path, dst: Path, isolated: bool = False) -> list:
    """Symlink the git-ignored dependency paths (and the declared env_file) from the gated
    checkout into the detached baseline worktree, so the baseline runs the same suite the
    branch does. Returns the links created, for teardown. Never reads any file's contents.

    [ORCH-9]: the env_file is linked for PARITY, not for use — the unit suite is no longer run
    through the env-sourcing shell. The branch leg runs in a checkout that has the file on
    disk, so the baseline leg gets one too; whether a repo's own config reads it is the
    repo's decision to make identically on both sides.

    [ORCH-PREFIRE-RUNTIME-1] D3: `isolated` links the env_file alone — the dependency trees are then the
    destination's own (_install_unit_deps)."""
    created = []
    names = [] if isolated else list(UNIT_BASELINE_LINK_PATHS)
    env_name, _ = _gate_env_file(src)
    if env_name:
        names.append(env_name)
    for rel in names:
        s, d = src / rel, dst / rel
        if not s.exists() or d.exists():
            continue
        try:
            d.parent.mkdir(parents=True, exist_ok=True)
            d.symlink_to(s.resolve(), target_is_directory=s.is_dir())
            created.append(d)
        except OSError as e:
            log.warning(f"⚠️  Unit baseline: could not link {rel}: {e}")
    nm = tuple(os.path.realpath(d) for d in created if d.name == "node_modules")
    if nm:   # [ORCH-FULLGATE-WT-FSDENY-1] G-A1: the links this run made — the only paths a vite-fs-deny may name
        _UNIT_LINKED[str(dst)] = tuple(dict.fromkeys(_UNIT_LINKED.get(str(dst), ()) + nm))
    return created


# ── [ORCH-FULLGATE-WT-FSDENY-1] a unit run whose files could not load is not a measurement (Kanban 601) ─────────────
# 2026-11-12: the nightly full gate ran clinical-mp's unit suite in a detached worktree whose node_modules is a
# symlink into the checkout; Vite's server.fs allow-list refused the symlink's real path (`Error: Denied ID
# …/node_modules/pdfjs-dist/…/pdf.worker.min.mjs?url`), 82 files could not even load, and the gate called it
# FAIL(product) — and every baseline measured that way since 2026-11-05 carried them as failing at the base. A unit
# leg's `vite-fs-deny` is evaluated HERE, never in ENV_BLOCK_SIGNALS (the build and SIT gates read that table).
UNIT_LOAD_CHECK_VAR = "ORCH_UNIT_LOAD_CHECK"   # `off` ⇒ no vite-fs-deny signal and no full-gate collection check
UNIT_LOAD_SIGNAL = "vite-fs-deny"
UNIT_ERROR_LINES = 5          # G-B1: a failing file's first error lines kept, each ≤ _GATE_STDERR_LINE_CHARS
_UNIT_DENIED_ID_RE = re.compile(r"^\s*(?:Error: )?Denied ID (\S+)")
_UNIT_FAIL_HEAD_RE = re.compile(r"^\s*(?:❯\s+)?FAIL\s+(.+?)\s*$")
_UNIT_BLOCK_END_RE = re.compile(r"^\s*(?:⎯|Test Files\s|Tests\s|Duration\s|Start at\s|RUN\s+v)")
_UNIT_PYTEST_FAILED_MSG_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+?\.py)(?:::\S+)?\s+-\s+(.+?)\s*$")
_UNIT_ENV_TOKEN_RE = re.compile(r"(?<![\w.])\.env\b")
_UNIT_LINKED: dict = {}       # str(worktree root) → realpaths of the node_modules links _link_unit_deps made there


def _unit_links_forget(dst: Path):
    _UNIT_LINKED.pop(str(dst), None)


def _unit_load_check_on() -> bool:
    return os.environ.get(UNIT_LOAD_CHECK_VAR, "").strip().lower() != "off"


def _unit_load_check_said(where: str) -> bool:
    """G-A4: True when the check runs; else one warning line for this gate, and False."""
    if _unit_load_check_on():
        return True
    log.warning(f"⚠️  {where}: {UNIT_LOAD_CHECK_VAR}=off — the {UNIT_LOAD_SIGNAL} load check and the full gate's "
                f"collection check are SKIPPED (today's verdicts)")
    return False


def _unit_blocks(raw: str):
    """(file or None, line) for every non-blank line of `raw` (ANSI stripped), `file` the test file whose vitest
    `FAIL <file> …` header the line sits under (None outside any block; a header line is its own file's)."""
    cur = None
    for line in _ANSI_RE.sub("", raw or "").splitlines():
        if not line.strip():
            continue
        m = _UNIT_FAIL_HEAD_RE.match(line)
        if m:
            cur = _unit_test_file(_unit_strip_project(m.group(1))) or None
            continue
        if _UNIT_BLOCK_END_RE.match(line):
            cur = None
            continue
        yield cur, line


def _under_path(p: str, root: str) -> bool:
    root = root.rstrip("/")
    return bool(root) and (p == root or p.startswith(root + "/"))


def _unit_load_denied(raw: str, linked_realpaths, root=None) -> tuple:
    """G-A1: ((file, denied path), …), one per file in output order, for each vitest `Denied ID <path>` load error
    (anchored at the line start, `Error: ` optional — never an assertion quoting it) whose path, query string
    stripped, lies under one of `linked_realpaths` and outside `root`. A line under no FAIL header is file `?`."""
    linked = [str(p) for p in (linked_realpaths or ()) if p]
    if not linked or "Denied ID" not in (raw or ""):
        return ()
    out, seen = [], set()
    for f, line in _unit_blocks(raw):
        m = _UNIT_DENIED_ID_RE.match(line)
        if not m:
            continue
        path = m.group(1).split("?", 1)[0]
        if root is not None and _under_path(path, os.path.realpath(str(root))):
            continue
        if not any(_under_path(path, l) for l in linked):
            continue
        key = f or "?"
        if key not in seen:
            seen.add(key)
            out.append((key, m.group(1)))
    return tuple(out)


def _unit_load_said(denied: tuple) -> str:
    """`vite-fs-deny: 82 test file(s) could not load (first: <file> · Denied ID <path>)`."""
    f, p = denied[0]
    return f"{UNIT_LOAD_SIGNAL}: {len(denied)} test file(s) could not load (first: {f} · Denied ID {p})"


def _unit_file_errors(raw: str, elide: Optional[str] = None) -> dict:
    """G-B1: {failing file: its first UNIT_ERROR_LINES error lines} — the lines under its vitest FAIL header(s), or
    pytest's `FAILED <file>::<test> - <message>`; each ≤ _GATE_STDERR_LINE_CHARS. A line naming the env_file (or any
    `.env`) is never kept, only said elided (canon §23.9d, as _gate_fast_death)."""
    out: dict = {}

    def keep(f, line):
        lines = out.setdefault(f, [])
        if len(lines) < UNIT_ERROR_LINES:
            s = line.strip()
            if (elide and elide in s) or _UNIT_ENV_TOKEN_RE.search(s):
                s = f"<a line naming {elide or '.env'}, elided — its values are never logged>"
            lines.append(s[:_GATE_STDERR_LINE_CHARS])
    for f, line in _unit_blocks(raw):
        if f:
            keep(f, line)
    for line in _ANSI_RE.sub("", raw or "").splitlines():
        m = _UNIT_PYTEST_FAILED_MSG_RE.match(line)
        if m:
            keep(_norm_test_path(m.group(1)), m.group(2))
    return out


# [GATE-ERROR-ARCHIVE-1] pytest's `FAILED <file>::<test> - <message>`, the test id kept (as failing_tests names it)
_UNIT_PYTEST_FAILED_TEST_MSG_RE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+?\.py(?:::\S+)?)\s+-\s+(.+?)\s*$")


def _unit_test_errors(raw: str, elide: Optional[str] = None) -> dict:
    """[GATE-ERROR-ARCHIVE-1] {failing test id: its first error line} — the first line under a vitest
    `FAIL <file> > <suite> > <test>` header (the id as failing_tests spells it), or pytest's `FAILED <file>::<test> -
    <message>`; ≤ _GATE_STDERR_LINE_CHARS; a line naming the env_file (or any `.env`) is elided, as _unit_file_errors.
    A file-level header (no ` > `) names no test and is skipped."""
    out: dict = {}

    def said(line: str) -> str:
        s = line.strip()
        if (elide and elide in s) or _UNIT_ENV_TOKEN_RE.search(s):
            return f"<a line naming {elide or '.env'}, elided — its values are never logged>"
        return s[:_GATE_STDERR_LINE_CHARS]
    cur = None
    for line in _ANSI_RE.sub("", raw or "").splitlines():
        if not line.strip():
            continue
        m = _UNIT_FAIL_HEAD_RE.match(line)
        if m:
            head = _unit_strip_project(m.group(1))
            cur = f"{_unit_test_file(head)} > {head.split(' > ', 1)[1]}" if " > " in head else None
            continue
        if _UNIT_BLOCK_END_RE.match(line):
            cur = None
            continue
        if cur and cur not in out:
            out[cur] = said(line)
            continue
        p = _UNIT_PYTEST_FAILED_TEST_MSG_RE.match(line)
        if p:
            out.setdefault(_norm_test_path(p.group(1)), said(p.group(2)))
    return out


def _unit_unloadable(*runs) -> dict:
    """G-A2: {file: denied path} over the given runs' vite-fs-deny files (None runs skipped)."""
    out: dict = {}
    for r in runs:
        for f, p in (getattr(r, "load_denied", None) or ()):
            out.setdefault(f, p)
    return out


def _classify_unit_failure(output: str, repo_path: Path, exit_code: int, linked_realpaths=(), root=None,
                           clock: Optional[ClockViolation] = None) -> GateVerdict:
    """The unit leg's F-20 call: G-A1's vite-fs-deny first (unit legs only; ORCH_UNIT_LOAD_CHECK=off skips it), then
    the shared _classify_gate_failure, unchanged."""
    if _unit_load_check_on():
        denied = _unit_load_denied(output, linked_realpaths, root)
        if denied:
            said = _unit_load_said(denied)
            log.info(f"🔎 F-20 unit gate: signal '{UNIT_LOAD_SIGNAL}' matched — {said}")
            return GateVerdict(GateOutcome.BLOCKED_ENV, "unit", UNIT_LOAD_SIGNAL, said)
    return _classify_gate_failure("unit", output, repo_path, exit_code, clock=clock)


def parse_isolated_deps(filepath: Path) -> bool:
    """[ORCH-PREFIRE-RUNTIME-1] D3: True iff the brief header says '## Isolated deps: true' (case and markdown
    aside). Absent, or 'false' ⇒ the links, unchanged. Any other value is not guessed at: it links, and says so."""
    try:
        m = ISOLATED_DEPS_HEADER.search(filepath.read_text(encoding="utf-8", errors="replace")[:6000])
    except Exception:
        return False
    if not m:
        return False
    value = re.sub(r"[*`]", "", m.group(1)).strip().lower()
    if value not in ("true", "false"):
        log.warning(f"⚠️ '{m.group(0).strip()}' is not 'true' or 'false' — the dependency trees are LINKED")
    return value == "true"


def _install_unit_deps(src: Path, dst: Path) -> tuple[list, Optional[str]]:
    """[ORCH-PREFIRE-RUNTIME-1] D3: build in `dst` its own copy of each dependency tree `src` has — the paths
    _link_unit_deps would otherwise link — from `dst`'s own manifests: `npm ci` beside a node_modules; for
    venv / .venv (the venv repos.yaml's test_cmd activates), `python3 -m venv` and pip from requirements.txt.
    Returns (the trees built, None), or (those built so far, why the next one could not be). A built tree must
    be git-ignored in `dst`: the route lane's `git add -A` would commit it otherwise."""
    built = []
    for rel in UNIT_BASELINE_LINK_PATHS:
        d = dst / rel
        if not (src / rel).exists() or d.exists():
            continue
        if d.name == "node_modules":
            cwd, cmd = d.parent, "npm ci"
            if not (cwd / "package.json").is_file():
                return built, f"{rel}: no package.json in {cwd}"
        elif (dst / "requirements.txt").is_file():
            cwd, cmd = dst, f"python3 -m venv {rel} && {rel}/bin/pip install -q -r requirements.txt"
        else:
            return built, f"{rel}: no requirements.txt in {dst} to build it from"
        try:
            r = _run_tree(cmd, shell=True, capture_output=True, text=True, cwd=str(cwd),
                          timeout=ISOLATED_DEPS_INSTALL_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return built, f"{rel}: `{cmd}` timed out after {ISOLATED_DEPS_INSTALL_TIMEOUT_S}s"
        if r.returncode != 0:
            return built, f"{rel}: `{cmd}` exit {r.returncode}: {((r.stderr or '') + (r.stdout or '')).strip()[-300:]}"
        built.append(d)
        if subprocess.run(["git", "-C", str(dst), "check-ignore", "-q", rel], capture_output=True).returncode != 0:
            return built, f"{rel} is not git-ignored in {dst} — `git add -A` would commit it"
    return built, None


def _describe_built(root: Path, built: list) -> str:
    return ", ".join(f"{d.relative_to(root)} ({'npm ci' if d.name == 'node_modules' else 'venv, pip -r requirements.txt'})"
                     for d in built) or "nothing (the checkout has no dependency tree)"


def _unit_repo_timeout(key: str, default: int) -> int:
    """A per-repo timeout override from config/repos.yaml, or the module default. A value that
    is not a positive integer is ignored loudly rather than silently becoming 0."""
    raw = ACTIVE_REPO_CONFIG.get(key)
    if raw in (None, ""):
        return default
    try:
        v = int(raw)
    except (TypeError, ValueError):
        v = 0
    if v <= 0:
        log.warning(f"⚠️  Unit gate: repos.yaml {key}={raw!r} is not a positive integer — using {default}s")
        return default
    return v


def _full_gate_unit_timeout() -> int:
    """[FULLGATE-UNIT-BUDGET-1] The full gate's unit-leg budget: `full_gate_unit_timeout_s`, else the baseline
    budget it used before (`baseline_timeout_s`, else UNIT_BASELINE_TIMEOUT). A bad value falls back loudly."""
    return _unit_repo_timeout(FULL_GATE_UNIT_TIMEOUT_KEY,
                              _unit_repo_timeout(UNIT_BASELINE_TIMEOUT_KEY, UNIT_BASELINE_TIMEOUT))


def _unit_suite_timeout(ref: str) -> int:
    """[ORCH-5] AC-O5-03 — the two legs have SEPARATE budgets, and `ref` is already the leg
    identifier this function's caller receives, so no call site has to carry a number.

    The baseline leg's default is deliberately the generous one (30 min vs 15): it runs in a
    fresh detached worktree, and on clinical-mp the same `npm test` that fits in 900s on the
    warm checkout did not fit there. Both are per-repo configurable."""
    if str(ref or "").startswith(UNIT_BASELINE_REF_PREFIX):
        return _unit_repo_timeout(UNIT_BASELINE_TIMEOUT_KEY, UNIT_BASELINE_TIMEOUT)
    if str(ref or "").startswith(UNIT_CONFIRM_REF_PREFIX):
        return _unit_repo_timeout(UNIT_CONFIRM_TIMEOUT_KEY, UNIT_CONFIRM_TIMEOUT)
    return _unit_repo_timeout(UNIT_TIMEOUT_KEY, UNIT_GATE_TIMEOUT)


def _run_unit_suite(cmd: str, cwd: Path, ref: str, timeout: Optional[int] = None) -> UnitSuiteRun:
    """Run `cmd` once and report what it collected. Never raises.

    `timeout` defaults to the budget for this leg (see _unit_suite_timeout); the parameter
    exists so a caller can be explicit, not so the derivation can be bypassed."""
    started = time.time()
    c0 = _leg_clocks()   # [GATE-CLOCK-1] judged by the caller, which knows the leg kind
    budget = timeout or _unit_suite_timeout(ref)
    try:
        # [ORCH-9] S2/S3: NOT _gate_shell_cmd. The declared env_file belongs to the BUILD and
        # SIT gates, which run the app's own toolchain and need its configuration. The unit
        # suite is the opposite case: clinical-mp's vite.config.ts sets `envDir: false` under
        # VITEST expressly to keep the developer .env out of the unit tests (RED-1), and
        # src/lib/llm/__tests__/env-isolation.test.ts asserts those keys are absent from
        # process.env (RED-4). [ORCH-3] inherited the gate-shell convention here without a
        # decision, so `set -a; . ./.env; set +a` exported exactly the keys that test forbids
        # — and the gate then failed the repo for it. Measured at e837cbe, the same seven
        # files back to back: sourced ⇒ 29 failed | 93 passed (122); not sourced ⇒ 3 failed |
        # 119 passed (122). 26 failures, on 6 files, that belonged to the gate and not to the
        # code. The gate must measure the suite the repo runs, not a different one.
        r = _run_tree(cmd, shell=True, capture_output=True,
                      text=True, cwd=str(cwd), timeout=budget)
        raw = (r.stdout or "") + "\n" + (r.stderr or "")
        parsed = _parse_unit_summary(raw)
        # [ORCH-FULLGATE-WT-FSDENY-1] G-B1: the evidence comes from the WHOLE output, before the cap below
        linked = _UNIT_LINKED.get(str(cwd), ())
        try:
            evidence = {"load_denied": _unit_load_denied(raw, linked, cwd), "linked_realpaths": linked,
                        "file_errors": _unit_file_errors(raw, _gate_env_file(Path(cwd))[0]),
                        "test_errors": _unit_test_errors(raw, _gate_env_file(Path(cwd))[0])}   # GATE-ERROR-ARCHIVE-1
        except Exception as e:   # evidence only: a parse that raises costs the evidence, never the run
            log.warning(f"⚠️  Unit run {ref}: load/error evidence not read ({type(e).__name__}: {e})")
            evidence = {"linked_realpaths": linked}
        return UnitSuiteRun(ref=ref, exit_code=r.returncode, duration_s=time.time() - started,
                            output=raw[-20000:], clocks=(c0, _leg_clocks()),
                            stderr_head=(r.stderr or "")[:GATE_STDERR_HEAD_CHARS], **parsed, **evidence)
    except subprocess.TimeoutExpired:
        return UnitSuiteRun(ref=ref, exit_code=-1, duration_s=time.time() - started,
                            error="timeout", output="timeout", clocks=(c0, _leg_clocks()))
    except Exception as e:
        return UnitSuiteRun(ref=ref, exit_code=-1, duration_s=time.time() - started,
                            error=str(e), output=str(e), clocks=(c0, _leg_clocks()))


def _run_unit_baseline(repo_path: Path, sha: str, cmd: str, timeout: Optional[int] = None) -> UnitSuiteRun:
    """Measure the baseline on `sha` in a DETACHED worktree. `timeout`: _run_unit_suite's (None: the leg's own budget).

    brief §4 STOP trigger 1: a clinical-mp route may be live in that repo while this runs.
    `git worktree add --detach` touches neither the live working tree nor any branch — it
    writes only to .git/worktrees/ — so the concurrent route is undisturbed. The worktree is
    removed and pruned afterwards; the symlinked dependency dirs are unlinked FIRST so the
    teardown can never reach into the live checkout."""
    ref = f"merge-base {sha[:7]}"
    with tempfile.TemporaryDirectory(prefix=UNIT_BASELINE_WORKTREE_PREFIX) as td:
        wt = Path(td) / "wt"
        add = subprocess.run(
            f"git -C {shlex.quote(str(repo_path))} worktree add --detach "
            f"{shlex.quote(str(wt))} {shlex.quote(sha)}",
            shell=True, capture_output=True, text=True)
        if add.returncode != 0:
            log.error(f"⛔ Unit baseline: detached worktree at {sha[:7]} failed: {(add.stderr or '').strip()[-300:]}")
            return UnitSuiteRun(ref=ref, exit_code=-1, error="baseline-worktree-failed",
                                output=(add.stderr or "")[-2000:])
        links = []
        try:
            links = _link_unit_deps(repo_path, wt, isolated=ISOLATED_DEPS)
            if not ISOLATED_DEPS:
                log.info(f"🧬 Unit baseline: measuring {ref} in a detached worktree "
                         f"({len(links)} dependency path(s) linked)")
                return _run_unit_suite(cmd, wt, ref, **({"timeout": timeout} if timeout else {}))
            # [ORCH-PREFIRE-RUNTIME-1] D3: the merge base's own trees, from its own lockfile — never the route's.
            built, why = _install_unit_deps(repo_path, wt)
            if why:
                log.error(f"⛔ Unit baseline: isolated deps at {sha[:7]} could not be built: {why}")
                return UnitSuiteRun(ref=ref, exit_code=-1, error="baseline-deps-install-failed", output=why[-2000:])
            log.info(f"🧬 Unit baseline: measuring {ref} in a detached worktree "
                     f"(isolated deps — built its own {_describe_built(wt, built)})")
            return _run_unit_suite(cmd, wt, ref, **({"timeout": timeout} if timeout else {}))
        finally:
            _unit_links_forget(wt)
            for d in links:
                try:
                    d.unlink()
                except OSError:
                    pass
            subprocess.run(f"git -C {shlex.quote(str(repo_path))} worktree remove --force {shlex.quote(str(wt))}",
                           shell=True, capture_output=True)
            subprocess.run(f"git -C {shlex.quote(str(repo_path))} worktree prune",
                           shell=True, capture_output=True)


# ── flake-vs-regression confirmation (S7-CORE-9 [ORCH-6]) ─────────────────────────────
# decision 1/2: a verdict is only as good as its evidence, and isolation is the
# discriminator — a newly-failing file that passes ALONE was order/load-dependent on the
# whole-suite run, not broken by this branch. This does not touch `test_cmd` itself (that
# stays whole, [ORCH-5] decision 4) — only the CONFIRMATION leg is narrowed, and only to
# the exact suspect set.
def _unit_confirm_cmd(test_cmd: str, files: tuple) -> str:
    """[ORCH-6] AC-O6-01: the runner invoked on EXACTLY `files` — no other file.

    Appending the files naively is not enough when `test_cmd` itself already carries a
    trailing directory argument (this repo's own `pytest -q tests/`): that argument would
    keep collecting the whole suite alongside the files we asked for, which is not
    isolation. A trailing bare-directory token (one that ends in `/`) is dropped before the
    files are appended; anything else is left alone, which is exactly right for the fleet's
    other declared shape — a bare `npm test` / `pytest` with no path argument.

    `npm`/`yarn`/`pnpm` need `--` to forward args through the package-script layer to the
    underlying runner (vitest/jest); a direct runner invocation does not.
    """
    quoted = " ".join(shlex.quote(f) for f in files)
    stripped = re.sub(r"\s+\S*/\s*$", "", test_cmd)
    last_segment = re.split(r"&&|;|\|\|", stripped)[-1].strip()
    sep = " -- " if re.match(r"(npm|yarn|pnpm)\b", last_segment) else " "
    return f"{stripped}{sep}{quoted}"


UNIT_GATE_WORKERS_KEY = "unit_gate_max_workers"   # [ORCH-UNIT-GATE-WORKERS-1] in the repo's config/repos.yaml block
UNIT_GATE_WORKERS_VAR = "ORCH_UNIT_GATE_MAX_WORKERS"  # `off` ⇒ no cap (today's vitest default); a whole number overrides


def _unit_gate_workers(repo_path: Path, test_cmd: str) -> tuple:
    """[ORCH-UNIT-GATE-WORKERS-1] (n, why) — the worker cap for the route gate's unit branch leg, or (None, why).
    Gate evidence (sit-archive/orchestrator-unit-log.json, 2026-11-29…12-12): 666 of 761 kept flake errors were
    per-test timeouts in the related run at vitest's default workers (cores − 1 = 23 jsdom workers on a 24-core,
    26 GB box), e.g. k6's branch leg 759 s against a 119 s median; every one passed alone. The cap applies only to a
    plain vitest run (_unit_list_cmd reads it) in a repo that sets `unit_gate_max_workers`; nothing else changes."""
    env = (os.environ.get(UNIT_GATE_WORKERS_VAR) or "").strip().lower()
    if env == "off":
        return None, f"{UNIT_GATE_WORKERS_VAR}=off"
    raw = env or ACTIVE_REPO_CONFIG.get(UNIT_GATE_WORKERS_KEY)
    if raw in (None, ""):
        return None, f"no {UNIT_GATE_WORKERS_KEY} for this repo"
    try:
        n = int(str(raw))
    except ValueError:
        return None, f"{UNIT_GATE_WORKERS_KEY} {raw!r} is not a whole number"
    if n < 1:
        return None, f"{UNIT_GATE_WORKERS_KEY} {n} is below 1"
    listed, why = _unit_list_cmd(repo_path, test_cmd)
    if listed is None:
        return None, f"not a plain vitest run ({why})"
    return n, (f"{UNIT_GATE_WORKERS_VAR}" if env else f"{UNIT_GATE_WORKERS_KEY} in config/repos.yaml")


def _unit_gate_branch_cmd(repo_path: Path, test_cmd: str, files: tuple) -> str:
    """[ORCH-UNIT-GATE-WORKERS-1] the route gate's related branch command: _unit_confirm_cmd, with `--maxWorkers=n`
    after the files when _unit_gate_workers gives n. One log line says which."""
    cmd = _unit_confirm_cmd(test_cmd, files)
    n, why = _unit_gate_workers(repo_path, test_cmd)
    if n is None:
        log.info(f"🧮 Unit gate workers: vitest default — {why}")
        return cmd
    log.info(f"🧮 Unit gate workers: capped at {n} — {why}")
    return f"{cmd} --maxWorkers={n}"


# [UNIT-CONFIRM-WORKERS-1] S7-CORE-85 Lane ORCH4 (EOS-1; George 2026-12-16 09:42 ET "agree with the rest of the recs" —
# rec "yes, capped at 8 workers"): the confirmation leg (_unit_confirm_new_files: route gate and full gate) re-ran every
# suspect at vitest's default workers (cores − 1 = 23 on this box) while the route gate's branch leg is capped at 8
# (`unit_gate_max_workers`); 20 suspects re-ran 20-wide on a machine already loaded (OVL1 OPEN ITEMS 2). With
# `unit_confirm_max_workers: n` in the repo's block, a plain vitest confirmation run gets `--maxWorkers=n` after its
# files; no key / ORCH_UNIT_CONFIRM_MAX_WORKERS=off ⇒ today's command. The overload re-run's workers
# (`overload_rerun_workers`, default 1) never exceed this cap.
UNIT_CONFIRM_WORKERS_KEY = "unit_confirm_max_workers"
UNIT_CONFIRM_WORKERS_VAR = "ORCH_UNIT_CONFIRM_MAX_WORKERS"   # `off` ⇒ no cap; a whole number overrides the key


def _unit_confirm_workers(repo_path: Path, test_cmd: str) -> tuple:
    """[UNIT-CONFIRM-WORKERS-1] (n, why) — the confirmation leg's worker cap, or (None, why)."""
    env = (os.environ.get(UNIT_CONFIRM_WORKERS_VAR) or "").strip().lower()
    if env == "off":
        return None, f"{UNIT_CONFIRM_WORKERS_VAR}=off"
    raw = env or ACTIVE_REPO_CONFIG.get(UNIT_CONFIRM_WORKERS_KEY)
    if raw in (None, ""):
        return None, f"no {UNIT_CONFIRM_WORKERS_KEY} for this repo"
    try:
        n = int(str(raw))
    except ValueError:
        return None, f"{UNIT_CONFIRM_WORKERS_KEY} {raw!r} is not a whole number"
    if n < 1:
        return None, f"{UNIT_CONFIRM_WORKERS_KEY} {n} is below 1"
    listed, why = _unit_list_cmd(repo_path, test_cmd)
    if listed is None:
        return None, f"not a plain vitest run ({why})"
    return n, (f"{UNIT_CONFIRM_WORKERS_VAR}" if env else f"{UNIT_CONFIRM_WORKERS_KEY} in config/repos.yaml")


def _unit_confirm_capped_cmd(repo_path: Path, test_cmd: str, files: tuple) -> str:
    """[UNIT-CONFIRM-WORKERS-1] the confirmation command: _unit_confirm_cmd, with `--maxWorkers=n` after the files when
    _unit_confirm_workers gives n. One log line says which."""
    cmd = _unit_confirm_cmd(test_cmd, files)
    n, why = _unit_confirm_workers(repo_path, test_cmd)
    if n is None:
        log.info(f"🧮 Unit confirm workers: vitest default — {why}")
        return cmd
    log.info(f"🧮 Unit confirm workers: capped at {n} — {why}")
    return f"{cmd} --maxWorkers={n}"


def _unit_confirm_new_files(repo_path: Path, test_cmd: str, ref_label: str,
                            new_files: tuple, tests: Optional[tuple] = None) -> tuple:
    """[ORCH-6] decisions 2 & 4 — re-run exactly `new_files`, alone, on the branch checkout.

    Returns (flakes, regressions, confirm_run). `flakes` is None iff the confirmation pass
    itself could not be performed (timeout, runner error, no parseable summary) — that is
    BLOCKED(environment), never a verdict about the files; the caller tells the two apart by
    checking `flakes is None`, not by inspecting `confirm_run`.

    [ORCH-UNIT-FAIL-LABEL-1] F4: `tests` given ⇒ the verdict is over those TESTS (their files are `new_files`): a
    test still failing alone is a regression, one passing alone a flake. A run that fails but names no test cannot
    say which — None, as unmeasurable."""
    cmd = _unit_confirm_capped_cmd(repo_path, test_cmd, new_files)   # [UNIT-CONFIRM-WORKERS-1]
    ref = f"{UNIT_CONFIRM_REF_PREFIX} {ref_label}"
    run = _run_unit_suite(cmd, repo_path, ref)
    if run.error or run.runner is None or run.failures is None:
        # [ORCH-HANDBACK-SILENT-PASS] P-SAY: exactly one verdict line per engagement, on every path.
        log.error(f"🛡 unit-confirm: BLOCKED — confirmation-unmeasurable: "
                  f"{run.error or run.collection or 'no parseable summary'} ({', '.join(new_files)})")
        return None, None, run
    if tests is not None:
        if run.failures and not run.failing_tests:
            log.error(f"🛡 unit-confirm: BLOCKED — confirmation-unmeasurable: {run.failures} failure(s) alone, no "
                      f"failing test named ({', '.join(new_files)})")
            return None, None, run
        still = set(run.failing_tests or ()) & set(tests)
        flakes, regressions = tuple(sorted(set(tests) - still)), tuple(sorted(still))
        if regressions:
            log.error(f"🛡 unit-confirm: FAIL — test(s) still failing alone: {'; '.join(regressions)}; "
                      f"flaky: {'; '.join(flakes) or '(none)'}")
        else:
            log.info(f"🛡 unit-confirm: CLEAN — every extra failing test passed alone (flaky): {'; '.join(flakes)}")
        return flakes, regressions, run
    still_failing = set(run.failing_files) & set(new_files)
    flakes = tuple(sorted(set(new_files) - still_failing))
    regressions = tuple(sorted(still_failing))
    if regressions:
        log.error(f"🛡 unit-confirm: FAIL — still failing alone: {', '.join(regressions)}; "
                  f"flaky: {', '.join(flakes) or '(none)'}")
    else:
        log.info(f"🛡 unit-confirm: CLEAN — every newly-failing file passed alone (flaky): {', '.join(flakes)}")
    return flakes, regressions, run


# ── [GATE-OVERLOAD-CLASSIFY-1] · [GATE-OVERLOAD-RERUN-1] · [GATE-OVERLOAD-CENSUS-1] (S7-CORE-85 Lane ORCH3) ──────────
# Evidence (sit-archive/orchestrator-unit-log.json read-only 2026-12-15, clinical-mp route gates 2026-11-19…12-15): 40
# runs had 6+ newly-failing files; in 39 of them 60 % or more of those files failed on a timeout line ("Test timed out in
# …"), and 10 ended FAIL(product) on 1–9 files still failing in the confirmation leg — which re-runs every suspect in ONE
# run at vitest's default workers (_unit_confirm_cmd) on the same loaded machine. Their route logs carry
# `🛡 clock-plausibility: SLOW` on the branch leg (e.g. unit-branch 627.7 s > 5 × median 103.4 s, 2026-12-04 18:03).
# OVERLOADED (overload_judgement, pure): at least `overload_min_files` newly-failing files the branch did not change, at
# least `overload_timeout_share` of the newly-failing files on a timeout line, AND load evidence — a leg SLOW
# (canon_assert.clock_slow_note over the history _judge_leg reads) or judged IMPLAUSIBLE by _judge_leg, or heavy.lock
# held by another process at the leg's end.
# All three or it is not OVERLOADED. One `🏋 overload:` line per engaged gate (a red with a newly-failing file); the
# judgement rides the unit-log entry (`overload`) and sit-archive/overload-runs.json (newest OVERLOAD_RUNS_KEEP).
# The judgement alone changes no verdict (CLASSIFY-1). RERUN-1, only where the repo sets `overload_rerun: true` (absent ⇒
# off; ORCH_OVERLOAD_RERUN=off ⇒ off everywhere): an OVERLOADED route red that would be `regression` or
# `confirmation-unmeasurable` is BLOCKED(environment) `overloaded` instead, with a re-run request; the daemon's existing
# one automatic gates-only re-check (`## Re-gate of:`) then runs ONLY those files, at `overload_rerun_workers` (default 1)
# workers, and that run is the verdict: a file failing there is FAIL(product) `regression`; a run that cannot measure is
# BLOCKED(environment); all passing is PASS with the files named flaky. A re-gate never asks for another re-run, and a
# re-gate whose tree is not the requested tree runs the normal gate (said). ORCH_OVERLOAD=off ⇒ no judgement at all.
OVERLOAD_VAR = "ORCH_OVERLOAD"                         # `off` ⇒ no judgement, no line, nothing recorded
OVERLOAD_MIN_FILES_KEY = "overload_min_files"
OVERLOAD_MIN_FILES = 6
OVERLOAD_TIMEOUT_SHARE_KEY = "overload_timeout_share"
OVERLOAD_TIMEOUT_SHARE = 0.6
OVERLOAD_RERUN_KEY = "overload_rerun"                  # `true` in the repo's config/repos.yaml block; absent ⇒ off
OVERLOAD_RERUN_VAR = "ORCH_OVERLOAD_RERUN"             # `off` ⇒ never, whatever the repo says
OVERLOAD_RERUN_WORKERS_KEY = "overload_rerun_workers"
OVERLOAD_RERUN_WORKERS = 1
OVERLOAD_RUNS_FILE = "overload-runs.json"              # sit-archive/: OVERLOADED runs, re-run requests and results
OVERLOAD_RUNS_KEEP = 50
OVERLOAD_SIGNAL = "overloaded"
OVERLOAD_RERUN_REF_PREFIX = "overload-rerun"           # not a confirm / baseline prefix: the branch leg's budget
OVERLOAD_LINE = "🏋 overload:"                          # == flake_census._OVERLOAD_LINE (test-asserted)
_OVERLOAD_TIMEOUT_RE = re.compile(r"timed out|timeout", re.IGNORECASE)   # == flake_census._TIMEOUT (test-asserted)
HEAVY_LOCK_VAR = "HEAVY_LOCK"                          # the heavy-leg runner's own variable
HEAVY_LOCK_DEFAULT = Path.home() / "_eos" / "s7core59" / "heavy.lock"   # the lanes' lock (_machine_note's waiters dir)


def _overload_on() -> bool:
    return os.environ.get(OVERLOAD_VAR, "").strip().lower() != "off"


def _overload_settings() -> tuple:
    """(min files, timeout share) — the repo's keys when they are a whole number ≥ 1 / a fraction in (0, 1], else the
    defaults."""
    n, s = ACTIVE_REPO_CONFIG.get(OVERLOAD_MIN_FILES_KEY), ACTIVE_REPO_CONFIG.get(OVERLOAD_TIMEOUT_SHARE_KEY)
    try:
        n = int(str(n)) if n not in (None, "") else OVERLOAD_MIN_FILES
    except ValueError:
        n = OVERLOAD_MIN_FILES
    try:
        s = float(str(s)) if s not in (None, "") else OVERLOAD_TIMEOUT_SHARE
    except ValueError:
        s = OVERLOAD_TIMEOUT_SHARE
    return (n if n >= 1 else OVERLOAD_MIN_FILES), (s if 0 < s <= 1 else OVERLOAD_TIMEOUT_SHARE)


def _overload_rerun_on() -> tuple:
    """(on, why) — RERUN-1's switch: ORCH_OVERLOAD_RERUN=off wins; else the repo's `overload_rerun: true`."""
    if os.environ.get(OVERLOAD_RERUN_VAR, "").strip().lower() == "off":
        return False, f"{OVERLOAD_RERUN_VAR}=off"
    if str(ACTIVE_REPO_CONFIG.get(OVERLOAD_RERUN_KEY, "")).strip().lower() in ("true", "1", "yes", "on"):
        return True, f"{OVERLOAD_RERUN_KEY}: true in config/repos.yaml"
    return False, f"no `{OVERLOAD_RERUN_KEY}: true` for {ACTIVE_REPO_NAME} in config/repos.yaml"


def _own_ancestry(pid: int = 0) -> set:
    """This process and its ancestors (/proc/<pid>/stat), as the heavy-leg runner reads its ancestors."""
    pid, seen = pid or os.getpid(), set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
            pid = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return seen


def _heavy_lock_holders(lock: Optional[Path] = None, proc_locks: Path = Path("/proc/locks")) -> tuple:
    """The pids holding an flock on heavy.lock now — waiters excluded, and this process and its ancestors excluded (a
    leg run under the heavy-leg runner is not its own load). () when the lock or the table cannot be read.
    Read-only."""
    lock = Path(lock or os.environ.get(HEAVY_LOCK_VAR) or HEAVY_LOCK_DEFAULT)
    try:
        st = os.stat(lock)
        table = Path(proc_locks).read_text()
    except OSError:
        return ()
    key = "%02x:%02x:%d" % (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino)
    mine, out = _own_ancestry(), []
    for line in table.splitlines():
        f = line.split()
        if "->" in f:
            continue
        if len(f) >= 6 and f[1] == "FLOCK" and f[5] == key and f[4].isdigit() and int(f[4]) not in mine:
            out.append(int(f[4]))
    return tuple(sorted(set(out)))


def _leg_load_said(kind: str, clocks: Optional[tuple], archive: Path, files: Optional[int] = None) -> Optional[str]:
    """`SLOW <note>` for a leg (canon_assert.clock_slow_note against the history _judge_leg reads) — pure: nothing
    recorded, nothing logged. Call it BEFORE _judge_leg (which records the leg). None: not measured, or not slow. An
    IMPLAUSIBLE leg is _judge_leg's own verdict (the run's `.clock`), read by the caller — this is no control."""
    if clocks is None:
        return None
    start, end = clocks
    slow = clock_slow_note(kind, start, end, _gate_durations_history(archive, kind, files))
    return f"SLOW {slow}" if slow else None


def _file_timed_out(f: str, run: Optional["UnitSuiteRun"]) -> bool:
    """Did file `f` fail on a timeout line in `run` — one of its first error lines (file_errors) or one of its failing
    tests' first lines (test_errors)? No text ⇒ False."""
    if run is None:
        return False
    lines = list((run.file_errors or {}).get(f, ()) or ())
    lines += [v for t, v in (run.test_errors or {}).items() if v and _unit_test_file(t) == f]
    return any(_OVERLOAD_TIMEOUT_RE.search(str(x or "")) for x in lines)


def overload_judgement(files: tuple, run: Optional["UnitSuiteRun"], changed: Optional[tuple], evidence: list,
                       min_files: int = OVERLOAD_MIN_FILES, share: float = OVERLOAD_TIMEOUT_SHARE) -> dict:
    """[GATE-OVERLOAD-CLASSIFY-1] Pure. `files` the newly-failing files, `run` the leg that named them (its error text),
    `changed` the paths the branch changes (None ⇒ unknown: every file counts as unrelated, said), `evidence` the load
    evidence lines. OVERLOADED iff unrelated ≥ min_files AND timeouts ≥ share × files AND evidence."""
    files = tuple(sorted(set(files or ())))
    changed_set = set(changed or ())
    unrelated = tuple(f for f in files if f not in changed_set)
    timeouts = tuple(f for f in files if _file_timed_out(f, run))
    got = round(len(timeouts) / len(files), 2) if files else 0.0
    misses = []
    if len(unrelated) < min_files:
        misses.append(f"{len(unrelated)} unrelated newly-failing file(s) < {min_files}")
    if not files or len(timeouts) < share * len(files):
        misses.append(f"{len(timeouts)} of {len(files)} on a timeout line < {share:g}")
    if not evidence:
        misses.append("no load evidence (no SLOW / IMPLAUSIBLE leg, heavy.lock free)")
    j = {"overloaded": not misses, "files": len(files), "unrelated": len(unrelated), "timeouts": len(timeouts),
         "share": got, "evidence": list(evidence), "min_files": min_files, "min_share": share,
         "diff_known": changed is not None}
    j["why"] = (f"{len(unrelated)} unrelated file(s) of {len(files)} newly failing, {len(timeouts)} on a timeout line "
                f"({got:g} ≥ {share:g}); load: {'; '.join(evidence)}" if not misses else "; ".join(misses))
    if changed is None:
        j["why"] += " (branch diff unknown: every file counted unrelated)"
    return j


def _overload_say(j: dict, where: str) -> None:
    """Exactly one `🏋 overload:` line for an engaged gate."""
    if j.get("overloaded"):
        log.warning(f"{OVERLOAD_LINE} OVERLOADED — {where}: {j['why']}")
    else:
        log.info(f"{OVERLOAD_LINE} not overloaded — {where}: {j['why']}")


def _overload_runs_path(archive: Path) -> Path:
    return Path(archive) / OVERLOAD_RUNS_FILE


def _overload_runs(archive: Path) -> list:
    """The recorded runs, oldest first ([] when none or unreadable)."""
    try:
        got = json.loads(_overload_runs_path(archive).read_text())
    except (OSError, ValueError):
        return []
    return [x for x in got if isinstance(x, dict)] if isinstance(got, list) else []


def _overload_runs_write(archive: Path, runs: list) -> None:
    """Keep the newest OVERLOAD_RUNS_KEEP — never dropping an unused re-run request. Never raises (one warning)."""
    keep = runs[-OVERLOAD_RUNS_KEEP:]
    pending = [r for r in runs[:-OVERLOAD_RUNS_KEEP] if (r.get("request") or {}).get("used") is False]
    try:
        Path(archive).mkdir(parents=True, exist_ok=True)
        tmp = _overload_runs_path(archive).with_suffix(".json.tmp")
        tmp.write_text(json.dumps(pending + keep, indent=1))
        tmp.replace(_overload_runs_path(archive))
    except OSError as e:
        log.warning(f"⚠️  {OVERLOAD_RUNS_FILE} not written ({type(e).__name__}) — the verdict stands")


def _overload_record(archive: Path, rec: dict) -> None:
    runs = _overload_runs(archive)
    runs.append({"at": datetime.now().isoformat(timespec="seconds"), "repo": ACTIVE_REPO_NAME, **rec})
    _overload_runs_write(archive, runs)


def _overload_request_for(archive: Path, branch: str, sha: str) -> Optional[dict]:
    """The newest unused re-run request of (this repo, branch, sha), or None."""
    for r in reversed(_overload_runs(archive)):
        q = r.get("request") or {}
        if (r.get("repo") == ACTIVE_REPO_NAME and q.get("branch") == branch and q.get("sha") == sha
                and q.get("used") is False):
            return r
    return None


def _overload_request_take(archive: Path, rec: dict, result: str) -> None:
    """Mark `rec`'s request used (once, before the re-run's verdict is returned) and record the result."""
    want = rec.get("request") or {}
    runs = _overload_runs(archive)
    for r in runs:
        q = r.get("request") or {}
        if (r.get("at") == rec.get("at") and r.get("repo") == rec.get("repo") and q.get("branch") == want.get("branch")
                and q.get("sha") == want.get("sha")):
            r["request"] = {**q, "used": True, "used_at": datetime.now().isoformat(timespec="seconds"),
                            "result": result}
            break
    _overload_runs_write(archive, runs)


def _overload_rerun_workers() -> int:
    """The re-run's workers: the repo's `overload_rerun_workers` when a whole number ≥ 1, else OVERLOAD_RERUN_WORKERS."""
    raw = ACTIVE_REPO_CONFIG.get(OVERLOAD_RERUN_WORKERS_KEY)
    try:
        n = int(str(raw)) if raw not in (None, "") else OVERLOAD_RERUN_WORKERS
    except ValueError:
        n = OVERLOAD_RERUN_WORKERS
    n = n if n >= 1 else OVERLOAD_RERUN_WORKERS
    cap = ACTIVE_REPO_CONFIG.get(UNIT_CONFIRM_WORKERS_KEY)   # [UNIT-CONFIRM-WORKERS-1] never above the confirm cap
    try:
        return min(n, int(str(cap))) if cap not in (None, "") and int(str(cap)) >= 1 else n
    except ValueError:
        return n


def _overload_rerun_cmd(repo_path: Path, test_cmd: str, files: tuple) -> str:
    """The re-run: exactly `files` (_unit_confirm_cmd), with `--maxWorkers=n` on a plain vitest run (a pytest run
    without -n is serial already)."""
    cmd = _unit_confirm_cmd(test_cmd, files)
    listed, _why = _unit_list_cmd(repo_path, test_cmd)
    return f"{cmd} --maxWorkers={_overload_rerun_workers()}" if listed is not None else cmd


def _overload_reroute(ovl: Optional[dict], files: tuple, label: str, tip: Optional[str], tree_why: Optional[str],
                      repo_path: Path, base_sha: str) -> Optional[str]:
    """[GATE-OVERLOAD-RERUN-1] An OVERLOADED route red that would be `regression` / `confirmation-unmeasurable`: when
    the switch is on (_overload_rerun_on), this is not a re-gate, and the branch leg ran on a commit, put a re-run
    request for `files` on `ovl` (written with the run's record by _finish) and return the detail words; else None,
    said once. Never a verdict by itself: the caller returns BLOCKED(environment) `overloaded`."""
    if not ovl or not ovl.get("overloaded") or not files:
        return None
    on, why = _overload_rerun_on()
    if not on:
        log.info(f"{OVERLOAD_LINE} no re-run — {why}; the gate's own verdict stands")
        return None
    if REGATE is not None:
        log.info(f"{OVERLOAD_LINE} no re-run — this run is itself a re-gate ({getattr(REGATE, 'branch', '?')}@"
                 f"{str(getattr(REGATE, 'sha', '?'))[:7]}); its verdict stands")
        return None
    tree = _git_read("git rev-parse HEAD^{tree}", repo_path) if tip and not tree_why else ""
    if not tree:
        log.info(f"{OVERLOAD_LINE} no re-run — the branch leg's commit or tree cannot be named "
                 f"({tree_why or 'HEAD unreadable'}); the gate's own verdict stands")
        return None
    ovl["request"] = {"branch": label, "sha": tip, "tree": tree, "base": base_sha, "files": list(files),
                      "used": False}
    return (f"OVERLOADED ({ovl['why']}) — {', '.join(files)} get ONE re-run alone at "
            f"{_overload_rerun_workers()} worker(s) in the automatic re-check (## Re-gate of: {label} {tip[:7]}); "
            f"that run is the verdict, a file failing there is FAIL(product)")


def _overload_rerun_gate(repo_path: Path, test_cmd: str, label: str, archive: Path, started: float,
                         archive_path: Optional[Path]) -> Optional["UnitGateOutcome"]:
    """[GATE-OVERLOAD-RERUN-1] In the re-gate of an OVERLOADED red (REGATE, an unused request for its branch and sha,
    HEAD's tree == the requested tree): run ONLY the requested files at the re-run's workers; that run is the verdict —
    a file failing ⇒ FAIL(product) `regression`; no measurement ⇒ BLOCKED(environment); all passing ⇒ PASS, the files
    named flaky. The request is used before the run (one re-run, ever). None ⇒ not such a re-gate: the normal gate."""
    branch, sha = getattr(REGATE, "branch", None), getattr(REGATE, "sha", None)
    if REGATE is None or not _overload_on() or not branch or not sha:
        return None
    rec = _overload_request_for(archive, branch, sha)
    if rec is None:
        return None
    q = rec["request"]
    tree = _git_read("git rev-parse HEAD^{tree}", repo_path)
    files = tuple(q.get("files") or ())
    if not tree or tree != q.get("tree") or not files:
        log.info(f"{OVERLOAD_LINE} re-run not used — this re-gate's tree {(tree or '?')[:7]} is not the OVERLOADED "
                 f"run's tree {str(q.get('tree'))[:7]} ({MERGE_TARGET} moved?) — the normal gate runs")
        return None
    _overload_request_take(archive, rec, "started")
    cmd = _overload_rerun_cmd(repo_path, test_cmd, files)
    log.info(f"🔁 {OVERLOAD_LINE} re-gate of the OVERLOADED red of {q.get('branch')}@{str(q.get('sha'))[:7]} "
             f"({rec.get('at')}): only its {len(files)} file(s), alone — `{cmd}`; this run is the verdict")
    run = _run_unit_suite(cmd, repo_path, f"{OVERLOAD_RERUN_REF_PREFIX} {label}")
    log.info(f"🔁 {OVERLOAD_LINE} re-run — {run.describe}")
    failing = tuple(sorted(set(run.failing_files) & set(files)))
    unmeasurable = (run.error or run.runner is None or run.failures is None or not _unit_is_measurement(run)
                    or (_unit_load_check_on() and bool(run.load_denied))
                    or (bool(run.failures) and not failing))
    run.clock = _judge_leg("unit-overload-rerun", run.clocks, archive, red=bool(unmeasurable or failing),
                           completed=run.error is None, files=len(files))
    ovl = {"overloaded": False, "rerun": {"of": rec.get("at"), "branch": q.get("branch"), "sha": q.get("sha"),
                                          "files": list(files), "cmd": cmd}}
    if unmeasurable:
        why = (run.error or run.collection or "no parseable summary") if not (run.failures and not failing) else \
            f"{run.failures} failure(s) but no requested file named"
        detail = (f"the serial re-run of the OVERLOADED red's file(s) {', '.join(files)} did not measure ({why}) — "
                  f"never PASS, never FAIL(product)")
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment)")
        result, o = "unmeasurable", UnitGateOutcome(passed=False, signal="overload-rerun-unmeasurable", detail=detail,
                                                    env=True, ran=True, branch=run, baseline_source="overload-rerun")
    elif failing:
        passed = tuple(f for f in files if f not in failing)
        detail = (f"unit suite REGRESSED — {', '.join(failing)} failed again alone on the serial re-run after the "
                  f"OVERLOADED run" + (f"; passed alone (flaky, not blocking): {', '.join(passed)}" if passed else "")
                  + " (baseline overload-rerun)")
        log.error(f"⛔ UNIT BASELINE GATE FAILED — {detail}. BLOCKING: branch stays unmerged.")
        result, o = "failed", UnitGateOutcome(passed=False, signal="regression", detail=detail, ran=True, branch=run,
                                              baseline_source="overload-rerun", flaky_files=passed)
        o.confirm_errors = {f: list((run.file_errors or {}).get(f, ())) for f in failing}
    else:
        detail = (f"every file the OVERLOADED run could not clear passed alone on the serial re-run (flaky, not "
                  f"blocking): {', '.join(files)} (baseline overload-rerun)")
        log.info(f"✅ UNIT BASELINE GATE PASSED — {detail}")
        result, o = "passed", UnitGateOutcome(passed=True, ran=True, branch=run, detail=detail,
                                              baseline_source="overload-rerun", flaky_files=files)
    ovl["rerun"]["result"] = result
    o.overload = ovl
    _overload_request_take(archive, rec, result)
    _overload_record(archive, {"kind": "rerun", "run": f"route:{label}", "of": rec.get("at"), "files": list(files),
                               "result": result})
    return _unit_done(o, started, repo_path, archive_path)


# ── the baseline cache (S7-CORE-8 [ORCH-5]) ───────────────────────────────────────────
# The baseline for a commit is immutable, so it is measured ONCE and kept, keyed by that
# commit's SHA. Lives in the sit-archive dir — inside this repo, gitignored (`sit-archive/
# *.json`), alongside orchestrator-unit-log.json. No state leaves the orchestrator repo.
#
# What the key covers, and why: (repo, merge-base SHA, test_cmd). The SHA alone is not
# enough — the same commit measured with a DIFFERENT command is a different measurement, and
# reusing it would be exactly the stale-number lie §2.2 warns about. Change `test_cmd` in
# repos.yaml and every entry for it is a miss, which is correct.
# [ORCH-GATE-COST-1] D2: (repo, merge-base CONTENT KEY, test_cmd) since cache v2 — the content key is the
# commit's tree without briefs_subdir (_unit_content_key), so a merge base that differs from a measured commit
# only by briefs and handbacks hits; any other difference misses. Each entry keeps the `sha` it was measured at.
def _unit_is_measurement(run: Optional[UnitSuiteRun]) -> bool:
    """Did this run yield a measurement at all? The [ORCH-3] predicate, unchanged and now
    named: an error (timeout, worktree failure) or a demonstrably EMPTY collection is not a
    measurement. `None` counts stay UNKNOWN and fall through to the parse check below — a
    pytest `-q` green summary reports no file count, and treating that as zero would turn a
    reporting gap into a false block, which is precisely what [ORCH-2] ruled against."""
    if run is None or run.error:
        return False
    return run.tests_total != 0 and run.test_files_total != 0


def _unit_is_cacheable(run: UnitSuiteRun) -> bool:
    """A baseline with no failure COUNT cannot serve as a baseline — the comparison needs a
    number. Caching one would freeze an unusable entry in place for every later route off
    this base, so it is measured again instead.

    [ORCH-FULLGATE-WT-FSDENY-1] G-A2: nor can a run in which test files could not load (vite-fs-deny) — its failing
    set holds files that never ran, and every later route off this tree would read them as failing at the base."""
    if getattr(run, "load_denied", None) and _unit_load_check_on():
        return False
    return _unit_is_measurement(run) and run.failures is not None


def _unit_cache_file(archive: Path) -> Path:
    return archive / UNIT_BASELINE_CACHE_FILE


def _active_briefs_subdir() -> str:
    """The active repo's briefs_subdir (config/repos.yaml), `briefs` when it names none."""
    return str(ACTIVE_REPO_CONFIG.get("briefs_subdir") or "briefs").strip().strip("/")


def _unit_cache_repo() -> Optional[Path]:
    """The active repo's checkout (repos.yaml project_dir) — where a cache call that names no repo_path reads
    a commit's tree. None when the active repo names none."""
    pd = ACTIVE_REPO_CONFIG.get("project_dir")
    return Path(pd).expanduser() if pd else None


def _unit_content_key(repo_path: Optional[Path], sha: Optional[str],
                      briefs_subdir: Optional[str] = None) -> Optional[str]:
    """[ORCH-GATE-COST-1] D2: the CONTENT key of commit `sha` — sha256 over `git ls-tree -r <sha>` with every
    entry under briefs_subdir removed (each kept entry is mode, type, object and path). Two commits whose trees
    differ only under briefs/ share it; a difference anywhere else — a blob, a mode, a path added, removed or
    renamed — does not. None when `sha` is not a commit readable in `repo_path`: no key is guessed."""
    if not repo_path or not sha:
        return None
    sub = _active_briefs_subdir() if briefs_subdir is None else briefs_subdir
    try:
        r = subprocess.run(["git", "-C", str(repo_path), "ls-tree", "-r", "-z", "--full-tree", f"{sha}^{{commit}}"],
                           capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    kept = [e for e in r.stdout.split(b"\0")
            if e and not _under_subdir(e.split(b"\t", 1)[-1].decode("utf-8", "surrogateescape"), sub)]
    return hashlib.sha256(b"\0".join(kept)).hexdigest()[:32]


def _unit_cache_twins(a: Optional[dict], b: dict) -> dict:
    """[ORCH-GATE-COST-1] D2: two v1 entries whose commits share a content key become ONE v2 entry — the judged
    one, else the newer measurement — carrying both entries' [ORCH-6/7] flaky tallies (they are about files)."""
    if not isinstance(a, dict):
        return b
    keep, other = sorted((a, b), key=lambda e: (_unit_cache_judged(e), str(e.get("measured_at") or "")))[::-1]
    keep = dict(keep)
    files = sorted(set(keep.get("flaky_files") or ()) | set(other.get("flaky_files") or ()))
    seen = {f: dict(v) for f, v in (keep.get("flaky_seen") or {}).items() if isinstance(v, dict)}
    for f, v in (other.get("flaky_seen") or {}).items():
        if not isinstance(v, dict):
            continue
        mine = seen.setdefault(f, {"count": 0, "last_seen": None})
        mine["count"] = (mine.get("count") or 0) + (v.get("count") or 0)
        mine["last_seen"] = max(filter(None, (mine.get("last_seen"), v.get("last_seen"))), default=None)
    if files:
        keep["flaky_files"] = files
    if seen:
        keep["flaky_seen"] = seen
    return keep


def _unit_cache_migrate_v1(entries: dict) -> dict:
    """[ORCH-GATE-COST-1] D2: v1 entries (keyed by SHA) → v2 (keyed by content key), each content key computed
    from the entry's own `sha` in its own repo's checkout (repos.yaml project_dir and briefs_subdir). An entry
    whose commit is unreachable there — or whose repo repos.yaml does not name — is dropped, one line each."""
    try:
        repos = load_repo_config()["repos"]
    except Exception as e:
        log.warning(f"⚠️  Unit baseline cache v1 → v2: repo config unreadable ({e}) — no entry can be keyed")
        repos = {}
    out, dropped, twins = {}, 0, 0
    for old, e in entries.items():
        if not isinstance(e, dict):
            continue
        name, sha, cmd = e.get("repo"), e.get("sha"), e.get("test_cmd")
        cfg = repos.get(name) if isinstance(repos.get(name), dict) else {}
        root = Path(cfg["project_dir"]).expanduser() if cfg.get("project_dir") else None
        ck = _unit_content_key(root, sha, str(cfg.get("briefs_subdir") or "briefs")) if cmd else None
        if not ck:
            where = f"in {root}" if root else f"(repo {name!r} is not in {REPOS_CONFIG_PATH.name})"
            log.warning(f"♻️  Unit baseline cache v1 → v2: entry {old} dropped — commit {str(sha)[:7]} is "
                        f"unreachable {where}")
            dropped += 1
            continue
        key = _unit_cache_key(name, ck, cmd)
        twins += key in out
        out[key] = _unit_cache_twins(out.get(key), dict(e, content_key=ck))
    log.info(f"♻️  Unit baseline cache migrated v1 → v2: {len(out)} entr{'y' if len(out) == 1 else 'ies'} keyed by "
             f"content (non-briefs tree), {twins} merged into a content twin, {dropped} dropped")
    return out


def _unit_cache_write(archive: Path, entries: dict, what: str):
    try:
        archive.mkdir(parents=True, exist_ok=True)
        _unit_cache_file(archive).write_text(
            json.dumps({"version": UNIT_BASELINE_CACHE_VERSION, "entries": entries}, indent=2))
    except OSError as e:
        log.warning(f"⚠️  Unit baseline cache: {what} not written ({e})")


def _unit_cache_load(archive: Path, persist: bool = True) -> dict:
    """The cache's entries. A v1 file is migrated to v2 (D2) — written back when `persist`, so it happens once;
    a read-only reader (the `flaky` report) passes persist=False and writes nothing."""
    f = _unit_cache_file(archive)
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text())
    except (json.JSONDecodeError, IOError, OSError):
        log.warning(f"⚠️  Unit baseline cache unreadable at {f} — treated as empty (it will be rewritten)")
        return {}
    if isinstance(data, dict) and data.get("version") == 1 and isinstance(data.get("entries"), dict):
        entries = _unit_cache_migrate_v1(data["entries"])
        if persist:
            _unit_cache_write(archive, entries, "the v2 migration")
        return entries
    if not isinstance(data, dict) or data.get("version") != UNIT_BASELINE_CACHE_VERSION:
        return {}
    entries = data.get("entries")
    return entries if isinstance(entries, dict) else {}


def _unit_cache_key(repo_name: str, content_key: str, cmd: str) -> str:
    """[ORCH-GATE-COST-1] D2: repo, CONTENT key (no longer the SHA), test_cmd."""
    return f"{repo_name}@{content_key}@{hashlib.md5(cmd.encode()).hexdigest()[:8]}"


def _unit_cache_entry_matches(e: dict, repo_name: str, content_key: str, cmd: str) -> bool:
    """AC-O5-02: an entry is usable only for the tree, repo and command it was measured under —
    [ORCH-GATE-COST-1] D2: the tree is its content key (briefs aside), no longer its SHA alone.
    Checked on the entry itself, not just on the key, so a hand-edited or renamed key cannot
    smuggle a measurement onto the wrong tree."""
    return (isinstance(e, dict) and bool(content_key) and e.get("content_key") == content_key
            and e.get("repo") == repo_name and e.get("test_cmd") == cmd)


def _unit_cache_lookup(archive: Path, repo_name: str, sha: str, cmd: str, repo_path: Optional[Path] = None,
                       content_key: Optional[str] = None, persist: bool = True) -> Optional[dict]:
    """The entry for `sha`'s non-briefs tree (D2), measured at `sha` or at any commit with that tree; None when
    there is none — or when `sha`'s content key cannot be read (repo_path, else the active repo's checkout).
    persist=False: a reader that writes nothing (full-gate --dry-run) — a v1 file is migrated in memory only."""
    ck = content_key or _unit_content_key(repo_path or _unit_cache_repo(), sha)
    if not ck:
        return None
    key = _unit_cache_key(repo_name, ck, cmd)
    e = _unit_cache_load(archive, persist=persist).get(key)
    if not _unit_cache_entry_matches(e, repo_name, ck, cmd):
        return None
    if _unit_is_blind(e.get("failures"), e.get("failing_files")):
        # [ORCH-UNIT-FAIL-LABEL-1] F3: a blind entry is no baseline — not read, not edited; the caller measures
        log.info(f"♻️  Unit baseline: cached entry {key} rejected as BLIND — {e.get('failures')} failure(s), failing "
                 f"set {list(e.get('failing_files') or [])} names no test path (measured at {str(e.get('sha'))[:7]}); "
                 f"not read")
        return None
    return e


def _unit_cache_store(archive: Path, repo_name: str, sha: str, cmd: str, run: UnitSuiteRun,
                      repo_path: Optional[Path] = None, content_key: Optional[str] = None,
                      landed_as: Optional[str] = None, related_files: Optional[tuple] = None):
    """Persist a MEASURED baseline. AC-O5-02: files, tests, failures, duration and the SHA.
    The suite output is deliberately NOT stored — it is only ever used to F-20-classify the
    BRANCH leg, and keeping 20KB per commit forever buys nothing.

    [CONFIG-TRUTH-1] only a leg judged plausible reaches this (BASELINE-TRUST-1 returns first on an
    implausible one), and the entry says so: `clock: "plausible"`. Storing supersedes an unjudged
    entry at the same key; that entry's [ORCH-6/7] flaky tally is about files, not about this
    measurement, so it is carried forward.

    [ORCH-GATE-COST-1] D2: keyed by `sha`'s content key, which the entry records beside `sha` (the commit
    actually measured). A content key that cannot be read leaves the measurement uncached, said.

    [ORCH-BASELINE-REUSE-1] R1: `landed_as` — a landed route's branch run (`sha` the gated tip it measured), stored
    for the commit it landed as; the entry then says so in two additive fields, `measured_as` and `landed_as`.

    [ORCH-UNIT-RELATED-1] `related_files`: a run of those files only (`cmd` is the related command, so the key is not
    the full suite's); the entry says `scope: "related"` and names them. No baseline or full-gate reader takes one."""
    if run.clock is not None:
        return   # BASELINE-TRUST-1: never cached — the field below would be false
    ck = content_key or _unit_content_key(repo_path or _unit_cache_repo(), sha)
    if not ck:
        log.warning(f"⚠️  Unit baseline at {sha[:7]} NOT cached — its content key could not be read "
                    f"(git ls-tree {sha[:7]}); the next route off this tree re-measures")
        return
    archive.mkdir(parents=True, exist_ok=True)
    entries = _unit_cache_load(archive)
    key = _unit_cache_key(repo_name, ck, cmd)
    prior = entries.get(key)
    flaky = ({k: prior[k] for k in ("flaky_files", "flaky_seen") if k in prior}
             if _unit_cache_entry_matches(prior, repo_name, ck, cmd) else {})
    entries[key] = {
        "sha": sha, "content_key": ck, "repo": repo_name, "test_cmd": cmd,
        "measured_at": datetime.now().isoformat(),
        "ref": run.ref, "exit_code": run.exit_code, "duration_s": round(run.duration_s, 2),
        "runner": run.runner, "test_files_total": run.test_files_total,
        "tests_total": run.tests_total, "tests_passed": run.tests_passed,
        "failures": run.failures, "failing_files": list(run.failing_files),
        # [ORCH-UNIT-FAIL-LABEL-1] F2 additive: an entry without it names no test (F4 cannot diff it)
        "failing_tests": None if run.failing_tests is None else list(run.failing_tests),
        # [ORCH-8] ADDITIVE: a reused baseline must reconcile the same way a measured one
        # does. Entries written before this existed simply lack these keys and read as None.
        "tests_skipped": run.tests_skipped, "tests_todo": run.tests_todo,
        "failures_source": run.failures_source,
        "tests_expected_fail": run.tests_expected_fail,   # [ORCH-TALLY-1], additive the same way
        "tests_xfailed": run.tests_xfailed, "tests_xpassed": run.tests_xpassed,   # [ORCH-ADMISSION-PARSER-1]
        # [CONFIG-TRUTH-1] additive: an entry without it predates GATE-CLOCK-1 and was never judged
        "clock": "plausible",
        # [ORCH-BASELINE-REUSE-1] R1 additive: an entry without them was measured as a baseline leg
        **({"measured_as": "route-branch", "landed_as": landed_as} if landed_as else {}),
        **({"scope": "related", "related_files": list(related_files)} if related_files is not None else {}),
        **flaky,
    }
    _unit_cache_write(archive, entries, "the baseline (the next route will re-measure)")


def _unit_cache_judged(e: dict) -> bool:
    """[CONFIG-TRUTH-1] was this entry's clock judged? Only the store writes `clock`, and only after
    GATE-CLOCK-1; an entry without it is a miss, superseded one key at a time as it is needed."""
    return e.get("clock") == "plausible"


def _unit_cache_stale_day(e: dict, now: Optional[datetime] = None) -> Optional[str]:
    """[ORCH-UNIT-CACHE-DAILY-EXPIRY-1] (Kanban 1125, L-412; George 2026-11-30 18:28 ET "agree with all recs") — why a
    cached unit baseline is not today's, or None when it is: an entry measured on an earlier LOCAL day than the gate's
    (a date-dependent test can flip at midnight under a baseline measured yesterday — 592's false FAIL), one with no
    `measured_at`, or one whose `measured_at` cannot be read. Pure: `now` is the gate's clock (default: the local now)."""
    raw = e.get("measured_at")
    if not raw:
        return "it has no measured_at"
    try:
        at = datetime.fromisoformat(str(raw))
    except ValueError:
        return f"its measured_at {str(raw)[:32]!r} cannot be read"
    today = (now or datetime.now()).date()
    if at.date() < today:
        return f"it was measured on {at.date().isoformat()}, an earlier local day than the gate's ({today.isoformat()})"
    return None


def _flake_ledger_note(archive: Path, repo_name: str, route: str, flakes: tuple,
                       now: Optional[datetime] = None) -> tuple:
    """[ORCH-REPEAT-FLAKE-1] Note `flakes` (files a unit gate confirmed flaky) for `route` in the flake ledger and
    return ((file, count, first_seen), …) for those seen by >= FLAKE_REPEAT_AT different routes within
    FLAKE_REPEAT_WINDOW_DAYS (this route included), sorted by file. A route noted twice (a re-gate) counts once;
    sightings older than the window are dropped. An unreadable ledger is never overwritten: one warning, () back.
    Never raises — a ledger problem must not change a gate."""
    if not flakes:
        return ()
    now = now or datetime.now()
    path = archive / FLAKE_LEDGER_FILE
    try:
        data = json.loads(path.read_text()) if path.exists() else {"version": FLAKE_LEDGER_VERSION, "repos": {}}
        if not isinstance(data, dict) or not isinstance(data.get("repos"), dict):
            raise ValueError("not a flake ledger")
    except (OSError, ValueError) as e:
        log.warning(f"⚠️  Unit gate: {path.name} is unreadable ({type(e).__name__}) — left as it is; "
                    f"repeat flakes are not counted this run")
        return ()
    cutoff = now.timestamp() - FLAKE_REPEAT_WINDOW_DAYS * 86400
    files = data["repos"].setdefault(repo_name or "(repo)", {})
    repeats = []
    for f in sorted(set(flakes)):
        seen = []
        for s_ in files.get(f) or ():
            try:
                if datetime.fromisoformat(str(s_.get("at"))).timestamp() >= cutoff:
                    seen.append({"at": str(s_["at"]), "route": str(s_.get("route", ""))})
            except (AttributeError, TypeError, ValueError):
                continue
        if not any(s_["route"] == route for s_ in seen):
            seen.append({"at": now.isoformat(timespec="seconds"), "route": route})
        files[f] = seen
        if len({s_["route"] for s_ in seen}) >= FLAKE_REPEAT_AT:
            repeats.append((f, len({s_["route"] for s_ in seen}), min(s_["at"] for s_ in seen)))
    try:
        archive.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
        tmp.replace(path)
    except OSError as e:
        log.warning(f"⚠️  Unit gate: {path.name} could not be written ({type(e).__name__}) — repeat flakes this run "
                    f"are still named")
    return tuple(repeats)


def _repeat_flake_words(repeats: tuple) -> str:
    """[ORCH-REPEAT-FLAKE-1] One phrase per repeat flake: `<file> flaky in N routes since <first day>`."""
    return "; ".join(f"{f} flaky in {n} routes since {str(first)[:10]}" for f, n, first in repeats)


def _unit_cache_record_flakes(archive: Path, repo_name: str, sha: str, cmd: str, flakes: tuple,
                              repo_path: Optional[Path] = None):
    """[ORCH-6] AC-O6-06: union `flakes` into the ADDITIVE `flaky_files` field on the cached
    baseline entry for `sha` — every existing field (brief §4 STOP trigger 3) is untouched.
    Two routes off the same base naming the same file is exactly the recurrence signal the
    brief asks to make visible, so this ACCUMULATES rather than overwrites. A no-op when
    there is no matching entry to attach to — nothing here invents one.

    [ORCH-7] AC-O7-02: also accumulates a per-file `flaky_seen` count and last-seen
    timestamp, ADDITIVE alongside `flaky_files` — a second, ADDITIVE field, not a
    replacement for it. Entries written before this existed simply lack `flaky_seen`.

    [ORCH-GATE-COST-1] D2: the entry is `sha`'s content key's — the one a content hit read."""
    if not flakes:
        return
    ck = _unit_content_key(repo_path or _unit_cache_repo(), sha)
    if not ck:
        return
    entries = _unit_cache_load(archive)
    key = _unit_cache_key(repo_name, ck, cmd)
    entry = entries.get(key)
    if not _unit_cache_entry_matches(entry, repo_name, ck, cmd):
        return
    entry["flaky_files"] = sorted(set(entry.get("flaky_files") or ()) | set(flakes))
    now = datetime.now().isoformat()
    seen = entry.get("flaky_seen") or {}
    for f in flakes:
        prior = seen.get(f) or {}
        seen[f] = {"count": prior.get("count", 0) + 1, "last_seen": now}
    entry["flaky_seen"] = seen
    _unit_cache_write(archive, entries, "the flaky-file set")


def _unit_cache_store_landed(repo_path: Path, verdict, merged_sha: Optional[str], archive: Path,
                             route_tip: Optional[str] = None):
    """[ORCH-BASELINE-REUSE-1] R1-R4: after a route LANDED, store its gate's branch run as the cached baseline of
    the commit it landed as, so the next route off that tree reads `[cache]` instead of measuring the same tree
    again (290ea → 290eaa: 552.4 s, then 556.2 s on the same 1311 files). Stored only if ALL of R2 hold — (a) a PASS
    with a unit branch run, (b) that leg judged plausible, complete and cacheable, (c) the baseline the gate
    accepted was measured, cached or not needed, (d) no flake and no branch failing file outside that baseline,
    (e) the leg measured commit T and the landing merged T, (f) the merged commit's non-briefs tree is T's,
    (g) no judged entry for that tree yet — else nothing, and one line naming the first that failed.

    Called only after a landing succeeded; never on a conflict or a not-landed route. Never raises and never
    changes the route: any exception is one warning line and nothing stored."""
    m7 = (merged_sha or "?")[:7]
    try:
        cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
        uo = verdict.unit if verdict is not None and verdict.outcome is GateOutcome.PASS else None
        b = uo.branch if uo is not None and uo.ran else None
        base = set(uo.baseline.failing_files) if uo is not None and uo.baseline is not None else set()
        flaky = set(uo.flaky_files) if uo is not None else set()   # [ORCH-ROUTE-TIME-1] T-3
        tip, ck_m, ck_t, why = (uo.branch_sha if uo is not None else None), None, None, None
        if b is None:
            why = ("(a) no unit branch run — " + (f"the unit gate was {uo.signal or 'not run'}" if uo is not None
                                                  else (getattr(verdict, "detail", None) or "no unit gate outcome")))
        elif b.clock is not None:
            why = f"(b) the branch leg's clock is implausible ({b.clock})"
        elif b.error is not None or not _unit_is_cacheable(b):
            why = f"(b) the branch leg is not a cacheable measurement ({b.error or b.collection or 'nothing parsed'})"
        elif uo.related_files:
            # [ORCH-UNIT-RELATED-1] a related-only run vouches for its files, never for the tree: kept as related-only
            ck_m = _unit_content_key(repo_path, merged_sha)
            if ck_m and not uo.flaky_files and not (set(b.failing_files) - base):
                _unit_cache_store(archive, ACTIVE_REPO_NAME, tip or merged_sha, uo.branch_cmd, b, repo_path=repo_path,
                                  content_key=ck_m, landed_as=merged_sha, related_files=uo.related_files)
            log.info(f"♻️  Unit baseline: route branch run NOT cached as a full baseline for {m7} — a related-only run "
                     f"({uo.scope} files); "
                     + ("kept as a related-only entry, which no baseline or full-gate reader takes"
                        if ck_m and not uo.flaky_files and not (set(b.failing_files) - base)
                        else "not kept (a flake, a file outside the baseline, or no content key)"))
            return
        elif uo.baseline_source not in ("measured", "cache", "not-needed"):
            why = (f"(c) the baseline the gate accepted is {uo.baseline_source} — only a measured, cached or "
                   f"not-needed one vouches for the branch run")
        elif set(b.failing_files) - base - flaky:
            why = (f"(d) the branch run fails file(s) the accepted baseline does not: "
                   f"{', '.join(sorted(set(b.failing_files) - base - flaky))}")
        elif flaky and (b.failing_tests is None or b.failures is None or len(b.failing_tests) != b.failures):
            # [ORCH-ROUTE-TIME-1] T-3: the flakes come out by test; a count the tests do not name cannot be split
            why = (f"(d) flaky file(s) {', '.join(sorted(flaky))}: the failure count cannot be split — the branch run "
                   f"names {len(b.failing_tests or ())} of its {b.failures if b.failures is not None else '?'} "
                   f"failure(s)")
        elif not tip or uo.branch_tree_why:
            why = f"(e) the branch leg did not measure a commit — {uo.branch_tree_why or 'no commit recorded'}"
        elif tip != route_tip:
            why = f"(e) the landing merged {(route_tip or '?')[:7]}, not the gated tip {tip[:7]}"
        elif None in (ck_m := _unit_content_key(repo_path, merged_sha), ck_t := _unit_content_key(repo_path, tip)):
            why = f"(f) the content key of {m7 if ck_m is None else tip[:7]} could not be read (git ls-tree)"
        elif ck_m != ck_t:
            why = (f"(f) the merged commit's non-briefs tree is not the gated tip's ({tip[:7]}) — {MERGE_TARGET} "
                   f"gained a non-briefs change between fork and merge")
        elif (prior := _unit_cache_lookup(archive, ACTIVE_REPO_NAME, merged_sha, cmd, content_key=ck_m)) \
                and _unit_cache_judged(prior):
            why = (f"(g) a judged entry already stands for this tree (measured at {str(prior.get('sha'))[:7]}, "
                   f"{str(prior.get('measured_at') or '?')[:19]}) — the first measurement stands")
        if why:
            log.info(f"♻️  Unit baseline: route branch run NOT cached for {m7} — {why}")
            return
        said = ""
        if flaky:
            # [ORCH-ROUTE-TIME-1] T-3: every new failure passed alone — the run is the tree's measurement with the
            # flakes taken out (their tests counted passed, as alone they did), and the flakes go on the entry's tally
            keep = tuple(t for t in b.failing_tests if _unit_test_file(t) not in flaky)
            b = replace(b, failing_files=tuple(sorted(set(b.failing_files) - flaky)), failing_tests=keep,
                        failures=len(keep), failures_source="derived",
                        tests_passed=(None if b.tests_passed is None else b.tests_passed + b.failures - len(keep)))
            said = f"; flaky file(s) taken out of it and recorded as flaky: {', '.join(sorted(flaky))}"
        _unit_cache_store(archive, ACTIVE_REPO_NAME, tip, cmd, b, repo_path=repo_path, content_key=ck_m,
                          landed_as=merged_sha)
        e = _unit_cache_lookup(archive, ACTIVE_REPO_NAME, merged_sha, cmd, content_key=ck_m)
        if not e or e.get("landed_as") != merged_sha:
            log.info(f"♻️  Unit baseline: route branch run NOT cached for {m7} — the cache write did not land "
                     f"(see the warning above)")
            return
        if flaky:
            _unit_cache_record_flakes(archive, ACTIVE_REPO_NAME, merged_sha, cmd, tuple(sorted(flaky)),
                                      repo_path=repo_path)
        log.info(f"♻️  Unit baseline: route branch run cached for {m7} (gated tip {tip[:7]}, non-briefs tree "
                 f"identical) — {b.collection}; the next route off this tree reads it{said}")
    except Exception as e:
        log.warning(f"♻️  Unit baseline: route branch run NOT cached for {m7} — the check raised "
                    f"{type(e).__name__}: {e}; nothing stored")


def _flaky_collect(archive: Path, repo_filter: str = "") -> dict:
    """[ORCH-7] AC-O7-01/02/03: read-only aggregation of every cache entry's flaky data,
    grouped by repo. Never writes. An entry written before `flaky_seen` existed (ORCH-6
    shape) still contributes its files, with `count`/`last_seen` left None — read without
    error rather than crashing (AC-O7-02)."""
    report: dict = {}
    for entry in _unit_cache_load(archive, persist=False).values():
        if not isinstance(entry, dict):
            continue
        repo_name = entry.get("repo")
        if not repo_name or (repo_filter and repo_name != repo_filter):
            continue
        repo_report = report.setdefault(repo_name, {})
        seen = entry.get("flaky_seen") or {}
        for f in (entry.get("flaky_files") or ()):
            row = repo_report.setdefault(f, {"count": None, "last_seen": None})
            stat = seen.get(f)
            if not stat:
                continue
            c = stat.get("count")
            row["count"] = c if row["count"] is None else row["count"] + (c or 0)
            last_seen = stat.get("last_seen")
            if last_seen and (row["last_seen"] is None or last_seen > row["last_seen"]):
                row["last_seen"] = last_seen
    return report


def flaky_report(repo_filter: str = ""):
    """[ORCH-7] the `flaky` subcommand: per repo, every file the confirmation pass has ever
    classified as a flake, how many times, and when it was last seen — most-frequent first.
    AC-O7-01/03/04/05. Read-only: only ever calls `_unit_cache_load` (AC-O7-06)."""
    report = _flaky_collect(SIT_ARCHIVE_DIR, repo_filter)
    if not any(report.values()):
        print("No flakes recorded.")
        return

    print(f"\n{'═'*60}")
    print(f"FLAKY FILES{f' — {repo_filter}' if repo_filter else ''}")
    print(f"{'═'*60}")
    for repo_name in sorted(report):
        files = report[repo_name]
        if not files:
            continue
        print(f"\n  {repo_name}:")
        ranked = sorted(
            files.items(),
            key=lambda kv: (-(kv[1]["count"] if kv[1]["count"] is not None else -1), kv[0]))
        for f, stat in ranked:
            count = stat["count"]
            count_str = f"{count}x" if count is not None else "?x"
            last_seen = (stat["last_seen"] or "unknown")[:19]
            quarantine = (count is not None and count >= UNIT_FLAKY_QUARANTINE_THRESHOLD)
            tag = "  ⚠️  quarantine candidate" if quarantine else ""
            print(f"    {count_str:>4}  last seen {last_seen:<19}  {f}{tag}")
    print(f"{'═'*60}\n")


_LOG_TS_RE = re.compile(r"-(\d{8}-\d{6})\.log$")


def handback_scan(paths: list[str], until: Optional[str] = None) -> int:
    """[ORCH-HANDBACK-GUARD-1] the `handback-scan` subcommand: check_handback_invariants over
    fire_toni logs, with the same rules _run_batch_inner judges by. Each PATH is a file or a
    directory (its `toni-*.log`, non-recursive); no PATH ⇒ LOG_DIR/<log_subdir> for every repo in
    config/repos.yaml. `until` (YYYYMMDD-HHMMSS) keeps only logs whose filename timestamp is <= it,
    which pins a corpus. Read-only. Returns 1 if any violation, 2 if the rules do not resolve."""
    rules = load_outstanding_work_rules(HANDBACK_GUARD_CONFIG)
    if rules is None:
        print(f"handback guard unconfigured: {HANDBACK_GUARD_CONFIG} is missing or invalid")
        return 2
    if not paths:
        repos = load_repo_config()["repos"]
        paths = [str(LOG_DIR / r.get("log_subdir", n)) for n, r in repos.items()]
    files: list[Path] = []
    for raw in paths:
        p = Path(raw).expanduser()
        files.extend(sorted(p.glob("toni-*.log")) if p.is_dir() else [p])
    if until:
        files = [f for f in files if (m := _LOG_TS_RE.search(f.name)) and m.group(1) <= until]
    counts = {"outstanding-work": 0, "no-toni-header": 0, "log-unreadable": 0, "clean": 0}
    per_rule = {r.id: 0 for r in rules}
    for f in files:
        found = check_handback_invariants(f, rules)
        for v in found:
            print(f"FAIL {f}: {v}")
            if v.reason == "outstanding-work":
                per_rule[v.rule] += 1
        counts[found[0].reason if found else "clean"] += 1
    print(f"{len(files)} logs scanned: " + ", ".join(f"{n} {k}" for k, n in counts.items())
          + "; per rule: " + ", ".join(f"{k} {n}" for k, n in per_rule.items()))
    return 1 if len(files) != counts["clean"] else 0


# ── verify (S7-CORE-19 [ORCH-LANE-1] O3) ─────────────────────────────────────────────────────
# ~/_eos/s7core17/verify.sh hard-coded ~/spectricom-clinical-mp. For route 109 (ai-foundation, fired
# directly) its `ls -t logs/*/orch-$B-*.log` matched nothing — a daemon route writes
# logs/<log_subdir>/orch-<stem>-<ts>.log, a direct `run` only logs/orch-<ts>.log — and `grep … $OL` with
# no file waited on stdin. One read-only verifier, here: any route of any repo in config/repos.yaml.
VERIFY_LOG_RE = re.compile(r"FINAL STATUS|verdict|gate|baseline|\bSIT\b|unit|🛡|Merged", re.IGNORECASE)
VERIFY_LOG_LINES = 14
VERIFY_LINE_CHARS = 260
VERIFY_STAT_LINES = 25
VERIFY_HANDBACK_LINES = 80
_VERIFY_STEM_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_VERIFY_HEAD_BYTES = 4096
_VERIFY_ROOT_LOG_RE = re.compile(r"orch-\d{8}-\d{6}\.log")
_VERIFY_MERGED_RE = re.compile(r"🔀 Merged \S+ → \S+ \(\w+ → (\w+)\)")
_VERIFY_TONI_LOG_RE = re.compile(r"\bLog: (\S*toni-\S+\.log)")


def _verify_route_logs(stem: str, log_dir: Path, kind: str) -> list:
    """`<kind>-<stem>-<ts>.log` in `log_dir`, oldest first — that stem exactly: verify.sh's
    `orch-109-x-*.log` also matched orch-109-x-2-<ts>.log."""
    rx = re.compile(rf"{kind}-{re.escape(stem)}-\d{{8}}-\d{{6}}\.log")
    return sorted((p for p in log_dir.glob(f"{kind}-{stem}-*.log") if rx.fullmatch(p.name)), key=lambda p: p.name)


def _verify_orch_log(stem: str, log_dir: Path) -> Optional[Path]:
    """The orch log of `stem`'s newest route: a daemon route's own log_dir/orch-<stem>-<ts>.log, or a direct
    run's LOG_DIR/orch-<ts>.log, whose head names the brief (`Parsed <stem>.md:`). A daemon route's own
    orchestrator process writes one of those too, inside the route, so a direct run counts only when it
    started after the daemon route's log was last written. This process's log (setup_logging) is never one."""
    own = _verify_route_logs(stem, log_dir, "orch")
    daemon = own[-1] if own else None
    after = datetime.fromtimestamp(daemon.stat().st_mtime).strftime("%Y%m%d-%H%M%S") if daemon else ""
    needle = f"Parsed {stem}.md:".encode()
    mine = Path(log_file).resolve()
    for p in sorted((p for p in LOG_DIR.glob("orch-*.log") if _VERIFY_ROOT_LOG_RE.fullmatch(p.name)),
                    key=lambda p: p.name, reverse=True):
        if _LOG_TS_RE.search(p.name).group(1) <= after:
            break
        if p.resolve() == mine:
            continue
        try:
            with p.open("rb") as fh:
                if needle in fh.read(_VERIFY_HEAD_BYTES):
                    return p
        except OSError:
            continue
    return daemon


def _verify_toni_log(stem: str, log_dir: Path, orch_text: str) -> Optional[Path]:
    """The Toni log the orch log names (`Log: …/toni-<stem>-<ts>.log`, looked up by NAME in log_dir — never
    the absolute path it was written under), else the newest toni-<stem>-<ts>.log in log_dir."""
    rx = re.compile(rf"toni-{re.escape(stem)}-\d{{8}}-\d{{6}}\.log")
    for name in reversed([Path(m).name for m in _VERIFY_TONI_LOG_RE.findall(orch_text)]):
        if rx.fullmatch(name) and (log_dir / name).is_file():
            return log_dir / name
    found = _verify_route_logs(stem, log_dir, "toni")
    return found[-1] if found else None


def _verify_repo(stem: str, repos: dict) -> tuple:
    """(repo, how it was known): the `#!queue repo=…` / `## Repo:` of the stem's brief — in queue/,
    queue/done/, queue/failed/ or a repo's briefs dir — else the one repo whose log dir holds its logs.
    (None, why) when neither decides: nothing is guessed."""
    entries = {n: r for n, r in repos.items() if isinstance(r, dict)}
    places = [QUEUE_DIR, QUEUE_DONE, QUEUE_DIR / "failed"] + [
        Path(r["project_dir"]).expanduser() / r.get("briefs_subdir", "briefs")
        for r in entries.values() if r.get("project_dir")]
    named = {}
    for d in places:
        b = d / f"{stem}.md"
        if b.is_file() and (n := parse_repo_from_brief(b)):
            named.setdefault(n, b)
    if len(named) > 1:
        return None, "its briefs name different repos (" + ", ".join(f"{n} in {b}" for n, b in sorted(named.items())) + ")"
    if named:
        (n, b), = named.items()
        if n not in entries:
            return None, f"its brief {b} names repo {n}, which is not in {REPOS_CONFIG_PATH}"
        return n, f"brief header: {b}"
    logged = [n for n, r in sorted(entries.items())
              if _verify_route_logs(stem, LOG_DIR / r.get("log_subdir", n), "toni")
              or _verify_route_logs(stem, LOG_DIR / r.get("log_subdir", n), "orch")]
    if len(logged) == 1:
        return logged[0], f"logs/{entries[logged[0]].get('log_subdir', logged[0])}/ holds its logs; no brief found"
    if logged:
        return None, f"its logs are in {len(logged)} repos' log dirs ({', '.join(logged)}) and no brief decides"
    return None, f"no brief and no route log for it in any repo of {REPOS_CONFIG_PATH}"


def _verify_git(repo_dir: Path, *args: str) -> tuple:
    """A read-only git command in `repo_dir`: (exit code, its output). Never reads stdin; never raises."""
    try:
        r = subprocess.run(["git", "-C", str(repo_dir), *args], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout).strip())


def _verify_commit(stem: str, given: Optional[str], orch_text: str, repo_dir: Path, cfg: dict) -> tuple:
    """(commit, whence): --commit; else the orch log's `🔀 Merged … (<old> → <new>)`; else the route branch,
    unmerged; else the newest merge-target commit touching the handback. (None, why) when none is found."""
    if given:
        return given, "--commit"
    merged = _VERIFY_MERGED_RE.findall(orch_text)
    if merged:
        return merged[-1], "the orch log's merge line"
    branch = f"{cfg.get('branch_prefix', 'orch')}-{stem}"
    if _verify_git(repo_dir, "rev-parse", "--verify", "-q", f"refs/heads/{branch}")[0] == 0:
        return branch, "the route branch — no merge in the orch log"
    target = cfg.get("merge_target", "main")
    handback = f"{cfg.get('briefs_subdir', 'briefs')}/{stem}.handback.md"
    code, out = _verify_git(repo_dir, "log", "-1", "--format=%h", target, "--", handback)
    if code == 0 and out.strip():
        return out.strip(), f"the newest {target} commit touching {handback}"
    return None, (f"no merge line in the orch log, no branch {branch}, no {target} commit touching {handback} "
                  f"— pass --commit <sha>")


def verify_route(stem: str, commit: Optional[str] = None) -> int:
    """[ORCH-LANE-1] O3: the `verify` subcommand — one route's evidence, from the repo its brief names:
    the FINAL STATUS / gate / unit lines of its newest orch log, handback-scan over its Toni log,
    `git show --stat` of its commit and the head of its handback at that commit. Read-only: it reads logs
    and runs git show / log / rev-parse; it never reads stdin. 0 — every section found and clean;
    1 — found, with something to look at (no FINAL STATUS, a handback-scan FAIL, the commit or its handback
    not shown); 2 — it cannot verify: an unknown stem or repo, a missing log, each said in one line."""
    stem = Path(stem).name
    for suffix in (".md", ".handback"):
        stem = stem[:-len(suffix)] if stem.endswith(suffix) else stem
    if not _VERIFY_STEM_RE.fullmatch(stem):
        print(f"verify: {stem!r} — not a brief stem (letters, digits, '.', '_', '-')", file=sys.stderr)
        return 2
    if commit is not None and (not commit.strip() or commit.startswith("-")):
        print(f"verify: {stem} — --commit {commit!r} is not a commit", file=sys.stderr)
        return 2
    try:
        repos = load_repo_config()["repos"]
    except RuntimeError as e:
        print(f"verify: {stem} — {e}", file=sys.stderr)
        return 2
    name, how = _verify_repo(stem, repos)
    if name is None:
        print(f"verify: {stem} — {how}", file=sys.stderr)
        return 2
    cfg = repos[name]
    repo_dir = Path(cfg["project_dir"]).expanduser()
    log_dir = LOG_DIR / cfg.get("log_subdir", name)
    orch = _verify_orch_log(stem, log_dir)
    if orch is None:
        print(f"verify: {stem} — no orch log: no orch-{stem}-<ts>.log in {log_dir}, no orch-<ts>.log in "
              f"{LOG_DIR} whose head says `Parsed {stem}.md:`", file=sys.stderr)
        return 2
    rc = 0
    text = orch.read_text(encoding="utf-8", errors="replace")
    print(f"verify {stem} — repo {name} ({how}) · {repo_dir}")
    print(f"== orch log {orch}")
    lines = [l for l in text.splitlines() if VERIFY_LOG_RE.search(l)]
    final = [l for l in lines if "FINAL STATUS" in l]
    shown = lines[-VERIFY_LOG_LINES:] + ([final[-1]] if final and final[-1] not in lines[-VERIFY_LOG_LINES:] else [])
    for l in shown:
        print(l[:VERIFY_LINE_CHARS])
    if not final:
        print(f"no FINAL STATUS line in {orch.name} — the route has not finished, or was killed")
        rc = 1
    elif re.search(rf"FINAL STATUS: {Status.STOPPED.value}\b", final[-1]):
        # [ORCH-HANDBACK-STOP-STATUS-1] G-7: merged as `passed` would, but its handback says STOP / PARTIAL
        print(f"FINAL STATUS is {Status.STOPPED.value} — the handback's status line says STOP / PARTIAL; "
              f"read it before closing the Kanban row (rule #15)")
        rc = 1
    toni = _verify_toni_log(stem, log_dir, text)
    if toni is None:
        print(f"== handback-scan: no toni log in {log_dir} (toni-{stem}-*.log) — not run")
        rc = 2
    else:
        print(f"== handback-scan {toni}")
        if handback_scan([str(toni)]) != 0:
            rc = max(rc, 1)
    sha, whence = _verify_commit(stem, commit, text, repo_dir, cfg)
    if sha is None:
        print(f"== show --stat: {whence}")
        return max(rc, 1)
    code, out = _verify_git(repo_dir, "show", "--stat", "--format=%h %s", sha, "--")
    print(f"== show --stat {sha} ({whence})")
    print("\n".join(out.splitlines()[-VERIFY_STAT_LINES:]))
    handback = f"{cfg.get('briefs_subdir', 'briefs')}/{stem}.handback.md"
    hcode, hout = _verify_git(repo_dir, "show", f"{sha}:{handback}")
    at = sha
    if hcode != 0 and whence == "--commit":
        # [ORCH-VERIFY-COMMIT-HANDBACK-1] (Kanban 1123; George 2026-11-30 18:28 ET "agree with all recs"): the executor
        # commits its handback in a later `docs: <n> handback names commit <sha>` commit — look there before a miss.
        later, how = _verify_handback_later(repo_dir, sha, text, handback)
        if later is not None:
            lcode, lout = _verify_git(repo_dir, "show", f"{later}:{handback}")
            if lcode == 0:
                print(f"== handback: not in {sha} itself — committed after it, at {later} ({how})")
                at, hcode, hout = later, lcode, lout
    if hcode == 0:
        print(f"== handback {handback} @ {at}")
        print("\n".join(hout.splitlines()[:VERIFY_HANDBACK_LINES]))
    else:
        print(f"== handback: no {handback} at {sha}")
    for miss in handback_format_misses(stem, at, handback, hout if hcode == 0 else None):
        print(f"FORMAT MISS (rule #15 (k), L-557): {miss}")
        _record_format_miss(stem, name, at, miss)
    return max(rc, 1 if code or hcode else 0)


_VERIFY_MERGED_PAIR_RE = re.compile(r"🔀 Merged \S+ → \S+ \((\w+) → (\w+)\)")


def _verify_handback_later(repo_dir: Path, sha: str, orch_text: str, handback: str) -> tuple:
    """[ORCH-VERIFY-COMMIT-HANDBACK-1] (Kanban 1123, re-cut 1123r) — where a handback not in `--commit <sha>` was
    committed after it, by the same route: the orch log's merge commit `(<old> → <new>)`, when `sha` is one of the
    route's own commits (an ancestor of <new> and not of <old>) and <new> holds the handback. A commit before the route
    (an ancestor of <old>), or no merge line, finds none — the miss stands as before. (None, why) then. Read-only git."""
    pairs = _VERIFY_MERGED_PAIR_RE.findall(orch_text)
    if not pairs:
        return None, "no merge line in the orch log"
    old, new = pairs[-1]
    if _verify_git(repo_dir, "merge-base", "--is-ancestor", sha, new)[0] != 0:
        return None, f"{sha} is not in the route's merge {new}"
    if _verify_git(repo_dir, "merge-base", "--is-ancestor", sha, old)[0] == 0:
        return None, f"{sha} was on the merge target before the route ({old})"
    if _verify_git(repo_dir, "cat-file", "-e", f"{new}:{handback}")[0] != 0:
        return None, f"the merge {new} has no {handback}"
    return new, "the orch log's merge line"


# [HANDBACK-FORMAT-MISS-1] (L-557, rule #15 (k) D-S7CORE63-18): a handback with no `## STATUS`, or one not committed under
# briefs/ (988's STATUS was read from /tmp/orch-fire-…), is a format miss to record, never a silent pass. `verify` is the
# repo's rule #15 reader: it says each miss in one line and appends it to logs/opx/format-misses.ndjson (best effort).
FORMAT_MISS_LOG = "format-misses.ndjson"


def handback_format_misses(stem: str, sha: str, handback: str, text: Optional[str]) -> list[str]:
    """The format misses of a route's handback as committed at `sha` (`text` None ⇒ not committed there). Pure."""
    if text is None:
        return [f"{handback} is not committed at {sha} — a handback read from anywhere else (the fire's /tmp copy) "
                f"is gone with that copy; commit it under briefs/ before the row closes"]
    lines = text.splitlines()[:HANDBACK_STATUS_LINES]
    if not any(_HB_STATUS_LABEL_RE.match(re.sub(r"[*`]+", "", raw).strip().strip("#_ \t")) for raw in lines):
        return [f"{handback} @ {sha} has no `## STATUS` line in its first {HANDBACK_STATUS_LINES} lines"]
    return []


def _record_format_miss(stem: str, repo: str, sha: str, miss: str) -> None:
    """One NDJSON line in logs/opx/format-misses.ndjson; a log that cannot be written changes nothing."""
    try:
        d = LOG_DIR / "opx"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / FORMAT_MISS_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().astimezone().isoformat(timespec="seconds"), "source": "verify",
                                "stem": stem, "repo": repo, "sha": sha, "miss": miss}, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"⚠️ format-miss log not written ({type(e).__name__})")


def _unit_run_from_cache(e: dict, ref: str) -> UnitSuiteRun:
    """Rehydrate a stored measurement. `error` stays None and `output` empty: this is a real
    measurement that completed, and it has no output to classify."""
    return UnitSuiteRun(ref=ref, exit_code=e.get("exit_code", -1),
                        duration_s=float(e.get("duration_s") or 0.0), runner=e.get("runner"),
                        test_files_total=e.get("test_files_total"), tests_total=e.get("tests_total"),
                        tests_passed=e.get("tests_passed"), failures=e.get("failures"),
                        tests_skipped=e.get("tests_skipped"), tests_todo=e.get("tests_todo"),
                        tests_expected_fail=e.get("tests_expected_fail"),
                        tests_xfailed=e.get("tests_xfailed"), tests_xpassed=e.get("tests_xpassed"),
                        failures_source=e.get("failures_source"),
                        failing_files=tuple(e.get("failing_files") or ()),
                        failing_tests=None if e.get("failing_tests") is None else tuple(e["failing_tests"]))


def _unit_cache_ancestor(repo_path: Path, archive: Path, repo_name: str, base_sha: str,
                         cmd: str, exclude_ck: Optional[str] = None) -> Optional[dict]:
    """[ORCH-5] decision 3 — the LAST resort, used only after a fresh measurement has already
    failed. The nearest ANCESTOR of the merge base that we have a real measurement for.

    This is still a baseline we measured; it is not one we inferred. But it is a baseline for
    an OLDER commit, so the comparison it supports is approximate in both directions, and
    every caller of this is required to say so in the verdict. Nothing here invents a number,
    and nothing here reads main's tip.

    [CONFIG-TRUTH-1] an entry whose clock was never judged is not a candidate — and it cannot be
    re-measured here, since the measurement at the base has just failed.

    [ORCH-FULLGATE-CACHE-1] `exclude_ck`: a full gate whose unit leg IS the entry for that content key never takes
    the same measurement (at a content twin) as its own baseline."""
    best, best_distance, unjudged, blind = None, None, 0, 0
    for e in _unit_cache_load(archive).values():
        if not isinstance(e, dict) or e.get("repo") != repo_name or e.get("test_cmd") != cmd:
            continue
        if exclude_ck and e.get("content_key") == exclude_ck:
            continue
        sha = e.get("sha")
        if not sha or sha == base_sha:
            continue
        if not _unit_cache_judged(e):
            unjudged += 1
            continue
        if _unit_is_blind(e.get("failures"), e.get("failing_files")):   # [ORCH-UNIT-FAIL-LABEL-1] F3
            blind += 1
            continue
        anc = subprocess.run(
            f"git -C {shlex.quote(str(repo_path))} merge-base --is-ancestor "
            f"{shlex.quote(sha)} {shlex.quote(base_sha)}",
            shell=True, capture_output=True)
        if anc.returncode != 0:
            continue
        d = subprocess.run(
            f"git -C {shlex.quote(str(repo_path))} rev-list --count "
            f"{shlex.quote(sha)}..{shlex.quote(base_sha)}",
            shell=True, capture_output=True, text=True)
        try:
            distance = int((d.stdout or "").strip())
        except ValueError:
            continue
        if best_distance is None or distance < best_distance:
            best, best_distance = e, distance
    if unjudged:
        log.info(f"♻️  Unit baseline: {unjudged} cached {repo_name} "
                 f"{'entry predates' if unjudged == 1 else 'entries predate'} GATE-CLOCK-1 (clock never judged) "
                 f"— not considered as an ancestor baseline")
    if blind:
        log.info(f"♻️  Unit baseline: {blind} cached {repo_name} entr{'y' if blind == 1 else 'ies'} BLIND (failures "
                 f"with no test path named) — not considered as an ancestor baseline")
    if best is not None:
        best = dict(best, ancestor_distance=best_distance)
    return best


def _unit_baseline_measure_or_reuse(repo_path: Path, base_sha: str, cmd: str, archive: Path,
                                    repo_name: str, related_files: Optional[tuple] = None) -> tuple:
    """Get the baseline for `base_sha`. Returns (UnitSuiteRun|None, source, note).

    `source` is one of "cache" | "measured" | "ancestor-cache" | "unmeasurable" | "implausible"
    and reaches the verdict verbatim (AC-O5-05) — the operator is never left guessing whether a
    number was measured just now or read off disk.

    [BASELINE-TRUST-1] P-BASE: reached only past the [ORCH-5] green fast path, so every PASS it
    feeds is a comparison. A baseline leg on an implausible clock is never compared against and
    never cached: it is measured ONCE more, and a second implausible leg is "implausible" — the
    gate's BLOCKED(environment) `baseline-clock-implausible`. Exactly one `🛡 baseline-trust:`
    line per call (P-SAY).

    [CONFIG-TRUTH-1] a cached entry is a hit only if its clock was judged (`clock: "plausible"`). One
    that predates GATE-CLOCK-1 is a miss: measured again, and a plausible leg overwrites it.

    [ORCH-GATE-COST-1] D2: the lookup is by `base_sha`'s CONTENT key — a hit may have been measured at another
    commit whose tree differs only under briefs_subdir, and the note names both commits."""
    ck = _unit_content_key(repo_path, base_sha)
    if ck is None:
        log.warning(f"♻️  Unit baseline: the content key of {base_sha[:7]} could not be read (git ls-tree) — "
                    f"no cache lookup; measuring")
    hit = _unit_cache_lookup(archive, repo_name, base_sha, cmd, content_key=ck) if ck else None
    if hit and not _unit_cache_judged(hit):
        log.info(f"♻️  Unit baseline: cached entry at {base_sha[:7]} predates GATE-CLOCK-1 (clock never "
                 f"judged) — re-measuring")
        hit = None
    if hit and (stale := _unit_cache_stale_day(hit)) is not None:
        # [ORCH-UNIT-CACHE-DAILY-EXPIRY-1] (L-412): a baseline from an earlier local day is a miss; the measurement replaces it
        log.info(f"♻️  Unit baseline: cached entry at {base_sha[:7]} expired — {stale}; re-measuring (L-412)")
        hit = None
    if hit:
        at = str(hit.get("sha") or "?")
        same = at == base_sha
        run = _unit_run_from_cache(hit, f"{UNIT_BASELINE_REF_PREFIX} {base_sha[:7]}"
                                        + ("" if same else f" (measured at {at[:7]})"))
        measured_at = hit.get("measured_at", "?")[:19]
        how = " (a route's branch run)" if hit.get("measured_as") else ""   # [ORCH-BASELINE-REUSE-1] R4
        note = (f"read from cache — cache hit by content: measured at {at[:7]}{how}, merge base {base_sha[:7]}, "
                f"non-briefs tree identical (measured {measured_at}, "
                f"{run.collection or 'collection unknown'} in {run.duration_s:.1f}s); "
                f"not re-run (the baseline for a tree does not change)")
        log.info(f"♻️  Unit baseline: CACHE HIT for {base_sha[:7]} by content (measured at {at[:7]}{how}, non-briefs "
                 f"tree identical) — {run.collection}; no baseline run")
        log.info(f'🛡 baseline-trust: CLEAN — cache hit at {base_sha[:7]}, measured {measured_at} on a clock '
                 f'judged plausible (cache entry "clock": "{hit["clock"]}")')
        return run, "cache", note

    log.info(f"🧬 Unit baseline: cache MISS for {base_sha[:7]} — measuring "
             f"(budget {_unit_suite_timeout(UNIT_BASELINE_REF_PREFIX)}s)")
    run = _run_unit_baseline(repo_path, base_sha, cmd)
    log.info(f"🧬 Unit gate baseline run — {run.describe}")
    run.clock = _judge_leg("unit-baseline", run.clocks, archive, red=run.exit_code != 0,
                           completed=run.error is None)
    trust, again = "measured on a plausible clock", ""
    if run.clocks is None:
        trust = f"no leg ran ({run.error or 'not measured'}), so no clock to judge"
    if run.clock is not None:
        # [BASELINE-TRUST-1] a sleep can manufacture baseline failures, and each one would pass a
        # branch failure off as debt: the masked regression route 61 found. Discard the leg and
        # measure once more; whatever follows stands on the re-measure alone.
        first = run
        log.warning(f"🧬 Unit baseline: the leg at {base_sha[:7]} is implausible ({first.clock}) — "
                    f"discarded, not compared, not cached; re-measuring once")
        run = _run_unit_baseline(repo_path, base_sha, cmd)
        log.info(f"🧬 Unit gate baseline re-measure — {run.describe}")
        run.clock = _judge_leg("unit-baseline", run.clocks, archive, red=run.exit_code != 0,
                               completed=run.error is None)
        if run.clock is not None:
            note = (f"measured twice at {base_sha[:7]}, both legs implausible (first: {first.clock}; "
                    f"re-measure: {run.clock}); NOT compared against, NOT cached")
            log.error(f"🛡 baseline-trust: BLOCKED — baseline-clock-implausible: {note} — never PASS, "
                      f"never FAIL(product)")
            return run, "implausible", note
        trust = f"re-measured once on a plausible clock (first leg discarded: {first.clock})"
        again = f" — re-measured once, the first leg was implausible ({first.clock})"
    log.info(f"🛡 baseline-trust: CLEAN — unit-baseline at {base_sha[:7]} {trust}")
    if _unit_is_cacheable(run):
        _unit_cache_store(archive, repo_name, base_sha, cmd, run, repo_path=repo_path, content_key=ck,
                          related_files=related_files)
        return run, "measured", (f"measured now at {base_sha[:7]} and cached for later routes off this "
                                 f"tree (briefs aside){again}")
    if _unit_is_measurement(run) and run.load_denied and _unit_load_check_on():
        # [ORCH-FULLGATE-WT-FSDENY-1] G-A2: compared over the files that loaded, never cached
        return run, "measured", (f"measured now at {base_sha[:7]}; NOT cached — {_unit_load_said(run.load_denied)}"
                                 f"{again}")
    if _unit_is_measurement(run):
        # It ran and collected something, but the summary gave no failure count. That is the
        # [ORCH-3] `comparison-unavailable` path — let it reach its own verdict, uncached.
        return run, "measured", (f"measured now at {base_sha[:7]}; NOT cached — the summary "
                                 f"yielded no failure count{again}")

    # The fresh measurement failed outright. Decision 3: an ancestor we DID measure is usable
    # — said out loud — and if there is none, the block stands.
    why = (run.error or run.collection or "no measurement") + again
    anc = _unit_cache_ancestor(repo_path, archive, repo_name, base_sha, cmd)
    if anc:
        anc_run = _unit_run_from_cache(anc, f"{UNIT_BASELINE_REF_PREFIX} {anc['sha'][:7]} (ancestor)")
        note = (f"NOT measured at the merge base {base_sha[:7]} ({why}); compared instead against "
                f"the nearest measured ANCESTOR {anc['sha'][:7]}, {anc.get('ancestor_distance', '?')} "
                f"commit(s) back, measured {anc.get('measured_at', '?')[:19]} — an approximate "
                f"baseline, stated as such")
        log.warning(f"⚠️  Unit baseline: {note}")
        return anc_run, "ancestor-cache", note
    return run, "unmeasurable", f"no measurement at {base_sha[:7]} ({why}) and no measured ancestor in the cache"


def _unit_gate_eligible_repos() -> set:
    """§2.3 / AC-O3-01: the gated set is DERIVED from config/repos.yaml — every repo that
    declares a non-empty `test_cmd`. No repo name is hard-coded here; a repo that has not
    declared a command is ungated and no default is invented for it."""
    try:
        repos = load_repo_config()["repos"]
    except Exception as e:
        log.warning(f"⚠️  Unit gate: repo config unreadable ({e}) — no repo derived as eligible")
        return set()
    return {n for n, r in repos.items() if isinstance(r, dict) and (r.get("test_cmd") or "").strip()}


# ── [ORCH-UNIT-RELATED-1] the per-route unit leg runs the files related to the diff (D-S7CORE33-36 fix #1) ─────────
# 132 min/day went to the full unit suite on every product route (9.7 min, ~1,543 files, median diff 12 files).
# [ORCH-LEAN-GATE-1] (D-S7CORE54-77) the branch leg runs only what the change touches — test impact analysis, one
# hop: the test files the branch adds or changes, the suite files that DIRECTLY import a changed file (_direct_
# importers — never the transitive import graph), the declared extras, and the named fast guard scanners. No trigger
# and no route count runs the full suite; it runs only when (c) the suite cannot be enumerated or the diff is unknown,
# or (d) ORCH_UNIT_RELATED=off. A red is judged against the newest full gate's failure list (_unit_known_reds), not a
# merge base re-measured per route. The full suites run nightly (02:30) and before every tester session.
UNIT_RELATED_VAR = "ORCH_UNIT_RELATED"            # `off` ⇒ the full suite every route, as before
_UNIT_TEST_FILE_RE = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?$")
_UNIT_DOC_FILE_RE = re.compile(r"\.(?:md|txt)$", re.IGNORECASE)


@dataclass
class UnitScope:
    """What the per-route branch leg runs. `files` None ⇒ the full suite (`reason` says why); () ⇒ nothing relates
    and nothing ran (`reason` says so); else the related files, in the suite's listing order. `capable` False ⇒ this
    repo has no related selection at all — today's full suite, no counter."""
    capable: bool
    files: Optional[tuple] = None
    total: Optional[int] = None
    reason: str = ""


# [ORCH-LEAN-GATE-1] one hop: a test file is selected when one of its own module specifiers — `import … from`,
# `import '…'`, `import('…')`, `export … from`, `require('…')`, `vi.mock('…')` and the other `vi.*('…')` loaders —
# resolves to a changed file. Only relative specifiers resolve (no path alias is read); a package name never
# does. A file the test reaches only through another module is NOT selected: the nightly full gate covers that.
_IMPORT_SPEC_RE = re.compile(r"""(?:\bfrom|\bimport|\brequire\s*\(|\bimport\s*\(|\bvi\.\w+\s*\()\s*(['"])(\.{1,2}/[^'"\n]*)\1""")
_IMPORT_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs", ".json")


def _direct_imports(repo_path: Path, test_file: str, also: frozenset = frozenset()) -> set:
    """The repo-relative files `test_file`'s own relative specifiers resolve to: each tried as written, with each
    extension (a `.js`/`.jsx` written for a `.ts`/`.tsx` too) and as `<dir>/index.<ext>`. A path in `also` counts as
    present (a file the branch deleted). Unreadable ⇒ nothing."""
    try:
        text = (repo_path / test_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    here, out = posixpath.dirname(test_file), set()
    for _, spec in _IMPORT_SPEC_RE.findall(text):
        base = posixpath.normpath(posixpath.join(here, spec.split("?", 1)[0]))
        stem = base.rsplit(".", 1)[0] if base.endswith((".js", ".jsx")) else base
        for cand in (base, *(stem + e for e in _IMPORT_EXTS), *(f"{base}/index{e}" for e in _IMPORT_EXTS)):
            if cand in also or (repo_path / cand).is_file():
                out.add(cand)
                break
    return out


def _direct_importers(repo_path: Path, files, changed, roots: tuple = ()) -> set:
    """[ORCH-LEAN-GATE-1] the files of `files` (test files) that directly import a path in `changed`; with `roots`,
    only a changed path under one of them counts (the SIT leg: `server/`). One hop, never the import graph."""
    targets = frozenset(p for p in changed if not roots or any(p.startswith(r) for r in roots))
    if not targets:
        return set()
    return {f for f in files if _direct_imports(repo_path, f, targets) & targets}


# ── [ORCH-TWO-HOP-RELATED-1] Kanban 1053 (O-3, George 2026-12-07 10:36 ET "o-3 approved") ─────────────────────────────
# Four escapes of one class (L-640 1141b2, L-701 1207, L-719 1245 + 1141e/1157/1159): a pin test two hops from the
# change — it imports a module that imports the changed file — was outside the one-hop set, the route gate passed and
# the nightly / main went red. repos.yaml `unit_related_hops: 2` adds the suite files that directly import a NON-test
# tracked source file that itself directly imports a changed file (importers of importers; the same resolver as one
# hop: relative specifiers only); `3` goes one source step further. `unit_related_literals: true` adds the suite files that contain, verbatim, a string
# literal (>= 16 chars) from a removed line of a changed non-test source file (L-719: renamed text pinned in a test).
# Absent ⇒ one hop and no literal read, as before. A malformed value or a failed read is one warning and the one-hop set.
UNIT_RELATED_HOPS_KEY = "unit_related_hops"
UNIT_RELATED_LITERALS_KEY = "unit_related_literals"
_UNIT_SOURCE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")
_UNIT_LITERAL_RE = re.compile(r"""'([^'\\\n]{16,})'|"([^"\\\n]{16,})"|`([^`\\\n$]{16,})`""")
_UNIT_LITERAL_MAX = 200   # literals read per route — a cap on the grep, said when reached
# [LITERAL-EXPANSION-CAP-1] S7-CORE-76: route 1275 timed out twice at the unit gate — ONE removed literal,
# '@medplum/fhirtypes' (an import line's module specifier), sits in 2159 of 3053 test files, so the literal read added
# 1811 files (related 1969/2755). A literal is a pin only when it is text a test could assert on: one on an import /
# export-from / require / import() line, or shaped like a module or path specifier, is not read; one found in more test
# files than `unit_related_literal_max_hits` (default 50) is too common to be a pin and is not read; and when the
# literal read would still add more than `unit_related_literal_max_files` (default 150), it adds nothing (the one- and
# two-hop sets stand). Every literal left out is logged with its reason and counted on the scope line.
UNIT_LITERAL_MAX_HITS_KEY = "unit_related_literal_max_hits"
UNIT_LITERAL_MAX_FILES_KEY = "unit_related_literal_max_files"
_UNIT_LITERAL_MAX_HITS_DEFAULT = 50
_UNIT_LITERAL_MAX_FILES_DEFAULT = 150
_UNIT_IMPORT_LINE_RE = re.compile(r"^\s*(?:import\b|export\b[^=;]*\bfrom\b)|\brequire\s*\(|\bimport\s*\(")
_UNIT_SPECIFIER_RE = re.compile(r"(?:@[\w.-]+/|\.{1,2}/)\S*|[\w.-]+(?:/[\w.@-]+)+")
_unit_literal_skipped = []   # [(literal, why)] of the last literal read — said on the scope line and in the log


def _unit_literal_cap(key: str, default: int) -> int:
    """A positive int from repos.yaml `key`; absent ⇒ default; anything else ⇒ default, with a warning."""
    raw = ACTIVE_REPO_CONFIG.get(key)
    if raw is None:
        return default
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    log.warning(f"⚠️  Unit gate: repos.yaml {key} must be a positive whole number, not {raw!r} — {default}")
    return default


def _unit_hops() -> int:
    """1, 2 or 3 from repos.yaml unit_related_hops; absent ⇒ 1; anything else ⇒ 1, with a warning."""
    raw = ACTIVE_REPO_CONFIG.get(UNIT_RELATED_HOPS_KEY)
    if raw is None:
        return 1
    if isinstance(raw, int) and not isinstance(raw, bool) and raw in (1, 2, 3):
        return raw
    log.warning(f"⚠️  Unit gate: repos.yaml {UNIT_RELATED_HOPS_KEY} must be 1, 2 or 3, not {raw!r} — one hop")
    return 1


def _unit_tracked_sources(repo_path: Path) -> Optional[list]:
    """The tracked non-test source files at `repo_path`'s head (git ls-files); None when git cannot say."""
    r = subprocess.run(["git", "-C", str(repo_path), "ls-files", "-z"], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        return None
    return [p for p in r.stdout.split("\0") if p.endswith(_UNIT_SOURCE_EXTS) and not _UNIT_TEST_FILE_RE.search(p)
            and "node_modules/" not in p]


def _unit_far_hops(repo_path: Path, suite, changed: set, hops: int) -> tuple:
    """(the suite files that directly import a source file within `hops - 1` source-to-source import steps of a changed
    path, how many such source files). Hop 2: test → source → changed; hop 3: test → source → source → changed. A
    source file whose text names no frontier file's stem (or, for an index file, its folder) is not parsed."""
    sources = _unit_tracked_sources(repo_path)
    if sources is None:
        raise OSError("git ls-files failed")
    texts = {}
    for s in sources:
        try:
            texts[s] = (repo_path / s).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    seen, frontier, mid = set(changed), frozenset(changed), set()
    for _ in range(hops - 1):
        names = {(posixpath.basename(posixpath.dirname(p)) if posixpath.basename(p).startswith("index.")
                  else posixpath.basename(p).split(".", 1)[0]) for p in frontier}
        names.discard("")
        step = {s for s, text in texts.items() if s not in seen and any(n in text for n in names)
                and _direct_imports(repo_path, s, frontier) & frontier}
        if not step:
            break
        mid |= step
        seen |= step
        frontier = frozenset(step)
    return (_direct_importers(repo_path, suite, mid) if mid else set()), len(mid)


def _unit_literal_hits(repo_path: Path, diff: "BranchDiff", suite, chosen: set) -> tuple:
    """(the suite files not yet chosen that contain a literal a changed source file's removed lines held, how many
    literals were read, capped)."""
    src = [p for p in _source_paths(diff.paths) if p.endswith(_UNIT_SOURCE_EXTS)]
    if not src or not diff.base:
        return set(), 0, False
    r = subprocess.run(["git", "-C", str(repo_path), "diff", "-U0", "--no-color", "--no-ext-diff", diff.base,
                        diff.tip or "HEAD", "--", *src], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise OSError(f"git diff exit {r.returncode}")
    lits, skipped = [], []
    _unit_literal_skipped[:] = []

    def skip(lit: str, why: str) -> None:
        if all(s[0] != lit for s in skipped):
            skipped.append((lit, why))
    for line in r.stdout.splitlines():
        if line.startswith("-") and not line.startswith("---"):
            body = line[1:]
            importing = bool(_UNIT_IMPORT_LINE_RE.search(body))   # [LITERAL-EXPANSION-CAP-1] a module specifier
            for m in _UNIT_LITERAL_RE.finditer(body):
                lit = next(g for g in m.groups() if g)
                if not lit.strip() or lit in lits:
                    continue
                if importing:
                    skip(lit, "on an import / require line — a module specifier, not a pin")
                elif _UNIT_SPECIFIER_RE.fullmatch(lit):
                    skip(lit, "shaped like a module or path specifier, not a pin")
                else:
                    lits.append(lit)
    capped = len(lits) > _UNIT_LITERAL_MAX
    lits = lits[:_UNIT_LITERAL_MAX]
    max_hits = _unit_literal_cap(UNIT_LITERAL_MAX_HITS_KEY, _UNIT_LITERAL_MAX_HITS_DEFAULT)
    max_files = _unit_literal_cap(UNIT_LITERAL_MAX_FILES_KEY, _UNIT_LITERAL_MAX_FILES_DEFAULT)
    per = {lit: set() for lit in lits}
    for f in suite:
        if f in chosen or not lits:
            continue
        try:
            text = (repo_path / f).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lit in lits:
            if lit in text:
                per[lit].add(f)
    hits = set()
    for lit in lits:
        if len(per[lit]) > max_hits:
            skip(lit, f"in {len(per[lit])} test files > {UNIT_LITERAL_MAX_HITS_KEY} {max_hits} — too common to be a pin")
        else:
            hits |= per[lit]
    if len(hits) > max_files:
        skip("(the whole literal read)", f"it would add {len(hits)} files > {UNIT_LITERAL_MAX_FILES_KEY} {max_files} — "
                                         f"nothing added from it; the one- and two-hop sets stand")
        hits = set()
    for lit, why in skipped:
        log.info(f"🎯 Unit gate: literal {lit[:80]!r} not read — {why}")
    _unit_literal_skipped[:] = skipped
    return hits, len(lits), capped


def _unit_wider(repo_path: Path, diff: "BranchDiff", suite, member: set, changed: set, chosen: set) -> tuple:
    """[ORCH-TWO-HOP-RELATED-1] (the files the second hop and the literal read add, how said). Never raises: a failure
    is one warning and nothing added (the one-hop set, as before)."""
    added, said = set(), ""
    hops = _unit_hops()
    if hops > 1:
        try:
            far, mid = _unit_far_hops(repo_path, suite, changed, hops)
            far = (far & member) - chosen
            added |= far
            said += (f", + {len(far)} up to {hops} hops away ({UNIT_RELATED_HOPS_KEY}: {hops}; via {mid} source "
                     f"file(s) that import a changed file{' or one of those' if hops > 2 else ''})")
        except Exception as e:
            log.warning(f"⚠️  Unit gate: {UNIT_RELATED_HOPS_KEY} not applied ({type(e).__name__}: {e}) — one hop")
    if ACTIVE_REPO_CONFIG.get(UNIT_RELATED_LITERALS_KEY) is True:
        try:
            lit, n, capped = _unit_literal_hits(repo_path, diff, suite, chosen | added)
            lit = (lit & member) - chosen - added
            added |= lit
            said += (f", + {len(lit)} pinning a removed literal ({UNIT_RELATED_LITERALS_KEY}: {n} literal(s) read"
                     + (f", capped at {_UNIT_LITERAL_MAX}" if capped else "") + ")"
                     + (f", {len(_unit_literal_skipped)} literal(s) left out ("   # [LITERAL-EXPANSION-CAP-1]
                        + "; ".join(f"{l[:40]!r}: {w.split(' — ')[0]}" for l, w in _unit_literal_skipped[:3])
                        + (" …" if len(_unit_literal_skipped) > 3 else "") + ")" if _unit_literal_skipped else ""))
        except Exception as e:
            log.warning(f"⚠️  Unit gate: {UNIT_RELATED_LITERALS_KEY} not applied ({type(e).__name__}: {e})")
    return added, said


# ── [GATE-READCOUNT-PINS-1] a route that adds a FHIR read runs the read-count pins, at any hop distance ──────────────
# S7-CORE-91 Lane OE4 (Lane RM1 04:4x 12-21, Measured; RA-3: only adds test files to the unit related set). sim5
# (d7937056) added `medplum.searchResources('Library', …)` in src/components/simulation/useSimulationAvailability.ts;
# src/pages/patient/__tests__/labs-imaging-1-chart.test.tsx counts every search a chart load issues and sits 3 import
# hops away, so the gate (unit_related_hops: 2) never ran it and the 12-21 nightly went red (route 00rm91, row 2174).
# A read-count pin counts what a whole screen reads, so no import distance bounds it. repos.yaml
# `unit_read_count_links: {reads: [regex], markers: [text]}`: when an ADDED line of a changed non-test source file
# (git diff -U0 merge base → tip) matches a `reads` regex, every suite file whose text holds a `markers` text joins the
# related set (never capped: a read-count pin is a handful of files). Absent ⇒ nothing; a malformed value or a failed
# read is one warning and nothing added. ORCH_READ_COUNT_LINKS=off turns it off.
UNIT_READ_COUNT_LINKS_KEY = "unit_read_count_links"
UNIT_READ_COUNT_LINKS_VAR = "ORCH_READ_COUNT_LINKS"


def _read_count_cfg() -> Optional[tuple]:
    """([compiled reads regexes], [markers]) from repos.yaml unit_read_count_links; None when absent, off or malformed
    (one warning)."""
    raw = ACTIVE_REPO_CONFIG.get(UNIT_READ_COUNT_LINKS_KEY)
    if raw is None or os.environ.get(UNIT_READ_COUNT_LINKS_VAR, "").strip().lower() == "off":
        return None
    ok = (isinstance(raw, dict) and set(raw) == {"reads", "markers"}
          and all(isinstance(raw[k], list) and raw[k] and all(isinstance(x, str) and x.strip() for x in raw[k])
                  for k in ("reads", "markers")))
    try:
        reads = [re.compile(x) for x in raw["reads"]] if ok else None
    except re.error:
        ok = False
    if not ok:
        log.warning(f"⚠️  Unit gate: repos.yaml {UNIT_READ_COUNT_LINKS_KEY} is malformed ({{reads: [regex], markers: "
                    f"[text]}} expected; got {str(raw)[:120]!r}) — ignored; the related set is as before")
        return None
    return reads, [m for m in raw["markers"]]


def _added_read_files(repo_path: Path, diff: "BranchDiff", reads: list) -> list:
    """The changed non-test source files one of whose ADDED lines matches a `reads` regex, in diff order."""
    src = [p for p in _source_paths(diff.paths or ()) if p.endswith(_UNIT_SOURCE_EXTS)]
    if not src or not diff.base:
        return []
    r = subprocess.run(["git", "-C", str(repo_path), "diff", "-U0", "--no-color", "--no-ext-diff", diff.base,
                        diff.tip or "HEAD", "--", *src], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise OSError(f"git diff exit {r.returncode}")
    hit, cur = [], None
    for line in r.stdout.splitlines():
        if line.startswith("+++ "):
            cur = line[6:] if line.startswith("+++ b/") else None
        elif cur and line.startswith("+") and cur not in hit and any(x.search(line[1:]) for x in reads):
            hit.append(cur)
    return hit


def _read_count_links(repo_path: Path, diff: "BranchDiff", suite, member: set, chosen: set) -> tuple:
    """(the suite files not yet chosen that hold a read-count marker, when the diff adds a FHIR read; how said).
    Never raises: a failure is one warning and nothing added."""
    cfg = _read_count_cfg()
    if cfg is None:
        return set(), ""
    reads, markers = cfg
    try:
        hit = _added_read_files(repo_path, diff, reads)
        if not hit:
            return set(), ""
        added, holding = set(), 0
        for f in suite:
            if f not in member:
                continue
            try:
                text = (repo_path / f).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(m in text for m in markers):
                holding += 1
                if f not in chosen:
                    added.add(f)
        return added, (f", + {len(added)} read-count pin(s) for an added FHIR read ({holding} hold a marker; "
                       f"{UNIT_READ_COUNT_LINKS_KEY}: added in {hit[0]}" + (f" +{len(hit) - 1} more" if len(hit) > 1
                                                                           else "") + "; any hop distance)")
    except Exception as e:
        log.warning(f"⚠️  Unit gate: {UNIT_READ_COUNT_LINKS_KEY} not applied ({type(e).__name__}: {e}) — the related "
                    f"set is as before")
        return set(), ""


def _unit_trigger_hit(path: str, pattern: str) -> bool:
    import fnmatch
    pat = str(pattern).strip().strip("/")
    if not pat:
        return False
    if "/" not in pat:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pat)
    if pat.startswith("**/") and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pat[3:]):
        return True
    return fnmatch.fnmatchcase(path, pat) or (pat.endswith("/**") and path.startswith(pat[:-3] + "/"))


def _unit_pkg_test_script(repo_path: Path) -> Optional[str]:
    try:
        return (json.loads((repo_path / "package.json").read_text()).get("scripts") or {}).get("test")
    except (OSError, ValueError, AttributeError):
        return None


def _unit_list_cmd(repo_path: Path, test_cmd: str) -> tuple:
    """(the vitest `list` command with the run's config args, None) when test_cmd is a plain vitest run — `npm test`
    whose package.json script is `vitest [run] [--config X]`, or that command itself; else (None, why). Nothing else
    is guessed."""
    try:
        toks = shlex.split(test_cmd)
        if toks in (["npm", "test"], ["npm", "run", "test"]):
            script = _unit_pkg_test_script(repo_path)
            if not script:
                return None, f"`{test_cmd}`: package.json has no scripts.test"
            toks = shlex.split(script)
    except ValueError as e:
        return None, f"`{test_cmd}` does not parse ({e})"
    toks = toks[1:] if toks[:1] == ["npx"] else toks
    if toks[:1] != ["vitest"]:
        return None, f"`{test_cmd}` is not a vitest run"
    args = toks[2:] if toks[1:2] == ["run"] else toks[1:]
    ok = (args == [] or (len(args) == 2 and args[0] in ("--config", "-c"))
          or (len(args) == 1 and args[0].startswith("--config=")))
    if not ok:
        return None, f"`{test_cmd}` passes arguments the related listing does not read: {' '.join(args)}"
    return " ".join(["npx", "vitest", "list", *(shlex.quote(a) for a in args)]), None


def _unit_listing(repo_path: Path, cmd: str) -> tuple:
    """([file, ...], None) from a vitest `list --filesOnly` run, or (None, why)."""
    try:
        r = _run_tree(cmd, shell=True, capture_output=True, text=True, cwd=str(repo_path), timeout=SIT_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError) as e:
        return None, f"{cmd!r}: {type(e).__name__}"
    said = _ANSI_RE.sub("", (r.stdout or "") + "\n" + (r.stderr or ""))
    if r.returncode != 0 or _SIT_LIST_ERROR_RE.search(said):
        return None, f"{cmd!r} exit {r.returncode}: {((r.stderr or r.stdout or '').strip()[-300:]) or 'no output'}"
    files, _ = _parse_sit_listing(r.stdout)
    return [_norm_test_path(f) for f in files], None


def _unit_scope(repo_path: Path, test_cmd: str, diff: "BranchDiff") -> UnitScope:
    """[ORCH-UNIT-RELATED-1] decide the branch leg's files. Every path that cannot decide says so and is the full
    suite — the decision only ever fails toward more testing."""
    list_cmd, why = _unit_list_cmd(repo_path, test_cmd)
    if list_cmd is None:
        return UnitScope(capable=False, reason=f"related selection not available for {ACTIVE_REPO_NAME} — {why}")
    if os.environ.get(UNIT_RELATED_VAR, "").strip().lower() == "off":
        return UnitScope(capable=True, reason=f"(d) {UNIT_RELATED_VAR}=off")
    if diff is None or diff.paths is None or not diff.base:
        return UnitScope(capable=True, reason=f"(c) the branch's diff is unknown "
                                              f"({diff.error if diff is not None else 'not computed'})")
    files, total, how = _unit_related_files(repo_path, list_cmd, diff)
    if files is None:
        return UnitScope(capable=True, total=total, reason=f"(c) {how}")
    if files:
        return UnitScope(capable=True, files=files, total=total, reason=how)
    return UnitScope(capable=True, files=(), total=total,
                     reason=f"unit: no unit test file relates to this diff ({len(diff.paths)} changed files) — {how}; "
                            f"the full suite runs nightly")


# ── [GATE-NAMED-TESTS-1] the gate runs the tests a brief names for it (S7-CORE-94; D-S7CORE93-02) ──────────────────
# A route on the finisher's short path is queued with its type check and source check only; its brief names every other
# test under `## GATE TESTS`, one "- `<path>`" a line. The branch carries its brief (briefs_subdir), so the related set of
# both legs reads that section and adds each file its suite holds. Only ever adds files (RA-3); a brief with no such
# section changes nothing. A named file neither suite holds is one warning. ORCH_GATE_NAMED=off: not read, said.
GATE_NAMED_VAR = "ORCH_GATE_NAMED"
_GATE_NAMED_HEAD_RE = re.compile(r"^##[ \t]+GATE TESTS\b")
_GATE_NAMED_LINE_RE = re.compile(r"^-[ \t]+`([^`\s]+)`[ \t]*$")


def _gate_named_in(text: str) -> list:
    """The files of a brief's `## GATE TESTS` section (to the next # / ## heading), in order."""
    out, on = [], False
    for line in text.splitlines():
        if re.match(r"^#{1,2}[ \t]", line):
            on = bool(_GATE_NAMED_HEAD_RE.match(line))
            continue
        m = _GATE_NAMED_LINE_RE.match(line) if on else None
        if m:
            out.append(_norm_test_path(m.group(1)))
    return out


def _gate_named_tests(repo_path: Path, changed: set, suite: set, chosen: set, leg: str) -> tuple:
    """(the suite's files the branch's brief names for the gate, not chosen yet, how said or "")."""
    sep = "; " if leg == "SIT" else ", "
    try:
        briefs = _active_briefs_subdir()
        names: list = []
        for p in sorted(changed):
            if _under_subdir(p, briefs) and p.endswith(".md") and not p.endswith(".handback.md") \
                    and (Path(repo_path) / p).is_file():
                names += _gate_named_in((Path(repo_path) / p).read_text(encoding="utf-8", errors="replace"))
        names = list(dict.fromkeys(names))
        if not names:
            return set(), ""
        if os.environ.get(GATE_NAMED_VAR, "").strip().lower() == "off":
            return set(), f"{sep}{GATE_NAMED_VAR}=off: {len(names)} test(s) the brief names not added"
        gone = [f for f in names if not (Path(repo_path) / f).is_file()]
        if gone:
            log.warning(f"⚠️  {leg} gate: the brief names {len(gone)} test file(s) that do not exist: "
                        f"{', '.join(gone[:6])}")
        held = [f for f in names if f in suite]
        add = set(held) - chosen
        return add, f"{sep}+ {len(add)} named by the brief for the gate ({len(held)} of {len(names)} in this suite)"
    except Exception as e:   # noqa: BLE001 — the set as before, said
        log.warning(f"⚠️  {leg} gate: the brief's named tests not read ({type(e).__name__}: {e}) — the related set is "
                    f"as before")
        return set(), ""


def _source_paths(paths) -> list:
    """The paths of a diff that are neither test files, docs, nor under briefs_subdir — what a guard scanner reads."""
    briefs = _active_briefs_subdir()
    return [p for p in paths if not (_UNIT_TEST_FILE_RE.search(p) or _UNIT_DOC_FILE_RE.search(p)
                                     or _under_subdir(p, briefs))]


def _unit_related_files(repo_path: Path, list_cmd: str, diff: "BranchDiff") -> tuple:
    """[ORCH-LEAN-GATE-1] (files, suite size, how): the suite files the diff changes, those that directly import a
    changed file (_direct_importers, one hop), the declared extras and — when non-test source changed — the guard
    scanners (unit_always_files), in the suite's listing order; (None, None, why) when the suite cannot be enumerated.
    _unit_scope's set, and tests_reaching's (the brief's GATE PRE-LIST)."""
    suite, why = _unit_listing(repo_path, f"{list_cmd} --filesOnly")
    if suite is None or not suite:
        return None, None, f"the unit suite could not be enumerated — {why or 'no file listed'}"
    member = set(suite)
    changed = {_norm_test_path(p) for p in diff.paths}
    direct = _direct_importers(repo_path, suite, changed)
    chosen = (direct | changed) & member
    wider, wider_said = _unit_wider(repo_path, diff, suite, member, changed, chosen)   # [ORCH-TWO-HOP-RELATED-1]
    chosen |= wider
    extra, extra_said = _unit_related_extra(repo_path, changed, member, chosen)   # [ORCH-PREFLIGHT-READMAP-1]
    chosen |= extra
    links, links_said = _helper_links(repo_path, suite, member, changed, chosen, "Unit")   # [GATE-RELATED-LINKS-1] (a)
    chosen |= links
    reads, reads_said = _read_count_links(repo_path, diff, suite, member, chosen)   # [GATE-READCOUNT-PINS-1]
    chosen |= reads
    always, always_said = _unit_always(member, chosen) if _source_paths(changed) else (set(), "")
    chosen |= always
    named, named_said = _gate_named_tests(repo_path, changed, member, chosen, "Unit")   # [GATE-NAMED-TESTS-1]
    chosen |= named
    files = tuple(f for f in suite if f in chosen)
    return files, len(suite), (f"{len(direct)} directly import a changed file (one hop), {len(changed & member)} "
                               f"changed by the branch" + wider_said + extra_said + links_said + reads_said
                               + always_said + named_said)


# ── [GATE-RELATED-LINKS-1] the merged route's gate reaches what it can break (weekly retro 12-04 → 12-11 §6 fix 3) ──
# (a) E-5 as code (d3r → rd1 / zlc1, 0.7 h): a test that imports the same mock / fixture / seed helper as a test the
#     branch changes — or a helper the branch changes — joins the leg's related set. repos.yaml `related_helper_links:
#     {globs: [helper globs], max_files: N}`: a helper is a file a changed test imports directly (relative specifiers,
#     the one-hop resolver) or a changed file, matching a glob, that is not itself in the leg's suite. A helper imported
#     by more than max_files (default 40) suite files is too common to be a link (e.g. the SIT harness): not added, said.
# (b) -17 (b) as code (the 1300 family, 3.2 h): a diff touching a member AccessPolicy path runs the member-token SITs.
#     repos.yaml `sit_member_policy_links: {when: [globs], markers: [text]}`: a changed path matching `when` adds every
#     SIT file whose text holds a marker (the member SIT views, the live `Spectricom Member` policy).
# Absent ⇒ the set as before. A malformed value or a failed read is one warning and nothing added. ORCH_HELPER_LINKS=off
# turns (a) off; ORCH_POLICY_LINKS=off turns (b) off. Only ever adds files (RA-3).
RELATED_HELPER_LINKS_KEY = "related_helper_links"
RELATED_HELPER_LINKS_VAR = "ORCH_HELPER_LINKS"
_HELPER_LINKS_MAX_DEFAULT = 40
SIT_MEMBER_POLICY_LINKS_KEY = "sit_member_policy_links"
SIT_MEMBER_POLICY_LINKS_VAR = "ORCH_POLICY_LINKS"


def _helper_links_cfg() -> Optional[tuple]:
    """(globs, max_files) from repos.yaml related_helper_links; None when absent, off or malformed (warned)."""
    raw = ACTIVE_REPO_CONFIG.get(RELATED_HELPER_LINKS_KEY)
    if raw is None or os.environ.get(RELATED_HELPER_LINKS_VAR, "").strip().lower() == "off":
        return None
    mx = raw.get("max_files") if isinstance(raw, dict) else None
    ok = (isinstance(raw, dict) and set(raw) <= {"globs", "max_files"} and isinstance(raw.get("globs"), list)
          and raw["globs"] and all(isinstance(g, str) and g.strip() for g in raw["globs"])
          and (mx is None or (isinstance(mx, int) and not isinstance(mx, bool) and mx > 0)))
    if not ok:
        log.warning(f"⚠️  Gate: repos.yaml {RELATED_HELPER_LINKS_KEY} is malformed ({{globs: [helper globs], max_files: "
                    f"N}} expected; got {str(raw)[:120]!r}) — ignored; the related set is as before")
        return None
    return [g.strip() for g in raw["globs"]], (mx or _HELPER_LINKS_MAX_DEFAULT)


def _helper_links(repo_path: Path, files, member: set, changed: set, chosen: set, leg: str, sep: str = ", ") -> tuple:
    """(a) (the suite files not yet chosen that import a helper a changed test imports or the branch changes, how
    said). Never raises: a failure is one warning and nothing added."""
    cfg = _helper_links_cfg()
    if cfg is None:
        return set(), ""
    globs, cap = cfg
    try:
        files = [f for f in files if f in member]
        helpers = set()
        for t in (f for f in files if f in changed):
            helpers |= {h for h in _direct_imports(repo_path, t, frozenset(changed))
                        if h not in member and any(_unit_trigger_hit(h, g) for g in globs)}
        helpers |= {p for p in changed if p not in member and any(_unit_trigger_hit(p, g) for g in globs)}
        if not helpers:
            return set(), ""
        hs = frozenset(helpers)
        users = {h: set() for h in helpers}
        for f in files:
            for h in _direct_imports(repo_path, f, hs) & hs:
                users[h].add(f)
        added, common = set(), []
        for h in sorted(helpers):
            if len(users[h]) > cap:
                common.append(f"{h} ({len(users[h])})")
                log.info(f"🎯 {leg} gate: helper {h} not linked — imported by {len(users[h])} suite files > "
                         f"{RELATED_HELPER_LINKS_KEY}.max_files {cap}; too common to be a link")
                continue
            added |= users[h]
        added -= chosen
        return added, (f"{sep}+ {len(added)} sharing a mock / fixture helper with the change ({RELATED_HELPER_LINKS_KEY}: "
                       f"{len(helpers)} helper(s)" + (f"; {len(common)} too common (> {cap}): {', '.join(common[:2])}"
                                                      + (" …" if len(common) > 2 else "") if common else "") + ")")
    except Exception as e:   # a link never breaks the gate: the set as before
        log.warning(f"⚠️  {leg} gate: {RELATED_HELPER_LINKS_KEY} not applied ({type(e).__name__}: {e}) — the related "
                    f"set is as before")
        return set(), ""


def _sit_policy_links(repo_path: Path, files, changed: set, chosen: set) -> tuple:
    """(b) (the SIT files not yet chosen that hold a member-token marker, when the diff touches a member AccessPolicy
    path; how said). Never raises: a failure is one warning and nothing added."""
    raw = ACTIVE_REPO_CONFIG.get(SIT_MEMBER_POLICY_LINKS_KEY)
    if raw is None or os.environ.get(SIT_MEMBER_POLICY_LINKS_VAR, "").strip().lower() == "off":
        return set(), ""
    ok = (isinstance(raw, dict) and set(raw) == {"when", "markers"}
          and all(isinstance(raw[k], list) and raw[k] and all(isinstance(x, str) and x.strip() for x in raw[k])
                  for k in ("when", "markers")))
    if not ok:
        log.warning(f"⚠️  SIT gate: repos.yaml {SIT_MEMBER_POLICY_LINKS_KEY} is malformed ({{when: [globs], markers: "
                    f"[text]}} expected; got {str(raw)[:120]!r}) — ignored; the related set is as before")
        return set(), ""
    try:
        hit = sorted(p for p in changed if any(_unit_trigger_hit(p, g.strip()) for g in raw["when"]))
        if not hit:
            return set(), ""
        markers = [m for m in raw["markers"] if m.strip()]
        added = set()
        for f in files:
            if f in chosen:
                continue
            try:
                text = (repo_path / f).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(m in text for m in markers):
                added.add(f)
        return added, (f"; + {len(added)} member-token SIT(s) for a member AccessPolicy change "
                       f"({SIT_MEMBER_POLICY_LINKS_KEY}: touched {hit[0]}" + (f" +{len(hit) - 1} more" if len(hit) > 1
                                                                              else "") + ")")
    except Exception as e:
        log.warning(f"⚠️  SIT gate: {SIT_MEMBER_POLICY_LINKS_KEY} not applied ({type(e).__name__}: {e}) — the related "
                    f"set is as before")
        return set(), ""


# ── [MEMBER-SIT-SWEEP-GATE-1] rule #21 as code: a member read-path change runs every member-token SIT ────────────────
# S7-CORE-88 Lane OR3 (Lane RM 19:00 Measured gap; RA-3: only adds SIT files to a gate, never removes one). Rule #21:
# "policy-changing routes sweep every member-token SIT + src/lib/release, never capped". MFT1 (fc587e30) changed
# server/fhir-proxy.ts + src/lib/fhir/member-free-text.ts and C31G (a9c7c0c4) src/lib/fhir/member-free-text.ts +
# src/lib/release/release-wait-queue.ts — what the member back end sends her — yet both gates said "sit: no SIT file
# relates to this diff" (member-vitals-read-1 reaches fhir-proxy through server/router: two hops; (f) names only
# AccessPolicy paths), and the 12-18 nightly went red on member-vitals-read-1 (Kanban 2011, route 00rmv1).
# repos.yaml `sit_member_read_links: {when: [globs], from: [files], markers: [text]}` — the member read path is
#   · a changed NON-test path matching a `when` glob (the read proxy, the member guards, the generated allowlist /
#     release map and the read-map docs they are generated from, src/lib/release, the src/lib/fhir member filters), or
#   · a changed NON-test file that a `from` file (the read proxy) directly imports — read from the branch's own code
#     each route (the one-hop resolver), so a new member filter the proxy imports joins without a config edit;
# and it adds every suite SIT file whose text holds a marker (the member SIT views, the live `Spectricom Member`
# policy, a member probe built from buildMemberAccessPolicy). Test-only diffs are not a read-path change. Absent ⇒
# nothing; a malformed value or a failed read is one warning and nothing added. ORCH_MEMBER_READ_LINKS=off turns it off.
# [MEMBER-SWEEP-USED-CODE-1] (TF-5; George 2027-01-01 10:24 ET "Tf5 pl1 : yes"; S7-CORE-102 Lane WV113): `from_used_only:
# true` ⇒ a changed file that is on the read path ONLY because a `from` file imports it sweeps when the change reaches code
# the `from` file really uses (the names it imports and all that those call in that file; ts_used_code.py), or when that
# cannot be told. Is another part of the file changed alone, the SIT files that directly import a changed non-test file
# run instead. A `when` path sweeps as ever. Key absent or ORCH_MEMBER_READ_USED=off ⇒ every change of such a file sweeps.
SIT_MEMBER_READ_LINKS_KEY = "sit_member_read_links"
SIT_MEMBER_READ_LINKS_VAR = "ORCH_MEMBER_READ_LINKS"
SIT_MEMBER_READ_USED_VAR = "ORCH_MEMBER_READ_USED"
_MEMBER_READ_TEST_PATH_RE = re.compile(r"(?:^|/)(?:__tests__|__mocks__|__fixtures__)/|\.(?:test|spec)\.[cm]?[jt]sx?$|^sit/")


def _member_read_cfg() -> Optional[dict]:
    """sit_member_read_links as {when, from, markers, from_used_only}; None when absent, off or malformed (one warning)."""
    raw = ACTIVE_REPO_CONFIG.get(SIT_MEMBER_READ_LINKS_KEY)
    if raw is None or os.environ.get(SIT_MEMBER_READ_LINKS_VAR, "").strip().lower() == "off":
        return None

    def strs(v, need):
        return isinstance(v, list) and (bool(v) or not need) and all(isinstance(x, str) and x.strip() for x in v)

    ok = (isinstance(raw, dict) and {"when", "markers"} <= set(raw) <= {"when", "from", "markers", "from_used_only"}
          and isinstance(raw.get("from_used_only", False), bool)
          and strs(raw.get("when"), True) and strs(raw.get("markers"), True) and strs(raw.get("from", []), False))
    if not ok:
        log.warning(f"⚠️  SIT gate: repos.yaml {SIT_MEMBER_READ_LINKS_KEY} is malformed ({{when: [globs], from: "
                    f"[files], markers: [text]}} expected; got {str(raw)[:120]!r}) — ignored; the related set is as before")
        return None
    return {**{k: [x.strip() for x in raw.get(k, [])] for k in ("when", "from", "markers")},
            "from_used_only": raw.get("from_used_only", False)}


def _member_read_hits(repo_path: Path, cfg: dict, changed: set) -> list:
    """The changed non-test paths on the member read path: a `when` glob, or a direct import of a `from` file."""
    src = {p for p in changed if not _MEMBER_READ_TEST_PATH_RE.search(p)}
    hit = {p for p in src if any(_unit_trigger_hit(p, g) for g in cfg["when"])}
    also = frozenset(src)
    for f in cfg["from"]:
        hit |= _direct_imports(repo_path, f, also) & also
    return sorted(hit)


def _member_read_used(repo_path: Path, cfg: dict, path: str, base: str) -> tuple:
    """[MEMBER-SWEEP-USED-CODE-1] (answer, why): does the change of `path` since `base` reach code that a `from` file uses?
    True, False, or None: it cannot be told. `path` is read from the branch's own tree and from `base`."""
    def at_base(p: str) -> str:
        r = subprocess.run(["git", "-C", str(repo_path), "show", f"{base}:{p}"], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise ts_used_code.CannotTell(f"{p} is not at {base[:7]}")
        return r.stdout

    why = "no file was asked"
    try:
        before, after = at_base(path), (repo_path / path).read_text(encoding="utf-8")
        for f in cfg["from"]:
            if path not in _direct_imports(repo_path, f, frozenset({path})):
                continue

            def is_it(spec: str, here=posixpath.dirname(f)) -> bool:
                p = posixpath.normpath(posixpath.join(here, spec.split("?", 1)[0]))
                stem = p.rsplit(".", 1)[0] if p.endswith((".js", ".jsx")) else p
                return path in (p, *(stem + e for e in _IMPORT_EXTS), *(f"{p}/index{e}" for e in _IMPORT_EXTS))

            want = (ts_used_code.wanted((repo_path / f).read_text(encoding="utf-8"), is_it)
                    | ts_used_code.wanted(at_base(f), is_it))
            answer, why = ts_used_code.used(want, before, after)
            if answer is not False:
                return answer, why
            why = f"{why}; {posixpath.basename(f)} uses {', '.join(sorted(want)[:3])}" + (" ..." if len(want) > 3 else "")
    except ts_used_code.CannotTell as e:
        return None, f"it cannot be told: {e}"
    except Exception as e:                           # whatever it is: nothing was judged, so it sweeps
        return None, f"it cannot be told: {type(e).__name__}: {e}"
    return (None, why) if why == "no file was asked" else (False, why)


def _member_read_judged(repo_path: Path, cfg: dict, changed: set, hit: list, base: Optional[str]) -> tuple:
    """[MEMBER-SWEEP-USED-CODE-1] (the paths of `hit` that sweep, how that is said, why none does). All of `hit` and ""
    unless the repo says from_used_only, every one is on the read path by import alone, and none reaches used code."""
    if (not cfg.get("from_used_only") or os.environ.get(SIT_MEMBER_READ_USED_VAR, "").strip().lower() == "off"
            or any(_unit_trigger_hit(p, g) for p in hit for g in cfg["when"])):
        return hit, "", ""
    if not base:
        return hit, "; the merge base is not known", ""
    said = {p: _member_read_used(repo_path, cfg, p, base) for p in hit}
    sweeps = [p for p in hit if said[p][0] is not False]
    if sweeps:
        return sweeps, "; " + said[sweeps[0]][1], ""
    return [], "", "; ".join(f"{p}: {said[p][1]}" for p in hit)


def _sit_member_read_links(repo_path: Path, files, changed: set, chosen: set, base: Optional[str] = None) -> tuple:
    """(g) (the SIT files not yet chosen that hold a member-token marker, when the diff touches the member read path;
    how said). Never raises: a failure is one warning and nothing added. `base`: the merge base, for from_used_only."""
    cfg = _member_read_cfg()
    if cfg is None:
        return set(), ""
    try:
        hit = _member_read_hits(repo_path, cfg, changed)
        if not hit:
            return set(), ""
        on_path, near = hit, set()
        try:                                         # [MEMBER-SWEEP-USED-CODE-1] an error here never loses the sweep
            hit, used_said, spared = _member_read_judged(repo_path, cfg, changed, on_path, base)
            if not hit:
                near = _direct_importers(repo_path, files, {p for p in changed if not _MEMBER_READ_TEST_PATH_RE.search(p)})
        except Exception as e:
            hit, used_said, spared = on_path, f"; it cannot be told: {type(e).__name__}: {e}", ""
        if not hit:                                  # what the read path uses is as it was
            return near - set(chosen), (f"; no member-token sweep ({SIT_MEMBER_READ_LINKS_KEY}: from_used_only; {spared}); "
                                        f"+ {len(near - set(chosen))} that directly import a changed file")
        added, holding = set(), 0
        for f in files:
            try:
                text = (repo_path / f).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(m in text for m in cfg["markers"]):
                holding += 1
                if f not in chosen:
                    added.add(f)
        return added, (f"; + {len(added)} member-token SIT(s) for a member read-path change ({holding} hold a marker; "
                       f"{SIT_MEMBER_READ_LINKS_KEY}: touched {hit[0]}" + (f" +{len(hit) - 1} more" if len(hit) > 1
                                                                          else "") + f"{used_said}; rule #21, never capped)")
    except Exception as e:
        log.warning(f"⚠️  SIT gate: {SIT_MEMBER_READ_LINKS_KEY} not applied ({type(e).__name__}: {e}) — the related "
                    f"set is as before")
        return set(), ""


# ── [ORCH-ROUTE-TIME-1] T-2 · the source scanners every related-only run carries (Kanban 698) ────────────────────────
# A unit test that reads the source tree (readdirSync / globSync / git ls-files) is related to no file by its imports,
# so a related-only run never selected it and a nightly full gate was the first to see it red. repos.yaml
# `unit_always_files` (a list of test files) joins every related set when the diff changes non-test source.
# [ORCH-LEAN-GATE-1] only the fast ones are listed (each at most 3.0 s, measured; the list's comment says when).
UNIT_ALWAYS_FILES_KEY = "unit_always_files"
UNIT_ALWAYS_VAR = "ORCH_UNIT_ALWAYS"   # `off` ⇒ no union: the related set is vitest's (and unit_related_extra's)
# [ORCH-LEAN-GATE-1] TC-6: a guard is kept per route by risk, not by stopwatch. repos.yaml: `unit_always_risk_globs`
# (risk classes, _unit_trigger_hit patterns) — a listed guard matching one ALWAYS joins; `unit_always_max_s` +
# `unit_always_slow_s` ({file: measured seconds}) — any other guard measured above the cut runs nightly only.
UNIT_ALWAYS_MAX_S_KEY = "unit_always_max_s"
UNIT_ALWAYS_SLOW_KEY = "unit_always_slow_s"
UNIT_ALWAYS_RISK_KEY = "unit_always_risk_globs"


def _unit_always_nightly_only(listed: set) -> tuple:
    """[ORCH-LEAN-GATE-1] TC-6: (the listed guards that run nightly only, how said). A guard is nightly-only when it is
    measured above unit_always_max_s AND matches no unit_always_risk_globs pattern. A malformed key keeps every guard
    (the decision fails toward more testing), said; with a cut set, a missing, empty or non-string risk list is
    malformed (verifier r3 B1: without it every slow safety guard would go nightly)."""
    cut, slow, risk = (ACTIVE_REPO_CONFIG.get(k) for k in
                       (UNIT_ALWAYS_MAX_S_KEY, UNIT_ALWAYS_SLOW_KEY, UNIT_ALWAYS_RISK_KEY))
    if cut is None:
        return set(), ""
    bad = [k for k, v, ok in ((UNIT_ALWAYS_MAX_S_KEY, cut, isinstance(cut, (int, float)) and not isinstance(cut, bool)),
                              (UNIT_ALWAYS_SLOW_KEY, slow, slow is None or isinstance(slow, dict)),
                              (UNIT_ALWAYS_RISK_KEY, risk, isinstance(risk, list) and bool(risk)
                               and all(isinstance(g, str) and g.strip() for g in risk))) if not ok]
    if bad:
        log.warning(f"⚠️  Unit gate: repos.yaml {', '.join(bad)} malformed — every listed guard runs")
        return set(), ""
    slow = {_norm_test_path(str(f)): v for f, v in (slow or {}).items()}
    risk = [g.strip() for g in risk]
    nightly = {f for f in listed if isinstance(slow.get(f), (int, float)) and slow[f] > cut
               and not any(_unit_trigger_hit(f, g) for g in risk)}
    kept_slow = sorted(f for f in listed if isinstance(slow.get(f), (int, float)) and slow[f] > cut and f not in nightly)
    return nightly, (f"; {len(kept_slow)} slow guard(s) kept by risk ({UNIT_ALWAYS_RISK_KEY}), {len(nightly)} slow "
                     f"non-risk guard(s) nightly only (> {cut}s)")


def _unit_always(member: set, chosen: set) -> tuple:
    """(the listed files in the suite not yet chosen, `, + N always-run (unit_always_files)` or ""). A malformed key
    is one warning and nothing added."""
    raw = ACTIVE_REPO_CONFIG.get(UNIT_ALWAYS_FILES_KEY)
    if raw is None or os.environ.get(UNIT_ALWAYS_VAR, "").strip().lower() == "off":
        return set(), ""
    if not isinstance(raw, list) or not all(isinstance(f, str) and f.strip() for f in raw):
        log.warning(f"⚠️  Unit gate: repos.yaml {UNIT_ALWAYS_FILES_KEY} is malformed (a list of test files expected; "
                    f"got {str(raw)[:120]!r}) — ignored")
        return set(), ""
    listed = {_norm_test_path(f.strip()) for f in raw}
    nightly, nightly_said = _unit_always_nightly_only(listed)   # [ORCH-LEAN-GATE-1] TC-6: by risk, then by time
    add = ((listed - nightly) & member) - chosen
    return add, (f", + {len(add)} always-run ({UNIT_ALWAYS_FILES_KEY}: {len(listed & member)} of {len(listed)} "
                 f"listed are in the suite{nightly_said})")


# ── [ORCH-PREFLIGHT-READMAP-1] G-C1 · declared extras the import graph cannot see (Kanban 601, 341n6b F-1) ─────────
# scripts/__tests__/gen-member-allowlist.test.ts reads docs/portal-read-map.md (and the call-site files the map names)
# with readFileSync, so `vitest --changed` never selects it for a change to them. repos.yaml `unit_related_extra`: a
# list of {when: [globs], add: [test files], when_named_in: <doc>} — a diff path matching a `when` glob, or named in
# the doc as a backtick span (a trailing :line / :line-line stripped) that is a file tracked at the head, adds `add`.
UNIT_RELATED_EXTRA_KEY = "unit_related_extra"
_DOC_BACKTICK_RE = re.compile(r"`([^`\n]+)`")
_DOC_LINE_SUFFIX_RE = re.compile(r":\d+(?:-\d+)?$")


def _unit_named_in(repo_path: Path, doc: str) -> set:
    """Paths `doc` names in backticks that are files tracked at `repo_path`'s head (git ls-files); else nothing."""
    try:
        text = (repo_path / doc).read_text(encoding="utf-8", errors="replace")
        r = subprocess.run(["git", "-C", str(repo_path), "ls-files", "-z"], capture_output=True, text=True,
                           timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning(f"⚠️  Unit gate: {UNIT_RELATED_EXTRA_KEY}: {doc} unreadable ({type(e).__name__}) — no path named")
        return set()
    tracked = set((r.stdout or "").split("\0")) if r.returncode == 0 else set()
    spans = {_norm_test_path(_DOC_LINE_SUFFIX_RE.sub("", s.strip())) for s in _DOC_BACKTICK_RE.findall(text)}
    return {s for s in spans if s in tracked}


# [SF23-HASHED-ANSWER-MAP-1] (L-745; George 2026-12-09 19:18 ET "Yes to P1–P5"): a test that pins a sha256 of a whole
# answer holds no literal, so neither the import graph nor the literal expansion relates it to a label change inside the
# answer (1306r → SMALL-FIXES-23 red on main 17:02 → 22:19). repos.yaml `unit_hashed_answers`: rules of the same shape,
# read as more `unit_related_extra` rules (their own key, so the read-map list stays as it is).
UNIT_HASHED_ANSWERS_KEY = "unit_hashed_answers"


def _unit_related_extra(repo_path: Path, changed: set, member: set, chosen: set) -> tuple:
    """G-C1: (the suite files the declared rules add for `changed`, `, + N declared extra (unit_related_extra: …)`
    or ""). A malformed entry is one warning line and adds nothing — today's related set, never an exception.
    [SF23-HASHED-ANSWER-MAP-1] the `unit_hashed_answers` rules are read after the `unit_related_extra` ones."""
    raw = ACTIVE_REPO_CONFIG.get(UNIT_RELATED_EXTRA_KEY)
    hashed = ACTIVE_REPO_CONFIG.get(UNIT_HASHED_ANSWERS_KEY)
    if hashed is not None:
        raw = ((raw if isinstance(raw, list) else [] if raw is None else [raw])
               + (hashed if isinstance(hashed, list) else [hashed]))
    if raw is None:
        return set(), ""
    ok = isinstance(raw, list) and all(
        isinstance(r, dict) and set(r) <= {"when", "add", "when_named_in"}
        and isinstance(r.get("add"), list) and r["add"] and all(isinstance(a, str) and a.strip() for a in r["add"])
        and isinstance(r.get("when", []), list) and all(isinstance(w, str) and w.strip() for w in r.get("when", []))
        and (r.get("when") or isinstance(r.get("when_named_in"), str))
        and (r.get("when_named_in") is None or (isinstance(r["when_named_in"], str) and r["when_named_in"].strip()))
        for r in raw)
    if not ok:
        log.warning(f"⚠️  Unit gate: repos.yaml {UNIT_RELATED_EXTRA_KEY} is malformed (a list of {{when: [globs], add: "
                    f"[test files], when_named_in: <doc>}} expected; got {str(raw)[:120]!r}) — ignored; the related "
                    f"set is vitest's alone")
        return set(), ""
    try:
        added, said = set(), []
        for r in raw:
            globs = [str(w).strip() for w in r.get("when") or ()]
            hit = sorted(p for p in changed if any(_unit_trigger_hit(p, g) for g in globs))
            doc = (r.get("when_named_in") or "").strip()
            if doc and not hit:
                named = _unit_named_in(repo_path, doc)
                hit = sorted(p for p in changed if p in named)
            if not hit:
                continue
            adds = [_norm_test_path(a) for a in r["add"]]
            new = [a for a in adds if a in member and a not in chosen and a not in added]
            added |= set(new)
            rule = (", ".join(globs) or "-") + (f" or named in {doc}" if doc else "") + " → " + ", ".join(adds)
            said.append(f"+ {len(new)} declared extra ({UNIT_RELATED_EXTRA_KEY}: {rule}; touched {hit[0]}"
                        + (f" +{len(hit) - 1} more" if len(hit) > 1 else "") + ")")
        return added, "".join(f", {s}" for s in said)
    except Exception as e:   # a declared extra never breaks the gate: today's set
        log.warning(f"⚠️  Unit gate: {UNIT_RELATED_EXTRA_KEY} not applied ({type(e).__name__}: {e}) — the related "
                    f"set is vitest's alone")
        return set(), ""


NAMED_TESTS_EXIT = {"green": 0, "red": 1, "not measured": 2}
# The run's own wall: it ends the whole process tree and takes the worktree away. Well under the daemon's
# (queue_daemon.NAMED_TESTS_WALL_S, 1800 s), which would end this process alone and leave both behind.
NAMED_TESTS_TIMEOUT_S = 900


def named_tests(sha: str, files: list) -> int:
    """[RED-ON-MAIN-LIFTS-1] (PL-1) the `named-tests` subcommand for the active repo: `files` alone, on `sha`, in a detached
    worktree, as the gate asks the merge base (_unit_red_at_base). Exit 0: every file was collected, nothing was
    skipped and nothing failed; 1: something failed; 2: not measured (a file is not there, a run without a count, fewer
    files collected than asked, a test skipped). Merges nothing, records nothing, takes no lock."""
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    files = tuple(dict.fromkeys(_norm_test_path(f) for f in files))

    def said(answer: str, why: str) -> int:
        print(f"named-tests {ACTIVE_REPO_NAME} @ {sha[:7]}: {answer} — {why}")
        return NAMED_TESTS_EXIT[answer]

    if not test_cmd or not files:
        return said("not measured", "the repo declares no test_cmd" if not test_cmd else "no file is named")
    gone = [f for f in files if subprocess.run(["git", "-C", str(PROJECT_ROOT), "cat-file", "-e", f"{sha}:{f}"],
                                               capture_output=True).returncode != 0]
    if gone:
        return said("not measured", f"{gone[0]} is not there")
    run = _run_unit_baseline(PROJECT_ROOT, sha, _unit_confirm_cmd(test_cmd, files), NAMED_TESTS_TIMEOUT_S)
    if not _unit_is_measurement(run) or run.failures is None or getattr(run, "load_denied", None):
        return said("not measured", run.error or run.collection or "no summary")
    if run.failures or run.failing_files or run.exit_code != 0:
        return said("red", f"{', '.join(run.failing_files) or 'the run failed'} ({run.failures} failed, exit {run.exit_code})")
    if run.test_files_total != len(files) or not run.tests_passed or run.tests_skipped:
        return said("not measured", f"{run.test_files_total} of {len(files)} file(s) collected, {run.tests_passed or 0} "
                                    f"passed, {run.tests_skipped or 0} skipped")
    return said("green", f"{', '.join(files)}: {run.tests_passed} passed in {run.duration_s:.0f}s")


KNOWN_REDS_SOURCE = "known-reds"   # [ORCH-LEAN-GATE-1] the per-route unit leg's baseline_source
# [ORCH-LEAN-GATE-1] TC-4: a red outside the known reds that fails alone runs ONLY its file(s) once at the merge base;
# red there too ⇒ BLOCKED(environment) `already-red-on-main` (main broke, not the route). Only on a red, never cached.
ALREADY_RED_SIGNAL = "already-red-on-main"
ALREADY_RED_VAR = "ORCH_ALREADY_RED_CHECK"   # `off` ⇒ no merge-base run; the red is FAIL(product), as before TC-4


def _unit_red_at_base(repo_path: Path, base_sha: str, test_cmd: str, files: tuple) -> tuple:
    """[ORCH-LEAN-GATE-1] TC-4: (the files of `files` that fail at merge base `base_sha` too, note). Only the files that
    exist at the base run, in one detached-worktree run of just those files; nothing is cached or stored as a baseline.
    A run that does not measure ⇒ () and said — the red stays the route's (FAIL(product), as before)."""
    there = tuple(f for f in files if subprocess.run(["git", "-C", str(repo_path), "cat-file", "-e", f"{base_sha}:{f}"],
                                                     capture_output=True).returncode == 0)
    if not there:
        note = f"none of {', '.join(files)} exists at merge-base {base_sha[:7]} — new on this route"
        log.info(f"🧪 Unit gate: already-red check — {note}")
        return (), note
    run = _run_unit_baseline(repo_path, base_sha, _unit_confirm_cmd(test_cmd, there))
    if not _unit_is_measurement(run) or run.failures is None:
        note = (f"the merge-base {base_sha[:7]} run of {', '.join(there)} did not measure "
                f"({run.error or run.collection or 'no summary'}) — the red is judged the route's")
        log.warning(f"⚠️  Unit gate: already-red check — {note}")
        return (), note
    red = tuple(f for f in there if f in set(run.failing_files))
    note = (f"merge-base {base_sha[:7]} run of {len(there)} file(s) in {run.duration_s:.1f}s — red there too: "
            f"{', '.join(red) or 'none'}; green there: {', '.join(f for f in there if f not in red) or 'none'}")
    log.info(f"🧪 Unit gate: already-red check (TC-4) — {note}")
    return red, note


def _unit_known_reds(repo_name: str, files: Optional[tuple]) -> tuple:
    """[ORCH-LEAN-GATE-1] the per-route unit baseline, never measured: (run, source, note) — the newest full gate's
    unit failure list (state/full-gate-<repo>.json: its result, else the newest history entry that has one), plus
    the files that full gate confirmed flaky, restricted to `files` (None ⇒ all). A red outside it that fails alone
    is FAIL(product). No list ⇒ an empty one, said: every red is judged new."""
    f = full_gate_state_file(repo_name)
    st = _read_marker(f) or {}
    unit = st.get("unit") if isinstance(st.get("unit"), dict) else {}
    pick = None
    if isinstance(unit.get("failing_files"), list):
        pick = (st.get("sha"), st.get("finished_at") or st.get("started_at"), st.get("trigger"),
                unit["failing_files"], unit.get("flaky") if isinstance(unit.get("flaky"), list) else [])
    else:
        for h in reversed(st.get("history") or []):
            if isinstance(h, dict) and isinstance(h.get("unit_failing_files"), list):
                pick = (h.get("sha"), h.get("at"), "history", h["unit_failing_files"], [])
                break
    if pick is None:
        known, said = (), f"{f.name} holds no full-gate unit failure list — every red is judged new"
    else:
        sha, at, trigger, failing, flaky = pick
        known = tuple(sorted({_norm_test_path(str(x)) for x in failing + flaky}))
        said = (f"{f.name}: full gate at {str(sha)[:7]} ({str(at)[:16]}, {trigger}) — {len(failing)} failing + "
                f"{len(flaky)} flaky file(s)")
    mine = tuple(x for x in known if files is None or x in set(files))
    note = f"known reds on {MERGE_TARGET}, not measured per route: {said}; {len(mine)} of them in this run's files"
    log.info(f"📋 Unit gate: known reds = the newest full-gate failure list ({said}); a red outside it that fails "
             f"alone is FAIL(product)")
    return (UnitSuiteRun(ref=f"known reds ({said})", exit_code=1 if mine else 0, failures=len(mine),
                         failing_files=mine, failures_source="derived", count_comparable=False),
            KNOWN_REDS_SOURCE, note)


def _count_word(branch: int, baseline: int) -> str:
    """[ORCH-UNIT-GATE-WORDING-1] G-D1: how the branch's failure count stands against the baseline's."""
    return "below" if branch < baseline else "equal to" if branch == baseline else "above"


def _count_said(run) -> str:
    """[ORCH-UNIT-GATE-WORDING-1] G-D3: a run's failure count as a gate detail writes it — `<n> (derived)` when it came
    from the fallback subtraction, as `collection` writes it."""
    return f"{run.failures} (derived)" if run.failures_source == "derived" else f"{run.failures}"


def run_unit_gate(repo_path: Path, branch_name: Optional[str] = None,
                  archive_path: Optional[Path] = None, diff: Optional["BranchDiff"] = None,
                  scope: Optional[UnitScope] = None) -> UnitGateOutcome:
    """Baseline unit-suite gate. Halts iff the branch has a confirmed regression.

    [ORCH-6b] decision 1 — a regression is a named test FILE that fails in isolation on the
    branch and did not fail at the merge base. That, and only that, produces FAIL(product).
    The failure-COUNT delta is measured, logged and cached as evidence, but never appears in
    the boolean that decides the verdict — the same tree measures too noisily run to run for
    a count alone to carry signal.
    §2.4 — zero collection is BLOCKED(environment), never FAIL(product) and never a PASS.

    [ORCH-UNIT-RELATED-1] `diff` (run_pre_merge_gates' — a direct call passes none and runs the whole suite, exactly
    as before): the branch leg runs the related files (_unit_scope) or the full suite and says why; with related
    files the baseline is _unit_known_reds' ([ORCH-LEAN-GATE-1]: the newest full gate's failure list, never a merge
    base measured per route), and the rule below is the same rule.

    [ORCH-ROUTE-TIME-1] `scope`: the _unit_scope run_pre_merge_gates already computed for `diff` (its preflight-reuse
    check), so the unit listing pair runs once a route; None ⇒ computed here, as before.
    """
    started = time.time()
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    if not test_cmd or ACTIVE_REPO_NAME not in _unit_gate_eligible_repos():
        # AC-O3-02: no declared command ⇒ no unit gate, and that is a stated decision, not a
        # silent skip. Do NOT invent a default command for a repo that has not declared one.
        log.info(f"🚪 Unit gate: repo '{ACTIVE_REPO_NAME}' declares no test_cmd — ungated by policy")
        return UnitGateOutcome(passed=True, signal="ungated",
                               detail=f"{ACTIVE_REPO_NAME}: no test_cmd in repos.yaml — ungated by policy")
    if not UNIT_GATE_ENABLED:
        log.warning("⏭️  Unit baseline gate BYPASSED (DISABLE_UNIT_GATE) — emergency operator escape")
        return UnitGateOutcome(passed=True, signal="disabled", detail="DISABLE_UNIT_GATE set")
    if not _is_git_work_tree(repo_path):
        # No git working tree ⇒ no route branch and no merge base ⇒ nothing to baseline
        # against. The production callers always hand this a real checkout; this path exists
        # for manual/test invocation and says so loudly rather than inventing a verdict.
        log.warning(f"⚠️  Unit gate: {repo_path} is not a git work tree — no branch to baseline; gate not applicable")
        return UnitGateOutcome(passed=True, signal="not-applicable",
                               detail=f"{repo_path} is not a git work tree")

    base_sha = _unit_merge_base(repo_path, branch_name)
    if not base_sha:
        # A baseline that cannot be measured is not a baseline. §2.2 forbids falling back to
        # a stored number or to main's tip, so this is an environment block, not a product one.
        detail = f"merge-base {MERGE_TARGET}..{branch_name or 'HEAD'} not resolvable in {repo_path}"
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment); baseline cannot be measured")
        return UnitGateOutcome(passed=False, signal="baseline-unresolvable", detail=detail, env=True, ran=True)

    label = branch_name or "HEAD"
    archive = archive_path or SIT_ARCHIVE_DIR
    load_check = _unit_load_check_said("Unit gate")   # [ORCH-FULLGATE-WT-FSDENY-1] G-A4
    # [GATE-OVERLOAD-RERUN-1] the re-gate of an OVERLOADED red runs only its files, alone; that run is the verdict
    rerun = _overload_rerun_gate(repo_path, test_cmd, label, archive, started, archive_path)
    if rerun is not None:
        return rerun
    # [ORCH-UNIT-RELATED-1] what the branch leg runs: one 🎯 line, always, when a diff was handed over
    if scope is None and diff is not None:
        scope = _unit_scope(repo_path, test_cmd, diff)
    if scope is not None and not scope.capable:
        log.info(f"🎯 Unit gate: full suite: {scope.reason}")
        scope = None
    branch_cmd, scope_label = test_cmd, None
    if scope is not None and scope.files == ():
        log.info(f"🎯 Unit gate: related 0/{scope.total} files — {scope.reason}; nothing run, PASS for this leg")
        return _unit_done(UnitGateOutcome(passed=True, signal="not-applicable", detail=scope.reason, scope="none",
                                          scope_reason=scope.reason), started, repo_path, archive_path)
    if scope is not None and scope.files:
        branch_cmd = _unit_gate_branch_cmd(repo_path, test_cmd, scope.files)
        scope_label = f"related {len(scope.files)}/{scope.total}"
        log.info(f"🎯 Unit gate: related {len(scope.files)}/{scope.total} files — {scope.reason} (the full suite runs "
                 f"nightly and before every tester session, never per route)")
    elif scope is not None:
        scope_label = f"full {scope.total or '?'}"
        log.info(f"🎯 Unit gate: full suite: {scope.reason}")
    log.info(f"🧪 Unit baseline gate [{ACTIVE_REPO_NAME}]: {branch_cmd} — branch {label} vs merge-base {base_sha[:7]}")
    # [ORCH-BASELINE-REUSE-1] R3 · R2e: is the tree the branch leg measures a commit? HEAD before == after it, and
    # nothing outside briefs_subdir uncommitted or untracked before it (git-ignored paths are not the commit's either
    # way). Recorded on the outcome for the landing's cache store; no verdict reads it.
    tip, tree_why, briefs = _git_read("git rev-parse HEAD", repo_path), None, _active_briefs_subdir()
    try:
        st = subprocess.run(["git", "-C", str(repo_path), "--no-optional-locks", "status", "--porcelain",
                             "--untracked-files=all", "-z"], capture_output=True, text=True, timeout=120)
        fields = st.stdout.split("\0") if st.returncode == 0 and isinstance(st.stdout, str) else None
    except Exception:
        fields = None
    if not tip or fields is None:
        tree_why = "HEAD or `git status` could not be read before it"
    else:
        dirty, it = [], iter(fields)
        for f in it:   # `XY path`, and a rename's or copy's source path as the next field
            for p in [f[3:]] + ([next(it, "")] if f[:1] in ("R", "C") else []):
                if p and not _under_subdir(p, briefs):
                    dirty.append(p)
        if dirty:
            tree_why = (f"uncommitted outside {briefs}/ before it: {', '.join(dirty[:5])}"
                        + (f", … +{len(dirty) - 5} more" if len(dirty) > 5 else ""))
    branch_run = _run_unit_suite(branch_cmd, repo_path, label)
    after = _git_read("git rev-parse HEAD", repo_path)
    if tree_why is None and after != tip:
        tree_why = f"HEAD moved during it ({tip[:7]} → {after[:7] or '?'})"
    log.info(f"🧪 Unit gate branch run — {branch_run.describe}")
    # [GATE-OVERLOAD-CLASSIFY-1] the leg's load evidence, read before _judge_leg records it, and heavy.lock at its end
    branch_load = _leg_load_said("unit-branch", branch_run.clocks, archive) if _overload_on() else None
    holders = _heavy_lock_holders() if _overload_on() else ()
    branch_run.clock = _judge_leg("unit-branch", branch_run.clocks, archive,
                                  red=branch_run.exit_code != 0 or bool(branch_run.failures),
                                  completed=branch_run.error is None)

    confirm_errors: dict = {}   # [ORCH-FULLGATE-WT-FSDENY-1] G-B1: filled when a file is newly failing
    ovl: Optional[dict] = None   # [GATE-OVERLOAD-CLASSIFY-1] set when a file is newly failing (and ORCH_OVERLOAD on)

    def _finish(o: UnitGateOutcome) -> UnitGateOutcome:
        o.branch_sha, o.branch_tree_why = tip or None, tree_why
        if ovl is not None and o.overload is None:
            o.overload = ovl
            if ovl.get("overloaded"):   # status / census read the record (GATE-OVERLOAD-STATUS-1)
                _overload_record(archive, {"kind": "route", "run": f"route:{label}", "files": ovl.get("files"),
                                           "judgement": {k: v for k, v in ovl.items() if k != "request"},
                                           "verdict": o.signal or ("PASS" if o.passed else "red"),
                                           **({"request": ovl["request"]} if ovl.get("request") else {})})
        if confirm_errors and o.confirm_errors is None:
            o.confirm_errors = dict(confirm_errors)
        if scope is not None:
            o.scope, o.scope_reason, o.branch_cmd = scope_label, scope.reason, branch_cmd
            o.related_files = tuple(scope.files or ())
        return _unit_done(o, started, repo_path, archive_path)

    baseline_run = None
    baseline_note = None
    if branch_run.error == "timeout":
        detail = f"branch suite exceeded {UNIT_GATE_TIMEOUT}s — no product verdict was produced"
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment)")
        return _finish(UnitGateOutcome(passed=False, signal="timeout", detail=detail, env=True,
                                       ran=True, branch=branch_run))
    if branch_run.tests_total == 0 or branch_run.test_files_total == 0:
        # §2.4 / AC-O3-07: a green exit over an empty collection tested nothing.
        detail = f"branch suite collected NOTHING ({branch_run.collection}) — nothing was tested"
        signal = "zero-collection"
        if load_check and branch_run.load_denied:   # [ORCH-FULLGATE-WT-FSDENY-1] and why
            detail, signal = f"{_unit_load_said(branch_run.load_denied)}; {detail}", UNIT_LOAD_SIGNAL
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment), not PASS, not FAIL(product)")
        return _finish(UnitGateOutcome(passed=False, signal=signal, detail=detail, env=True,
                                       ran=True, branch=branch_run))

    # [ORCH-5]'s green-branch fast path is the one consumer of `failures` that reads an
    # ABSOLUTE threshold rather than a delta, so it is the one the [ORCH-8] correction
    # actually moves. Before the fix, clinical-mp's 8 skipped + 4 todo were counted as 12
    # failures, so a branch with nothing genuinely failing reported 12 and this path was
    # UNREACHABLE for that repo — it paid for a baseline leg it did not need, every route.
    # The threshold itself is unchanged: 0 still means 0, it is now simply true when the
    # suite is in fact green. `exit_code == 0` still guards it, so a red run cannot slip
    # through on a mis-parse.
    branch_green = branch_run.exit_code == 0 and not branch_run.failing_files and (branch_run.failures or 0) == 0
    if branch_green and UNIT_GATE_SKIP_BASELINE_WHEN_GREEN:
        baseline_note = (f"not measured — branch is fully green (0 failures); no baseline can make "
                         f"a green branch a regression (merge-base {base_sha[:7]})")
        # AC-O5-05: even the skip declares its provenance, so the verdict never reads as if a
        # measurement happened.
        baseline_source = "not-needed"
        log.info(f"✅ UNIT BASELINE GATE PASSED — branch green: {branch_run.describe}; baseline {baseline_note}")
        return _finish(UnitGateOutcome(passed=True, ran=True, branch=branch_run,
                                       baseline_note=baseline_note, baseline_source=baseline_source,
                                       detail=f"branch green ({branch_run.collection})"))

    # [ORCH-5]: measured once per merge base, then reused. The measurement is still OURS and
    # still on the merge base — it is simply not repeated for a commit that has not changed.
    if scope is not None:
        # [ORCH-LEAN-GATE-1] a per-route leg measures no baseline: the known reds on main (the newest full gate's list)
        baseline_run, baseline_source, baseline_note = _unit_known_reds(ACTIVE_REPO_NAME, scope.files)
    else:
        baseline_run, baseline_source, baseline_note = _unit_baseline_measure_or_reuse(
            repo_path, base_sha, test_cmd, archive_path or SIT_ARCHIVE_DIR, ACTIVE_REPO_NAME)

    if baseline_source == "implausible":
        # [BASELINE-TRUST-1] P-BASE: the branch has failures, so any verdict here is a comparison,
        # and neither baseline leg's clock supports one — never PASS, never FAIL(product).
        detail = (f"the BASELINE at {base_sha[:7]} cannot be trusted — {baseline_note}; the branch's "
                  f"{branch_run.failures} failure(s) were compared against nothing")
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment), not PASS, not FAIL(product)")
        return _finish(UnitGateOutcome(passed=False, signal="baseline-clock-implausible", detail=detail,
                                       env=True, ran=True, branch=branch_run, baseline=baseline_run,
                                       baseline_note=baseline_note, baseline_source=baseline_source))

    if baseline_source == "unmeasurable" or baseline_run is None or not _unit_is_measurement(baseline_run):
        # AC-O5-04: a timeout here means the MEASUREMENT failed, not the product. Say that in
        # those words — the first live run of this gate reported `baseline-unmeasurable
        # (timeout)` and the branch was correctly preserved; the wording must keep making
        # clear that nothing was learned about the code.
        why = (baseline_run.error if baseline_run else None) or (baseline_run.collection if baseline_run else None) or "no measurement"
        if why == "timeout":
            why = (f"timeout — the baseline suite exceeded its "
                   f"{_unit_suite_timeout(UNIT_BASELINE_REF_PREFIX)}s budget")
        detail = (f"the BASELINE MEASUREMENT at {base_sha[:7]} failed ({why}) — this says nothing "
                  f"about the branch; the comparison simply cannot be made")
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment), not FAIL(product)")
        return _finish(UnitGateOutcome(passed=False, signal="baseline-unmeasurable", detail=detail, env=True,
                                       ran=True, branch=branch_run, baseline=baseline_run,
                                       baseline_note=baseline_note, baseline_source=baseline_source))

    if branch_run.failures is None or baseline_run.failures is None:
        # Both sides red with output we cannot parse: we cannot tell a regression from
        # pre-existing debt. Say so — a measurement failure is environment, never a silent pass.
        # [ORCH-LANE-1] O5: and when the leg that did not parse died fast, how it died.
        leg, unparsed = ("branch", branch_run) if branch_run.failures is None else ("baseline", baseline_run)
        died = None if unparsed.error else _gate_fast_death(unparsed.exit_code, unparsed.duration_s,
                                                            unparsed.stderr_head)
        detail = (f"suite output did not parse on {leg} "
                  f"(runner={branch_run.runner or baseline_run.runner or 'unrecognised'}); "
                  f"baseline comparison impossible" + (f"; on the {leg} the test command {died}" if died else ""))
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment)")
        return _finish(UnitGateOutcome(passed=False, signal="comparison-unavailable", detail=detail, env=True,
                                       ran=True, branch=branch_run, baseline=baseline_run,
                                       baseline_note=baseline_note, baseline_source=baseline_source))

    # [ORCH-FULLGATE-WT-FSDENY-1] G-A2: a file that could not load on either side is not compared — the rule below
    # runs over the files that loaded, unchanged; with any such file the verdict is never PASS
    unloadable = _unit_unloadable(branch_run, baseline_run) if load_check else {}
    new_files = tuple(sorted(set(branch_run.failing_files) - set(baseline_run.failing_files) - set(unloadable)))
    # S7-CORE-9 [ORCH-6b] decision 1/2: the same tree measures 68/104/106/118 failures across
    # runs on one commit — a count delta carries no signal on its own. It is still measured,
    # logged and cached below, but it never appears in the boolean that decides the verdict.
    worse_count = branch_run.failures > baseline_run.failures and baseline_run.count_comparable

    flakes, regressions, confirm_run = (), (), None
    if new_files:
        # S7-CORE-9 [ORCH-6] decisions 1/2: a single pair of whole-suite runs is not enough
        # evidence for FAIL(product) — confirm the suspect set in isolation before deciding.
        log.info(f"🔬 Unit gate: {len(new_files)} newly-failing file(s) — confirming in "
                 f"isolation before verdict: {', '.join(new_files)}")
        confirm_errors.update({f: list((branch_run.file_errors or {}).get(f, ())) for f in new_files})
        flakes, regressions, confirm_run = _unit_confirm_new_files(repo_path, test_cmd, label, new_files)
        if load_check and regressions and confirm_run is not None and confirm_run.load_denied:
            # a file that could not load ALONE is not confirmed failing: it joins the unloadable files
            gone = _unit_unloadable(confirm_run)
            unloadable.update({f: gone[f] for f in regressions if f in gone})
            regressions = tuple(f for f in regressions if f not in gone)
        confirm_load = (_leg_load_said("unit-confirm", confirm_run.clocks, archive, len(new_files))
                        if confirm_run is not None and _overload_on() else None)
        if confirm_run is not None:
            confirm_run.clock = _judge_leg("unit-confirm", confirm_run.clocks, archive,
                                           red=flakes is None or bool(regressions),
                                           completed=confirm_run.error is None, files=len(new_files))
        if _overload_on():   # [GATE-OVERLOAD-CLASSIFY-1] the judgement; by itself it changes no verdict
            evidence = [f"branch leg {branch_load}"] if branch_load else []
            evidence += [f"branch leg IMPLAUSIBLE {branch_run.clock}"] if branch_run.clock is not None else []
            evidence += [f"confirmation leg {confirm_load}"] if confirm_load else []
            evidence += ([f"confirmation leg IMPLAUSIBLE {confirm_run.clock}"]
                         if confirm_run is not None and confirm_run.clock is not None else [])
            evidence += ([f"heavy.lock held by pid {', '.join(str(p) for p in holders)} at the branch leg's end"]
                         if holders else [])
            ovl = overload_judgement(new_files, branch_run, diff.paths if diff is not None else None, evidence,
                                     *_overload_settings())
            _overload_say(ovl, f"route gate {label}")
        if flakes is None:
            # decision 4: fail closed. A confirmation pass that did not complete is not
            # evidence of health — never PASS, never FAIL(product).
            why = (confirm_run.error if confirm_run else None) or \
                (confirm_run.collection if confirm_run else None) or "no measurement"
            if why == "timeout":
                why = (f"timeout — the confirmation pass exceeded its "
                       f"{_unit_suite_timeout(UNIT_CONFIRM_REF_PREFIX)}s budget")
            rr = _overload_reroute(ovl, new_files, label, tip, tree_why, repo_path, base_sha)   # GATE-OVERLOAD-RERUN-1
            if rr:
                detail = f"{rr}; the confirmation leg could not measure ({why})"
                log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment) {OVERLOAD_SIGNAL}, not FAIL(product)")
                return _finish(UnitGateOutcome(passed=False, signal=OVERLOAD_SIGNAL, detail=detail, env=True,
                                               ran=True, branch=branch_run, baseline=baseline_run,
                                               baseline_note=baseline_note, baseline_source=baseline_source,
                                               confirm=confirm_run))
            detail = (f"newly-failing file(s) {', '.join(new_files)} could not be confirmed in "
                      f"isolation ({why}) — the flake/regression distinction cannot be made")
            log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment), not FAIL(product)")
            return _finish(UnitGateOutcome(passed=False, signal="confirmation-unmeasurable", detail=detail,
                                           env=True, ran=True, branch=branch_run, baseline=baseline_run,
                                           baseline_note=baseline_note, baseline_source=baseline_source,
                                           confirm=confirm_run))
        log.info(f"🔬 Unit gate confirmation — {confirm_run.describe}; "
                 f"flake: {', '.join(flakes) or '(none)'}; regression: {', '.join(regressions) or '(none)'}")
        if flakes and baseline_source in ("cache", "measured"):
            _unit_cache_record_flakes(archive_path or SIT_ARCHIVE_DIR, ACTIVE_REPO_NAME, base_sha,
                                      test_cmd, flakes, repo_path=repo_path)

    already_red, already_note = (), ""
    if (regressions and baseline_source == KNOWN_REDS_SOURCE
            and os.environ.get(ALREADY_RED_VAR, "").strip().lower() != "off"):
        # [ORCH-LEAN-GATE-1] TC-4: off the known-red list and failing alone — red at the merge base too?
        already_red, already_note = _unit_red_at_base(repo_path, base_sha, test_cmd, regressions)
        if already_red and set(already_red) == set(regressions):
            detail = (f"{', '.join(already_red)} fail(s) at merge-base {base_sha[:7]} too — already red on "
                      f"{MERGE_TARGET}, not this route's change ({already_note}); off the known-red list ("
                      f"{baseline_note})" + (f"; flaky in isolation, not blocking: {', '.join(flakes)}" if flakes else ""))
            log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment) {ALREADY_RED_SIGNAL}, not FAIL(product)")
            return _finish(UnitGateOutcome(passed=False, signal=ALREADY_RED_SIGNAL, detail=detail, env=True,
                                           ran=True, branch=branch_run, baseline=baseline_run,
                                           baseline_note=baseline_note, baseline_source=baseline_source,
                                           flaky_files=flakes, confirm=confirm_run))
        regressions = tuple(f for f in regressions if f not in already_red)

    if regressions:
        # AC-O6b-01/02: a regression is a named file confirmed still failing in isolation that
        # did not fail at the merge base — that, and only that, produces FAIL(product). The
        # count is carried along as evidence, never as an independent trigger (AC-O6b-05).
        reasons = [f"newly-failing file(s): {', '.join(regressions)}"]
        if worse_count:
            reasons.append(f"{branch_run.failures} failures vs baseline {baseline_run.failures}")
        if flakes:
            reasons.append(f"flaky in isolation, not blocking: {', '.join(flakes)}")
        if unloadable:   # [ORCH-FULLGATE-WT-FSDENY-1] G-A2: the real failure wins, the load error is still said
            reasons.append(f"also {_unit_load_said(tuple(unloadable.items()))}")
        if already_note:   # [ORCH-LEAN-GATE-1] TC-4: what the merge base said
            reasons.append(f"already-red check: {already_note}")
        detail = (f"unit suite REGRESSED against merge-base {base_sha[:7]} — " + "; ".join(reasons)
                  + f" (baseline {baseline_source})")
        rr = _overload_reroute(ovl, regressions, label, tip, tree_why, repo_path, base_sha)   # GATE-OVERLOAD-RERUN-1
        if rr:
            detail = f"{rr}; the gate alone would say: {detail}"
            log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment) {OVERLOAD_SIGNAL}, not FAIL(product) unless the "
                      f"re-run says so")
            return _finish(UnitGateOutcome(passed=False, signal=OVERLOAD_SIGNAL, detail=detail, env=True,
                                           ran=True, branch=branch_run, baseline=baseline_run,
                                           baseline_note=baseline_note, baseline_source=baseline_source,
                                           flaky_files=flakes, confirm=confirm_run))
        log.error(f"⛔ UNIT BASELINE GATE FAILED — {detail}. BLOCKING: branch stays unmerged.")
        return _finish(UnitGateOutcome(passed=False, signal="regression", detail=detail,
                                       ran=True, branch=branch_run, baseline=baseline_run,
                                       baseline_note=baseline_note, baseline_source=baseline_source,
                                       flaky_files=flakes, confirm=confirm_run))

    if unloadable:
        # [ORCH-FULLGATE-WT-FSDENY-1] G-A2: no regression among the files that loaded, and some files did not —
        # never PASS (the run measured less than the suite), never FAIL(product) (a file that never ran)
        sides = " and ".join(s for s, r in (("branch", branch_run), ("baseline", baseline_run))
                             if r is not None and r.load_denied) or "confirmation"
        detail = (f"{_unit_load_said(tuple(unloadable.items()))} on the {sides} run — no regression among the files "
                  f"that loaded" + (f"; flaky in isolation, not blocking: {', '.join(flakes)}" if flakes else "")
                  + f" (baseline {baseline_source})")
        log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment), not PASS, not FAIL(product)")
        return _finish(UnitGateOutcome(passed=False, signal=UNIT_LOAD_SIGNAL, detail=detail, env=True,
                                       ran=True, branch=branch_run, baseline=baseline_run,
                                       baseline_note=baseline_note, baseline_source=baseline_source,
                                       flaky_files=flakes, confirm=confirm_run))

    # [ORCH-UNIT-GATE-WORDING-1] G-D1: the word follows the counts (never `below` for a higher one); G-D3: a derived
    # count says so, as `collection` does.
    verdict = _count_word(branch_run.failures, baseline_run.failures)
    n_branch, n_base = _count_said(branch_run), _count_said(baseline_run)
    detail = (f"{n_branch} failures, {verdict} the merge-base baseline of "
              f"{n_base} — no new failing file (baseline {baseline_source})")
    not_compared = (f"(baseline {baseline_source}: {len(baseline_run.failing_files)} failing related file(s); counts "
                    f"not compared)")
    if not baseline_run.count_comparable:   # [ORCH-UNIT-RELATED-1] the baseline counts files: say only what holds
        detail = f"{n_branch} failure(s) on the related files — no new failing file {not_compared}"
    if flakes:
        # AC-O6b-01: every newly-failing file confirmed a FLAKE ⇒ PASS regardless of the
        # count delta. Flakes alone never fail the route, but they are still reported, never
        # silently swallowed.
        confirmed = (f"newly-failing file(s) confirmed FLAKY in isolation (passed alone, not blocking): "
                     f"{', '.join(flakes)}")
        detail = (f"{n_branch} failures, {verdict} the merge-base baseline of {n_base} — {confirmed} (baseline "
                  f"{baseline_source})" if baseline_run.count_comparable else
                  f"{n_branch} failure(s) on the related files — {confirmed} {not_compared}")   # G-D2
    elif worse_count:
        # [ORCH-UNIT-FAIL-LABEL-1] F4 (supersedes AC-O6b-03, D-S7CORE42-02): the count rose with no newly-failing
        # file — the extra failing TESTS are named and re-run alone; a rise nobody can name blocks.
        rise = branch_run.failures - baseline_run.failures
        named = bool(branch_run.failing_tests) and baseline_run.failing_tests is not None \
            and (bool(baseline_run.failing_tests) or not baseline_run.failures)
        extras = tuple(sorted(set(branch_run.failing_tests or ()) - set(baseline_run.failing_tests or ())))
        rose = f"count rose from {baseline_run.failures} to {branch_run.failures} with no newly-failing file"
        if not named or len(extras) < rise:
            side = ("branch" if not branch_run.failing_tests else "baseline") if not named else None
            why = (f"the {side} run names no failing test" if side else
                   f"{len(extras)} extra failing test(s) named for a rise of {rise}: {'; '.join(extras) or '(none)'}")
            detail = (f"{rose} — count rose by {rise} and the new failures cannot be named ({why}; baseline "
                      f"{baseline_source})")
            log.error(f"⛔ Unit gate: {detail} — BLOCKED, never PASS. BLOCKING: branch stays unmerged.")
            return _finish(UnitGateOutcome(passed=False, signal="count-rise-unnamed", detail=detail, env=True,
                                           ran=True, branch=branch_run, baseline=baseline_run,
                                           baseline_note=baseline_note, baseline_source=baseline_source))
        files = tuple(sorted({_unit_test_file(t) for t in extras}))
        log.info(f"🔬 Unit gate: {rose} — {len(extras)} extra failing test(s): {'; '.join(extras)}; confirming "
                 f"their file(s) in isolation: {', '.join(files)}")
        confirm_errors.update({f: list((branch_run.file_errors or {}).get(f, ())) for f in files})
        flaky_t, regressions, confirm_run = _unit_confirm_new_files(repo_path, test_cmd, label, files, tests=extras)
        if confirm_run is not None:
            confirm_run.clock = _judge_leg("unit-confirm", confirm_run.clocks, archive,
                                           red=flaky_t is None or bool(regressions),
                                           completed=confirm_run.error is None, files=len(files))
        if flaky_t is None:
            why = (confirm_run.error if confirm_run else None) or \
                (confirm_run.collection if confirm_run else None) or "no measurement"
            detail = (f"{rose}; the extra failing test(s) {'; '.join(extras)} could not be confirmed in isolation "
                      f"({why}) — the flake/regression distinction cannot be made")
            log.error(f"⛔ Unit gate: {detail} — BLOCKED(environment), not FAIL(product)")
            return _finish(UnitGateOutcome(passed=False, signal="confirmation-unmeasurable", detail=detail,
                                           env=True, ran=True, branch=branch_run, baseline=baseline_run,
                                           baseline_note=baseline_note, baseline_source=baseline_source,
                                           confirm=confirm_run))
        if regressions:
            detail = (f"unit suite REGRESSED against merge-base {base_sha[:7]} — {rose}; still failing alone: "
                      f"{'; '.join(regressions)}" + (f"; flaky in isolation, not blocking: {'; '.join(flaky_t)}"
                                                     if flaky_t else "") + f" (baseline {baseline_source})")
            log.error(f"⛔ UNIT BASELINE GATE FAILED — {detail}. BLOCKING: branch stays unmerged.")
            return _finish(UnitGateOutcome(passed=False, signal="regression", detail=detail,
                                           ran=True, branch=branch_run, baseline=baseline_run,
                                           baseline_note=baseline_note, baseline_source=baseline_source,
                                           confirm=confirm_run))
        # flaky TESTS in files that fail at the base too: named in the verdict, not in flaky_files (which are files)
        detail = (f"{rose} — the {len(flaky_t)} extra failing test(s) passed alone (flaky, not blocking): "
                  f"{'; '.join(flaky_t)} (baseline {baseline_source})")
    overloaded = bool(ovl and ovl.get("overloaded"))
    if flakes and overloaded:   # [GATE-OVERLOAD-CENSUS-1] an OVERLOADED run's flakes are not rule #17 sightings
        log.info(f"{OVERLOAD_LINE} flaky file(s) not noted in {FLAKE_LEDGER_FILE} — an OVERLOADED run: "
                 f"{', '.join(flakes)}")
    repeats = _flake_ledger_note(archive_path or SIT_ARCHIVE_DIR, ACTIVE_REPO_NAME, branch_name or "(direct run)",
                                 flakes) if flakes and not overloaded else ()
    if repeats:   # [ORCH-REPEAT-FLAKE-1] rule #17 in code: named, never blocking
        detail += f" — REPEAT FLAKE (rule #17: a Bug Registry row and a fix row are owed): {_repeat_flake_words(repeats)}"
        log.warning(f"🔁 REPEAT FLAKE — {_repeat_flake_words(repeats)} — rule #17: a Bug Registry row and a fix row "
                    f"are owed")
    log.info(f"✅ UNIT BASELINE GATE PASSED — {detail}; baseline {baseline_note}")
    return _finish(UnitGateOutcome(passed=True, ran=True, branch=branch_run, baseline=baseline_run,
                                   baseline_note=baseline_note, baseline_source=baseline_source,
                                   detail=detail, flaky_files=flakes, confirm=confirm_run, repeat_flakes=repeats))


def _unit_done(o: UnitGateOutcome, started: float, repo_path: Path,
               archive_path: Optional[Path]) -> UnitGateOutcome:
    """Stamp the duration and persist the run. AC-O3-06: what the gate collected on BOTH
    sides is written down, in the shape [ORCH-2] established for the SIT gate."""
    o.duration_s = time.time() - started
    # [ORCH-9] AC-O9-03 / §4: the gate reconciles itself. A verdict never quotes a failure
    # count whose own tallies do not sum to the total the runner stated without saying so in
    # the same line — and it says so LOUDLY, because that disagreement means the number and
    # the run it claims to describe have come apart. Pure arithmetic over what was already
    # parsed: nothing is re-run here ([ORCH-2]).
    note = o.tally_note
    if note:
        log.warning(f"⚠️  Unit gate: {note}")
        o.detail = f"{o.detail} | {note}" if o.detail else note
    try:
        _log_unit_outcome(archive_path or SIT_ARCHIVE_DIR, repo_path, o)
    except Exception as e:
        log.warning(f"⚠️  Unit gate: could not persist outcome: {e}")
    return o


# ── [GATE-FAILURE-FINGERPRINT-1] HX-2: a failed gate run's kinds (step · file · error class); alert only on a NEW one ──
# claude/harness-engineering-x-post-review-2026-12-13.md HX-2. Right after a unit / SIT outcome is appended to its log,
# scripts/gate_fingerprint.py reads the run's kinds against every earlier failed run of the same log (FCN1's
# flake_census gives each file's flake sightings). A kind the archive has not seen logs a 🆕 line and pushes ONE
# record-only owner alert (`gate-new-kind`, keyed on the kinds: a kind alerts once); kinds all seen before log one line
# and alert nothing. Read-only on the logs; never raises; never changes a verdict. GATE_FINGERPRINT=off skips it.
GATE_FINGERPRINT_ENV = "GATE_FINGERPRINT"


def _gate_fingerprint_note(source: str, entries: list, archive: Path) -> Optional[dict]:
    """GATE-FAILURE-FINGERPRINT-1: the note for the run just appended to `entries` (source "unit" | "sit"), logged and
    — on a new kind — alerted into the owner-alert dir of the orchestrator dir that holds `archive` (live: ORCH_DIR;
    a test: its tmp dir). Returns the note (None: off, a passed run, or not read)."""
    if os.environ.get(GATE_FINGERPRINT_ENV, "").strip().lower() == "off":
        return None
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "gate_fingerprint", Path(__file__).resolve().parent / "scripts" / "gate_fingerprint.py")
        gf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gf)
        note = gf.gate_note(source, entries)
        if note is None:
            return None
        for line in note["lines"]:
            (log.warning if line.startswith("🆕") else log.info)(line)
        if note["new"]:
            import owner_alert
            log.info("   " + owner_alert.push(gf.ALERT_KIND, note["alert"], key=note["key"],
                                              orch_dir=Path(archive).resolve().parent))
        return note
    except Exception as e:   # noqa: BLE001 — a note, never a verdict
        log.warning(f"⚠️  gate fingerprint not read ({type(e).__name__}: {e}) — the verdict stands")
        return None


# ── [GATE-ERROR-ARCHIVE-1] S7-CORE-85 Lane ORCH2: the failure text the flake census reads ──────────────────────────────
# Rule #17 (D-S7CORE83-08) counts a flaky file from the archive, but a harness fix could not be evidenced: the archive
# kept no per-test error text (a route's unit log kept ≤5 lines per newly-failing FILE; a full gate's only in its
# latest state file — the history drops them). Each route unit gate and each full gate (nightly / on demand) now
# appends, per failed test of each newly-failing file, one JSON line to sit-archive/gate-failure-errors.jsonl — the
# census's own run id, the test id, its first error line and error class (scripts/flake_census.py error_records /
# append_errors). Never raises; never changes a verdict; ORCH_GATE_ERRORS=off writes nothing.
_FULL_GATE_RUN_RE = re.compile(r"full-gate-(?:ondemand-)?(\d{8})-(\d{6})\.log$")   # == flake_census._FG_TS


def _gate_errors_note(archive: Path, run: str, kind: str, files: Optional[dict], failing_tests=(),
                      test_errors: Optional[dict] = None, flaky=(), trigger: str = "",
                      at: Optional[str] = None) -> int:
    """GATE-ERROR-ARCHIVE-1: append the error records of one gate run; the number written (0: off, nothing newly
    failing, or not written — said)."""
    if not files or os.environ.get("ORCH_GATE_ERRORS", "").strip().lower() == "off":
        return 0
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "flake_census_gate_errors", Path(__file__).resolve().parent / "scripts" / "flake_census.py")
        fc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fc)
        recs = fc.error_records(ACTIVE_REPO_NAME, run, at or datetime.now().isoformat(), kind, files,
                                failing_tests=failing_tests, test_errors=test_errors, flaky=flaky, trigger=trigger)
        n = fc.append_errors(archive, recs)
        log.info(f"🧾 gate errors: {n} failed-test line(s) archived for {run} ({fc.GATE_ERRORS})")
        return n
    except Exception as e:   # noqa: BLE001 — a note, never a verdict
        log.warning(f"⚠️  gate errors not archived ({type(e).__name__}: {e}) — the verdict stands")
        return 0


def _log_unit_outcome(archive: Path, repo_path: Path, o: UnitGateOutcome):
    """Append the unit-gate outcome to orchestrator-unit-log.json — same archive dir and same
    entry shape as _log_sit_outcome, carrying BOTH sides' counts so "was this branch worse than
    where it forked from, and by how much?" stays answerable historically."""
    archive.mkdir(parents=True, exist_ok=True)
    log_file = archive / "orchestrator-unit-log.json"
    entries = []
    if log_file.exists():
        try:
            entries = json.loads(log_file.read_text())
        except (json.JSONDecodeError, IOError):
            entries = []

    def _side(r: Optional[UnitSuiteRun]) -> Optional[dict]:
        if r is None:
            return None
        return {"ref": r.ref, "exit_code": r.exit_code, "duration_s": round(r.duration_s, 2),
                "runner": r.runner, "test_files_total": r.test_files_total,
                "tests_total": r.tests_total, "tests_passed": r.tests_passed,
                "failures": r.failures, "tests_skipped": r.tests_skipped,   # [ORCH-8]
                "tests_todo": r.tests_todo, "failures_source": r.failures_source,
                "tests_expected_fail": r.tests_expected_fail,           # [ORCH-TALLY-1]
                "tests_xfailed": r.tests_xfailed, "tests_xpassed": r.tests_xpassed,   # [ORCH-ADMISSION-PARSER-1]
                # [ORCH-9] AC-O9-03: the agreement check, persisted — a later reader can tell
                # whether this entry's number reconciled without re-deriving it.
                "tally_sum": r.tally_sum, "tally_agrees": r.tally_note is None,
                "failing_files": list(r.failing_files),
                "error": r.error}

    entries.append({
        "timestamp": datetime.now().isoformat(),
        "repo": str(repo_path),
        "repo_name": ACTIVE_REPO_NAME,
        "passed": o.passed,
        "signal": o.signal,
        "detail": o.detail,
        "environment": o.env,
        "duration_s": round(o.duration_s, 2),
        "baseline": _side(o.baseline),
        "baseline_note": o.baseline_note,
        "baseline_source": o.baseline_source,   # [ORCH-5] AC-O5-05 / decision 5
        "branch": _side(o.branch),
        "flaky_files": list(o.flaky_files),     # [ORCH-6] AC-O6-06
        # [ORCH-FULLGATE-WT-FSDENY-1] G-B1 optional: each newly-failing file's first error lines (whole-suite run)
        **({"confirm_errors": o.confirm_errors} if o.confirm_errors is not None else {}),
        # [GATE-OVERLOAD-CLASSIFY-1] optional: only an OVERLOADED judgement (with RERUN-1's request) or a re-run
        **({"overload": o.overload} if o.overload and (o.overload.get("overloaded") or o.overload.get("rerun"))
           else {}),
        # [ORCH-UNIT-RELATED-1] optional: only when the per-route leg chose its scope
        **({"scope": o.scope, "scope_reason": o.scope_reason, "related_files": list(o.related_files),
            "branch_cmd": o.branch_cmd} if o.scope else {}),
    })
    log_file.write_text(json.dumps(entries, indent=2))
    _gate_fingerprint_note("unit", entries, archive)     # [GATE-FAILURE-FINGERPRINT-1] HX-2
    if o.confirm_errors and o.branch is not None:        # [GATE-ERROR-ARCHIVE-1] the census's run id: route:<ref>
        _gate_errors_note(archive, f"route:{o.branch.ref}", "route", o.confirm_errors, o.branch.failing_tests,
                          o.branch.test_errors, o.flaky_files, at=entries[-1]["timestamp"])


# ═══════════════════════════════════════════════════════
# PRE-MERGE GATE RUNNER + F-20 CLASSIFIER (S7-CORE-4 [ORCH-1])
# ═══════════════════════════════════════════════════════
def _env_file_keys(path: Optional[Path]) -> set:
    """Key NAMES declared in a dotenv file. Values are discarded at the split and never
    logged (canon §23.9d)."""
    keys = set()
    if not path or not path.is_file():
        return keys
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].lstrip()
            k = line.split("=", 1)[0].strip()
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
                keys.add(k)
    except OSError:
        pass
    return keys


# [ORCH-11] rule 1 — the failing FILES named in the runner output (`FAIL sit/x.test.ts`), so
# the environment verdict says which files were down, not just how many.
_GATE_FAIL_FILE_RE = re.compile(r"^\s*(?:❯\s+)?FAIL\s+(\S+)", re.MULTILINE)
# [F20-SUITE-PHASE-1] S7-CORE-85: the 12-15 full gate's SIT red was said "1 file(s) down at setup" — it was the file's
# afterAll `expect(left).toEqual([])` (observability-member-none :196; the cause a ~0.8 s wall-clock step back after
# the WSL reboot, Medplum refusing a not-yet-valid token). vitest puts a hook's error under "Failed Suites" as a
# suite-level `FAIL <file> [ <file> ]` block and counts no failed test. A block whose first error line is an assertion
# is a beforeAll/afterAll hook's expect, not a file down at setup: rule 1's words name it. The verdict is unchanged.
_SUITE_FAIL_RE = re.compile(r"^\s*(?:❯\s+)?FAIL\s+(\S+)\s+\[\s*\S+\s*\]\s*$", re.MULTILINE)
_HOOK_ASSERT_RE = re.compile(r"^\s*(?:AssertionError\b|expected\b.*\bto\b)")


def _suite_hook_assertions(text: str) -> list:
    """[F20-SUITE-PHASE-1] the files whose suite-level FAIL block opens with an assertion error, sorted."""
    out = set()
    for m in _SUITE_FAIL_RE.finditer(text or ""):
        first = next((l for l in text[m.end():].splitlines() if l.strip()), "")
        if _HOOK_ASSERT_RE.match(first):
            out.add(_norm_test_path(m.group(1)))
    return sorted(out)
# [ORCH-SIT-ISOLATION-ATTRIBUTED-1] D1 — the other form vitest 4.1.4 names a file in: an unhandled error attributed to
# the test file running when it was thrown, printed on stderr AFTER every FAIL line (route 281's only file naming).
_GATE_ERROR_FILE_RE = re.compile(r'This error originated in "([^"\n]+)" test file')


def _classify_gate_failure(gate: str, output: str, repo_path: Path, exit_code: int,
                           tests_failed: Optional[int] = None,
                           files_failed: Optional[int] = None,
                           isolation: Optional[SitIsolation] = None,
                           clock: Optional[ClockViolation] = None) -> GateVerdict:
    """PDLC F-20: BLOCKED(environment) vs FAIL(product) for a red gate. Only the F-20 tables
    decide. The matched token is quoted (≤80 chars); the gate output is never echoed whole.

    S7-CORE-10 [ORCH-11]: two additions, both decided from THIS function's inputs.
      2. Transport-level refusals (429 / ECONNREFUSED / client OperationOutcomeError) are in
         the signal table, and the matched signal is NAMED in the log — the way [ORCH-8] made
         `failures_source` explicit.
      1. `tests_failed == 0` ⇒ BLOCKED(environment), whatever the output says: a red gate with
         ZERO failed assertions is test files down at SETUP with every executed assertion
         passing — an environment verdict by construction. Both false FAIL(product)s of
         2026-09-15 (RM-I-028; the 19-file 429) had exactly this shape. None is UNKNOWN, not 0,
         and never earns it (§2.4); a run with one failed assertion still falls through to the
         product verdict. The caller that has the tallies passes them; a caller that does not
         gets the pre-[ORCH-11] behaviour unchanged.

    S7-CORE-15 [GATE-SIT-2], reached only when rules 2 and 1 were silent:
      3. A failed assertion that passes alone is the batch's, not the product's — decided from
         this function's inputs, like rules 1 and 2 (`isolation`, the SIT gate's SitIsolation).
         An unreadable isolation measurement ⇒ BLOCKED(environment) `isolation-unmeasurable`;
         any file confirmed failing alone ⇒ FAIL(product); only contaminated files ⇒ PASS
         `batch-contamination`, named. No isolation, or a skipped one ⇒ the product fall-through.
         [ORCH-CLOCKGUARD-1] K2: a file confirmed failing alone is FAIL(product) naming it, and rule 4
         never voids it — route 282c's real red was BLOCKED on the isolation leg's outlier clause. A
         violation on the isolation leg itself (`isolation.clock`) is said beside the file ("measured on
         an implausible clock — re-run before believing"); another leg's is said, and changes nothing.

    S7-CORE-16 [GATE-CLOCK-1], the last clause before the product verdict:
      4. A red whose gate timed a leg across a clock jump, a suspend or a > 5× outlier (`clock`,
         the gate's first implausible leg; the outlier only with a boottime missing — ORCH-CLOCKGUARD-1 K1) ⇒ BLOCKED(environment) `clock-implausible`: the
         measurement is not evidence about the product. It never touches rules 1-3's own
         BLOCKED or PASS results — a sleep can manufacture failures, it cannot manufacture passes."""
    text = _ANSI_RE.sub("", output or "")
    for sid, rx, desc in _ENV_BLOCK_SIGNALS_RE:
        m = rx.search(text)
        if m:
            log.info(f"🔎 F-20 {gate} gate: signal '{sid}' matched — {desc}")
            return GateVerdict(GateOutcome.BLOCKED_ENV, gate, sid, f"{desc}; matched '{m.group(0)[:80]}'")
    _, env_path = _gate_env_file(repo_path)
    keys = _env_file_keys(env_path)
    for rx in _ENV_VAR_MISSING_RE:
        for m in rx.finditer(text):
            var = m.group(1)
            if var in keys:
                log.info(f"🔎 F-20 {gate} gate: signal 'env-var-unsourced' matched — {var}")
                return GateVerdict(GateOutcome.BLOCKED_ENV, gate, "env-var-unsourced",
                                   f"gate requires {var}; it is a key in {env_path.name} but did not reach the gate shell")
    if tests_failed == 0:
        down = sorted({_norm_test_path(f) for f in _GATE_FAIL_FILE_RE.findall(text)})
        which = f": {', '.join(down)}" if down else ""
        n = "?" if files_failed is None else files_failed
        hooks = _suite_hook_assertions(text)              # [F20-SUITE-PHASE-1]
        where = (f"{n} file(s) down at setup{which}" if not hooks else
                 f"{n} file(s) red outside a test{which} — a suite hook's assertion (beforeAll/afterAll), not "
                 f"setup: {', '.join(hooks)}")
        log.info(f"🔎 F-20 {gate} gate: signal 'no-failed-assertions' matched — 0 failed assertions, {where}")
        return GateVerdict(GateOutcome.BLOCKED_ENV, gate, "no-failed-assertions",
                           f"exit {exit_code} with 0 failed assertions and {where} "
                           f"— environment by construction [ORCH-11]")
    seen = "" if tests_failed is None else f" ({tests_failed} failed assertions)"
    product = f"no F-20 environment signal in gate output{seen} — product verdict stands"
    if isolation is not None and not isolation.skipped:
        if isolation.error:
            log.info(f"🔎 F-20 {gate} gate: signal 'isolation-unmeasurable' matched — {isolation.detail}")
            return GateVerdict(GateOutcome.BLOCKED_ENV, gate, "isolation-unmeasurable", isolation.detail)
        if isolation.confirmed:
            also = (f"; contaminated (passed alone, not counted): {', '.join(isolation.contaminated)}"
                    if isolation.contaminated else "")
            own = (f" (measured on an implausible clock — re-run before believing: {isolation.clock})"
                   if isolation.clock is not None else "")
            other = (f"; another leg's clock ({clock}) does not void a file confirmed alone"
                     if clock is not None and clock is not isolation.clock else "")
            product = (f"no F-20 environment signal in gate output{seen}; confirmed failing alone: "
                       f"{', '.join(isolation.confirmed)}{own}{also}{other}"
                       f"{f'; {isolation.at_base}' if isolation.at_base else ''} — product verdict stands")
            if clock is not None:
                log.info(f"🔎 F-20 {gate} gate: confirmed failing alone, the clock does not void it — {clock}")
            return GateVerdict(GateOutcome.FAIL_PRODUCT, gate, f"exit {exit_code}", product)
        elif isolation.contaminated:
            why = "; ".join(
                f"{f} failed in batch {isolation.batch_of.get(f, '?')}/{isolation.batches or '?'} beside "
                f"{', '.join(isolation.neighbours.get(f, ())) or 'no other file'} — passed alone "
                f"({isolation.alone.get(f, '?')})" for f in isolation.contaminated) + "; no product failure"
            log.info(f"🔎 F-20 {gate} gate: signal 'batch-contamination' — {why}")
            return GateVerdict(GateOutcome.PASS, gate, "batch-contamination", why)
    if clock is not None:
        log.info(f"🔎 F-20 {gate} gate: signal 'clock-implausible' matched — {clock}")
        return GateVerdict(GateOutcome.BLOCKED_ENV, gate, "clock-implausible",
                           f"{clock} — a red measured on that clock is not a product verdict")
    return GateVerdict(GateOutcome.FAIL_PRODUCT, gate, f"exit {exit_code}", product)


def sit_verdict_violations(so: SitOutcome, v: GateVerdict) -> list[str]:
    """[GATE-SIT-2] EMPTY WHEN CLEAN. Each string names one way (so, v) contradicts §2:
    no FAIL(product) names a failing file that was not re-run alone and confirmed failing
    alone; no file that passed alone is counted against the product; and a red gate that
    D-S7CORE10-02 already calls environment is never re-run.

    Scope: a batched (`so.batches`), red (`so.passed is False`) run with no machinery error
    (`so.error is None`) and a stated failed count (`so.tests_failed` not None). Everything
    else — unbatched runs, batch-incomplete / sit-list-failed / zero-collection /
    timeout-advisory / skipped, UNKNOWN tallies (§2.4) — returns [] from every clause.
    A SKIPPED isolation (the cap: more failing files than a batch holds) owes nothing:
    V1 and V2 exclude it, and its FAIL(product) is today's rule, unchanged."""
    if so.batches is None or so.passed is not False or so.error is not None or so.tests_failed is None:
        return []
    out = []
    iso = so.isolation
    signal = _sit_env_signal(so.output)
    product, passed = v.outcome is GateOutcome.FAIL_PRODUCT, v.outcome is GateOutcome.PASS
    if product and iso is not None and not iso.skipped and not iso.confirmed:
        out.append(f"V1: FAIL(product) with no file confirmed failing alone (isolation: {iso.as_log()})")
    if (product and iso is None and so.tests_failed >= 1 and signal is None
            and _sit_failing_files(so.output)):
        out.append(f"V2: FAIL(product) over failing file(s) {', '.join(_sit_failing_files(so.output))} "
                   f"that were never re-run alone")
    if passed and (iso is None or iso.error or iso.skipped or iso.confirmed or not iso.contaminated):
        out.append("V3: PASS over a red batched run without every failing file passing alone")
    if iso is not None and (so.tests_failed == 0 or signal is not None):
        out.append(f"V4: isolation ran where D-S7CORE10-02 had decided "
                   f"({'0 failed assertions' if so.tests_failed == 0 else f'signal {signal!r}'}) — a re-run, not a measurement")
    if (v.outcome is GateOutcome.BLOCKED_ENV and v.signal == "isolation-unmeasurable"
            and (iso is None or iso.error is None)):
        out.append("V5: BLOCKED(environment) isolation-unmeasurable without a failed measurement behind it")
    return out


# ── [ORCH-GATE-COST-1] D1 · what a merge would bring in (D-S7CORE29-02) ─────────────────────────────────
@dataclass
class BranchDiff:
    """The paths a route branch changes against its merge base — exactly what its merge brings in."""
    base: Optional[str] = None      # the merge base (_unit_merge_base)
    tip: Optional[str] = None       # the branch ref diffed, or HEAD when the branch is not resolvable here
    paths: Optional[tuple] = None   # None ⇒ not computed (`error` says why); () ⇒ an empty diff
    error: Optional[str] = None


def branch_changed_paths(repo_path: Path, base_sha: str, branch: Optional[str]) -> Optional[tuple]:
    """[ORCH-GATE-COST-1] D1: `git diff --name-only <base>...<branch>` — every path the branch adds, changes or
    deletes against `base_sha`, in git's order; () for an empty diff; None when git cannot say.
    `--no-renames`: a rename is both of its paths, so `docs/x.md → briefs/x.md` names docs/x.md too and is
    never briefs-only. `-z`: a path is read as git stores it, never as core.quotePath escapes it."""
    try:
        r = subprocess.run(["git", "-C", str(repo_path), "diff", "--name-only", "--no-renames", "-z",
                            f"{base_sha}...{branch or 'HEAD'}"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return tuple(p for p in r.stdout.split("\0") if p)


def _branch_diff(repo_path: Path, branch_name: Optional[str]) -> BranchDiff:
    """The branch's diff against its merge base, for the gate: D1 decides briefs-only on it, D3 relates the SIT
    files to it. The base and tip are the unit gate's own (_unit_merge_base: the branch, else HEAD)."""
    if not _is_git_work_tree(repo_path):
        return BranchDiff(error=f"{repo_path} is not a git work tree")
    tip = "HEAD"
    if branch_name and subprocess.run(["git", "-C", str(repo_path), "rev-parse", "--verify", "-q",
                                       f"{branch_name}^{{commit}}"], capture_output=True).returncode == 0:
        tip = branch_name
    base = _unit_merge_base(repo_path, branch_name)
    if not base:
        return BranchDiff(tip=tip, error=f"merge-base {MERGE_TARGET}..{tip} not resolvable in {repo_path}")
    paths = branch_changed_paths(repo_path, base, tip)
    if paths is None:
        return BranchDiff(base=base, tip=tip, error=f"git diff {base[:7]}...{tip} failed in {repo_path}")
    return BranchDiff(base=base, tip=tip, paths=paths)


def _sit_gate_verdict(so: SitOutcome, repo_path: Path) -> GateVerdict:
    """The verdict on a red SIT leg (so.passed False) — run_pre_merge_gates' and [ORCH-RELIABILITY-1]'s preflight's."""
    if so.error == "zero-collection":
        # [ORCH-2] §4.5: exit 0 over an empty collection — nothing was tested.
        # Environment (F-20 / §23.9d handling), never product, never a pass.
        return GateVerdict(GateOutcome.BLOCKED_ENV, "sit", "zero-collection",
                           f"exit 0 over an empty collection ({so.collection}) — nothing was tested",
                           collection=so.collection)
    if so.error in SIT_GATE_ENV_ERRORS:
        # [SIT-RATE-1] the gate's own batching machinery could not produce a whole-suite
        # result (enumeration failed / batches do not sum). Not a product verdict.
        return GateVerdict(GateOutcome.BLOCKED_ENV, "sit", so.error, so.detail, collection=so.collection)
    # [ORCH-11] the tallies travel with the output: rule 1 is decided here.
    v = _classify_gate_failure("sit", so.output or so.error or "", repo_path, so.exit_code,
                               tests_failed=so.tests_failed, files_failed=so.files_failed,
                               isolation=so.isolation, clock=so.clock)
    v.collection = so.collection
    return v


# [ORCH-LEAN-GATE-1] (b) repos.yaml `lint_changed_cmd` (e.g. `npx eslint --no-warn-ignored`): run after a green build
# on the route's changed source files that exist at its tip, never the repo. An error is FAIL(product); warnings do not
# fail. Absent ⇒ no lint leg (as before).
LINT_CHANGED_KEY = "lint_changed_cmd"
_LINT_FILE_RE = re.compile(r"\.(?:[cm]?[jt]sx?)$")


def _lint_changed(repo_path: Path, diff: "BranchDiff") -> Optional[GateVerdict]:
    """None when lint is green, not declared, or nothing to lint (said in one line); else the red verdict."""
    cmd = (ACTIVE_REPO_CONFIG.get(LINT_CHANGED_KEY) or "").strip()
    if not cmd or diff is None or not diff.paths:
        return None
    briefs = _active_briefs_subdir()
    files = [p for p in diff.paths
             if _LINT_FILE_RE.search(p) and not _under_subdir(p, briefs) and (repo_path / p).is_file()]
    if not files:
        log.info("🧹 Lint (changed files): nothing to lint — no changed source file at the tip")
        return None
    full = f"{cmd} {' '.join(shlex.quote(f) for f in files)}"
    started = time.time()
    try:
        r = _run_tree(full, shell=True, capture_output=True, text=True, cwd=str(repo_path),
                      timeout=BUILD_GATE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return GateVerdict(GateOutcome.BLOCKED_ENV, "lint", "timeout", f"lint exceeded {BUILD_GATE_TIMEOUT}s")
    took = time.time() - started
    if r.returncode == 0:
        log.info(f"✅ Lint (changed files): {len(files)} file(s) clean ({took:.1f}s) — {cmd}")
        return None
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    v = _classify_gate_failure("lint", out, repo_path, r.returncode)
    if v.outcome is GateOutcome.FAIL_PRODUCT:
        v.signal, v.detail = "lint", (f"lint errors in the route's changed files ({len(files)} linted, {took:.1f}s): "
                                      + _ANSI_RE.sub("", out).strip()[-600:])
    return v


def run_pre_merge_gates(repo_path: Path, branch_name: Optional[str] = None) -> GateVerdict:
    """Run the repo's PRE_MERGE_GATES on the route branch checked out at repo_path, BEFORE any
    merge, then the S7-CORE-8 [ORCH-3] unit baseline gate. Returns a three-way GateVerdict:
    PASS / BLOCKED(environment) / FAIL(product). Callers merge iff outcome is PASS.
    The operator escapes (DISABLE_BUILD_GATE, DISABLE_SIT_BLOCKING, --skip-sit, and
    [ORCH-3]'s DISABLE_UNIT_GATE) are honoured inside the gate functions, unchanged.

    Order is build → SIT → unit: cheapest signal first, the slowest suite last and only if
    the others were green.

    [ORCH-GATE-COST-1] D1: a branch whose every changed path is under briefs_subdir is PASS with no leg run,
    and the verdict says so — on every caller (the route lane, a route worktree, the meta-fire lane whose verdict
    _self_mod_auto_merge consumes, a parallel worker). An empty diff is not briefs-only; a diff that cannot be
    computed is not briefs-only. D3: the SIT leg is handed the same diff."""
    policy = PRE_MERGE_GATES.get(ACTIVE_REPO_NAME)
    where = f" on {branch_name}" if branch_name else ""
    diff = _branch_diff(repo_path, branch_name)
    briefs = _active_briefs_subdir()
    if diff.paths and all(_under_subdir(p, briefs) for p in diff.paths):
        n, k = len(diff.paths), BRIEFS_ONLY_NAMED_FILES
        named = ", ".join(diff.paths[:k]) + (f", … +{n - k} more" if n > k else "")
        reason = f"briefs-only diff ({n} files: {named}) — build/SIT/unit not run (D-S7CORE29-02)"
        # the reason rides in `collection` too, so FINAL STATUS and notify() say which legs did not run
        v = GateVerdict(GateOutcome.PASS, None, None, reason, collection=reason)
        log.info(f"✅ Pre-merge gate{where}: {v.label}")
        return v
    if diff.paths is not None:
        log.info(f"🧾 Pre-merge gate{where}: {len(diff.paths)} file(s) changed against merge-base {diff.base[:7]}"
                 f" — not briefs-only ({briefs}/); the gates run")
    elif diff.base or not diff.error.endswith("is not a git work tree"):
        log.info(f"🧾 Pre-merge gate{where}: the branch's diff could not be computed ({diff.error}) — not "
                 f"briefs-only; the gates run")
    gates = tuple(policy["gates"]) if policy and policy.get("gates") else ()
    if not gates:
        log.info(f"🚪 Pre-merge gate{where}: repo '{ACTIVE_REPO_NAME}' is UNGATED by PRE_MERGE_GATES (explicit) — merge proceeds")

    env_name, env_path = _gate_env_file(repo_path)
    if env_name:
        if env_path.is_file():
            log.info(f"🔐 Pre-merge gate{where}: {env_name} will be sourced from {repo_path} into the gate shell (values not logged)")
        else:
            v = GateVerdict(GateOutcome.BLOCKED_ENV, "env", "env-file-missing", f"{env_path} not found")
            log.error(f"⛔ Pre-merge gate{where}: {v.label}")
            return v

    sit_collection: Optional[str] = None  # [ORCH-2]
    sit_na: Optional[str] = None          # [ORCH-GATE-COST-1] D3: the SIT leg was not applicable, and why
    sit_enum: Optional[_SitEnumJob] = None  # [ORCH-SIT-ENUM-PARALLEL-1] 1a: the enumeration beside the build
    for i, gate in enumerate(gates):
        if gate == "build":
            if "sit" in gates[i + 1:]:
                sit_enum = _sit_enum_start(repo_path, diff)
            bg = run_build_gate(repo_path)
            if not bg.passed:
                if sit_enum is not None:
                    sit_enum.discard("the build is red")   # the build verdict decides first
                if bg.error == "timeout":   # [ORCH-LEAN-GATE-1] a leg timeout is BLOCKED(environment) (:7255), never product
                    v = GateVerdict(GateOutcome.BLOCKED_ENV, "build", "timeout",
                                    f"the build leg was killed at its "
                                    f"{_unit_repo_timeout(BUILD_GATE_TIMEOUT_KEY, BUILD_GATE_TIMEOUT)}s budget after "
                                    f"{bg.duration_s:.0f}s — no exit observed, not a product verdict; re-gate on a "
                                    f"quiet machine")
                else:
                    v = _classify_gate_failure("build", bg.output or bg.error or "", repo_path, bg.exit_code,
                                               clock=bg.clock)
                died = _gate_fast_death(bg.exit_code, bg.duration_s, bg.stderr_head, elide=env_name)
                if v.outcome is GateOutcome.BLOCKED_ENV and died:      # [ORCH-LANE-1] O5: the message only
                    v.detail = f"{v.detail}; the build command {died}"
                log.error(f"⛔ Pre-merge gate{where}: {v.label}")
                return v
            v = _lint_changed(repo_path, diff)   # [ORCH-LEAN-GATE-1] (b) lint on the changed files only
            if v is not None:
                if sit_enum is not None:
                    sit_enum.discard("lint is red")
                log.error(f"⛔ Pre-merge gate{where}: {v.label}")
                return v
        elif gate == "sit":
            reused = None if SKIP_SIT else _sit_preflight_reuse(repo_path, diff, branch_name, sit_enum)
            if reused is not None:   # [ORCH-ROUTE-TIME-1] T-1: the executor's clean-green preflight, same tree
                sit_collection = reused
                continue
            # only a started worker is handed over: callers that stub run_sit_post_merge keep its old signature
            so = run_sit_post_merge(repo_path, diff=diff, **({"enumerated": sit_enum} if sit_enum else {}))
            sit_collection = so.collection
            sit_na = so.not_applicable
            if not so.passed:
                if SIT_BLOCKING:
                    v = _sit_gate_verdict(so, repo_path)
                    # [GATE-SIT-2] the invariant is an oracle, not a fourth rule: it never changes v.
                    for msg in sit_verdict_violations(so, v):
                        log.error(f"⛔ GATE-SIT-2 invariant: {msg}")
                    if v.outcome is GateOutcome.PASS:
                        log.info(f"✅ Pre-merge gate{where}: SIT green after isolation — {v.label}")
                        continue
                    log.error(f"⛔ Pre-merge gate{where}: {v.label}")
                    return v
                log.warning("⚠️  SIT red but DISABLE_SIT_BLOCKING is set — advisory (pre-existing operator escape)")
        else:
            log.warning(f"⚠️  Unknown gate '{gate}' in PRE_MERGE_GATES — ignored")

    # S7-CORE-8 [ORCH-3]: the unit suite, LAST (§2.6 — cheapest signal first; this is the
    # slowest gate and only runs once build and SIT are green). Its eligibility is NOT read
    # from PRE_MERGE_GATES: §2.3 derives it from the repo's `test_cmd` in config/repos.yaml,
    # so a repo that declares a command is gated even when it has no entry above, and a repo
    # that declares none is reported "ungated by policy" and does not block.
    # [ORCH-ROUTE-TIME-1] T-1: the executor's clean-green related preflight on this tree, else the leg — handed the
    # scope the check computed (a direct run_unit_gate call computes its own, as before)
    uo, unit_scope = _unit_preflight_reuse(repo_path, branch_name, diff)
    if uo is None:
        uo = run_unit_gate(repo_path, branch_name, diff=diff,   # [ORCH-UNIT-RELATED-1] the diff, as SIT's D3 has it
                           **({"scope": unit_scope} if unit_scope is not None else {}))
    unit_collection = uo.collection
    if not uo.passed:
        if uo.env:
            v = GateVerdict(GateOutcome.BLOCKED_ENV, "unit", uo.signal, uo.detail,
                            collection=sit_collection, unit_collection=unit_collection)
        else:
            # A regression is a product verdict unless the F-20 tables see an environment
            # signal in the suite output — same classifier the build and SIT gates use.
            v = _classify_gate_failure("unit", (uo.branch.output if uo.branch else "") or uo.detail or "",
                                       repo_path, uo.branch.exit_code if uo.branch else -1, clock=uo.clock)
            if v.outcome is GateOutcome.FAIL_PRODUCT:
                v.signal, v.detail = uo.signal, uo.detail
            elif v.signal == "clock-implausible":
                v.detail = f"{v.detail} (the red: {uo.detail})"
            v.collection, v.unit_collection = sit_collection, unit_collection
        log.error(f"⛔ Pre-merge gate{where}: {v.label}")
        return v

    ran = [g for g in gates if not (g == "sit" and sit_na)] + (
        [] if uo.signal in ("ungated", "disabled", "not-applicable") else ["unit"])
    reason = f"{'+'.join(ran)} green{where}" if ran else f"{ACTIVE_REPO_NAME}: ungated by policy"
    if uo.signal == "ungated" and ran:
        reason += f" (unit: {uo.detail})"
    if sit_na:
        reason += f"; {sit_na}"
    if uo.scope == "none":   # [ORCH-UNIT-RELATED-1] no unit file relates: nothing ran, and the verdict says so
        reason += f"; {uo.detail}"
    v = GateVerdict(GateOutcome.PASS, None, None, reason,
                    collection=sit_collection, unit_collection=unit_collection, unit=uo)
    log.info(f"✅ Pre-merge gate{where}: {v.label}")
    return v


# ── [ORCH-RELIABILITY-1] A13 · the tests that reach a path set (D-S7CORE36-03) ──────────────────────────────────────
# Routes built clean and went red at the gate 1–2 h later on tests the executor never ran. One function names the
# SIT and unit files the gate's own per-route legs relate to a diff — the same _sit_plan / _sit_related_files calls
# (a _SitEnumJob, run in place) and the same _unit_scope / _unit_related_files — for the executor's `preflight`
# (Brief 1) and the brief's generated pre-list (Brief 2). Neither replaces, skips or feeds a gate leg.
# [ORCH-LEAN-GATE-1] the gate gives the single verdict: the fire prompt asks for no preflight (19 h a week, 1 of 66 caught
# anything — WASTE-REPORT 2026-11-16). `ORCH_EXEC_PREFLIGHT=on` puts the sentence back; the command itself stays.
PREFLIGHT_VAR = "ORCH_EXEC_PREFLIGHT"   # `on` ⇒ the executor prompt carries the preflight sentence (default: none)
PREFLIGHT_ONCE_VAR = "ORCH_PREFLIGHT_ONCE"   # `off` ⇒ a second preflight on the same route runs (default: refused)
PREFLIGHT_DIR = "preflight"             # state/preflight/<branch>.json (and its SIT archive)
PREFLIGHT_SENTENCE = ("Before you write the handback's final status, run `python3 ~/spectricom-orchestrator/"
                      "orchestrator.py preflight --repo {repo}` and paste its summary; a red there is handled by your "
                      "brief's rule #8 and STOP rules like any other red.")
PREFLIGHT_EXIT = {"pass": 0, "fail": 1, "environment": 2, "not computed": 3, "already ran": 4}
# [ORCH-ROUTE-TIME-1] T-4 / [ORCH-LEAN-GATE-1]: the executor compiles once and runs only its own tests; the gate builds
# and runs the touched tests. Joined inside fire_toni's preflight_ask placeholder, present whether or not the
# preflight sentence is.
TYPECHECK_SENTENCE = ("Compile once: run the repo's typecheck (if it has one: npx tsc --noEmit, plus -p server where "
                      "the repo has one) one time after your last code change, and again only to confirm a fix to an "
                      "error it reported; never run npm run build (the gate builds). Run only the test files you "
                      "added or changed, by path; never a suite or a related set (the gate runs those). Never put a cd in a "
                      "command: the shell already starts at the repo root, and the npm-frozen guard refuses "
                      "any npx/npm command that contains a cd (G-ORCH-1, George 2026-11-18).")


@dataclass
class PathReach:
    """What the gate's per-route legs relate to one diff. `sit` / `unit` None ⇒ not computed (`*_why` says why —
    the gate then runs that FULL suite); () ⇒ nothing relates. `unit_full`: the gate's unit leg runs the full suite
    on this diff anyway (a shared trigger, the N-th route, ORCH_UNIT_RELATED=off) — `unit` is still the related set."""
    sit: Optional[tuple] = None
    sit_why: str = ""
    sit_job: Optional[_SitEnumJob] = None   # the enumeration itself, for run_sit_post_merge to take
    unit: Optional[tuple] = None
    unit_why: str = ""
    unit_full: Optional[str] = None


def tests_reaching(repo_path: Path, diff: BranchDiff, files_only: bool = False) -> PathReach:
    """[ORCH-RELIABILITY-1] A13: the SIT and unit test files the gate relates to `diff` in `repo_path`.
    [ORCH-LEAN-GATE-1] `files_only`: names only (the pre-list) — the SIT suite is listed with --filesOnly."""
    out = PathReach()
    gates = tuple((PRE_MERGE_GATES.get(ACTIVE_REPO_NAME) or {}).get("gates") or ())
    if "sit" not in gates:
        out.sit, out.sit_why = (), f"{ACTIVE_REPO_NAME or 'this repo'}'s gate has no SIT leg"
    else:
        job = _SitEnumJob(repo_path=repo_path, diff=diff, files_only=files_only)
        job._run()   # the worker's own body, in place: exactly the serial path's two calls
        if job.error:
            out.sit_why = f"the SIT enumeration raised {job.error}"
        elif job.plan is None:
            out.sit_why = f"no {SIT_LIST_CMD_KEY} for {ACTIVE_REPO_NAME}: the gate runs the whole SIT suite"
        elif job.plan.error:
            out.sit_why = f"{job.plan.error} ({job.plan.detail})"
        elif job.related is None:
            out.sit_why = f"the gate runs the FULL SIT suite — {job.how}"
        else:
            out.sit, out.sit_why, out.sit_job = tuple(job.related), job.how, job
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    if not test_cmd or ACTIVE_REPO_NAME not in _unit_gate_eligible_repos():
        out.unit, out.unit_why = (), f"{ACTIVE_REPO_NAME or 'this repo'} declares no test_cmd — no unit leg"
        return out
    scope = _unit_scope(repo_path, test_cmd, diff)
    if scope.files is not None:
        out.unit, out.unit_why = scope.files, scope.reason
    elif not scope.capable or diff is None or diff.paths is None or not diff.base:
        out.unit_why = f"the gate runs the FULL unit suite — {scope.reason}"
    else:   # (a)-(d): the gate runs the full suite; the related set, when it can be computed, still names what reaches
        files, _, how = _unit_related_files(repo_path, _unit_list_cmd(repo_path, test_cmd)[0], diff)
        if files is None:
            out.unit_why = f"the gate runs the FULL unit suite — {scope.reason}"
        else:
            out.unit, out.unit_why, out.unit_full = files, how, scope.reason
    return out


def _preflight_failures(text: str) -> list:
    """`file > test` for each FAIL line the runner printed (each once), else the failing files alone."""
    out = []
    for m in re.finditer(r"^\s*(?:❯\s+)?FAIL\s+(\S+\s+>\s+[^\n]+?)\s*$", _ANSI_RE.sub("", text or ""), re.MULTILINE):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out or _sit_failing_files(text)


def _preflight_sit(repo_path: Path, diff: BranchDiff, reach: PathReach, archive: Path) -> dict:
    if reach.sit is None:
        return {"status": "not computed", "files": None, "why": reach.sit_why, "failed": []}
    leg = {"status": "pass", "files": list(reach.sit), "why": reach.sit_why, "failed": []}
    if not reach.sit:
        return leg
    so = run_sit_post_merge(repo_path, archive, diff=diff, enumerated=reach.sit_job)   # the gate's own runner
    if so.passed and so.error == "timeout-advisory":
        leg.update(status="environment", why=f"timeout — exceeded {SIT_TIMEOUT}s; nothing was measured")
    elif not so.passed:
        v = _sit_gate_verdict(so, repo_path)
        if v.outcome is GateOutcome.FAIL_PRODUCT:
            leg.update(status="fail", failed=_preflight_failures(so.output), verdict=v.label)
        elif v.outcome is GateOutcome.BLOCKED_ENV:
            leg.update(status="environment", failed=_preflight_failures(so.output), verdict=v.label)
        else:
            leg["verdict"] = v.label   # green after isolation, as the gate would read it
    return leg


def _preflight_unit(repo_path: Path, reach: PathReach, label: str) -> dict:
    if reach.unit is None:
        return {"status": "not computed", "files": None, "why": reach.unit_why, "failed": []}
    leg = {"status": "pass", "files": list(reach.unit), "why": reach.unit_why, "failed": [],
           "gate_runs_full": reach.unit_full}
    if not reach.unit:
        return leg
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    run = _run_unit_suite(_unit_gate_branch_cmd(repo_path, test_cmd, reach.unit), repo_path, label)   # the gate's branch leg
    log.info(f"🧪 Preflight unit run — {run.describe}")
    if run.error or run.tests_total == 0 or run.test_files_total == 0:
        return {**leg, "status": "environment", "why": f"{run.error or 'nothing collected'} ({run.collection})"}
    if run.exit_code == 0 and not run.failing_files and (run.failures or 0) == 0:
        return leg
    # [ORCH-UNIT-FAIL-LABEL-1] F5: the parse names paths (F1) and tests (F2); a token that is not a test path is
    # never re-run alone, so a still-red file cannot read as flaky because its label matched nothing
    paths = tuple(f for f in run.failing_files if _unit_is_test_path(f))
    tests = list(run.failing_tests or ()) or _preflight_failures(run.output)
    # [ORCH-FULLGATE-WT-FSDENY-1] G-A2: a file that could not load is never re-run as a suspect, and never a pass
    denied = _unit_unloadable(run) if _unit_load_check_said("Preflight unit") else {}
    paths = tuple(f for f in paths if f not in denied)
    if denied and not paths:
        return {**leg, "status": "environment", "why": _unit_load_said(tuple(denied.items())), "failed": list(denied)}
    if not paths:   # [ORCH-FULLGATE-WT-FSDENY-1] the unit leg's classifier: vite-fs-deny first, then F-20
        v = _classify_unit_failure(run.output, repo_path, run.exit_code, run.linked_realpaths, repo_path,
                                   clock=run.clock)
        return {**leg, "status": "fail" if v.outcome is GateOutcome.FAIL_PRODUCT else "environment",
                "why": f"exit {run.exit_code}, no failing file named — {v.label}", "failed": tests}
    # the gate's isolation rule: a file that passes alone was its run's; one that fails alone is the branch's
    flakes, confirmed, confirm = _unit_confirm_new_files(repo_path, test_cmd, label, paths)
    if flakes is None:
        return {**leg, "status": "environment", "failed": list(paths),
                "why": f"the failing file(s) could not be re-run alone ({(confirm.error if confirm else None) or 'no measurement'})"}
    named = [t for t in tests if _unit_test_file(t) in confirmed] or list(confirmed)
    leg.update(failed=named, flaky=list(flakes))
    if confirmed:
        leg.update(status="fail", why=f"{leg['why']}; failing alone: {', '.join(confirmed)} (the gate calls a file a "
                                      f"regression only if it is not failing at the merge base — not measured here)")
    if denied:
        leg.update(status=leg["status"] if confirmed else "environment",
                   why=f"{leg['why']}; also {_unit_load_said(tuple(denied.items()))}")
    return leg


def _preflight_already_ran(repo_path: Path, branch: str, diff: BranchDiff) -> Optional[str]:
    """[ORCH-LEAN-GATE-1] the refusal line when this route already has a preflight record — same repo, branch and merge
    base, and its tip an ancestor of HEAD (the same route's commits, not a re-cut branch) — else None.
    ORCH_PREFLIGHT_ONCE=off ⇒ None."""
    if os.environ.get(PREFLIGHT_ONCE_VAR, "").strip().lower() == "off" or branch == "HEAD" or not diff.base:
        return None
    rec, _ = _preflight_record(branch)
    if not rec or rec.get("repo") != ACTIVE_REPO_NAME or rec.get("branch") != branch or rec.get("base") != diff.base:
        return None
    tip = str(rec.get("tip") or "")
    if not tip or subprocess.run(["git", "-C", str(repo_path), "merge-base", "--is-ancestor", tip, "HEAD"],
                                 capture_output=True).returncode != 0:
        return None
    return (f"🧪 Preflight (executor): not run — this route ran it already at {rec.get('at')} (tip {tip[:7]}: "
            f"{rec.get('summary') or rec.get('result')}); one preflight per route at most (D-S7CORE54-77). Hand back: "
            f"the gate runs what the change touches and gives the verdict ({PREFLIGHT_ONCE_VAR}=off runs it again)")


def preflight(repo_path: Path, json_path: Optional[Path] = None) -> int:
    """[ORCH-RELIABILITY-1] Brief 1: `orchestrator.py preflight --repo <name>`, run by the executor in its route
    checkout before its handback. The gate's diff (_branch_diff), its related sets (tests_reaching) and its runners
    (run_sit_post_merge with the gate's batching and isolation; the unit branch leg and its isolation re-run) — on
    the related files only, never a full suite. Advice to the executor: the gate still runs every leg itself.
    Exit 0 both legs green (or briefs-only); 1 a failure; 2 environment; 3 a set that cannot be computed; 4 it already
    ran on this route ([ORCH-LEAN-GATE-1] one at most — the fire prompt no longer asks for it)."""
    branch = _git_read("git rev-parse --abbrev-ref HEAD", repo_path) or "HEAD"
    label = branch if branch != "HEAD" else (_git_read("git rev-parse --short HEAD", repo_path) or "HEAD")
    diff = _branch_diff(repo_path, None if branch == "HEAD" else branch)
    briefs = _active_briefs_subdir()
    once = _preflight_already_ran(repo_path, branch, diff) if json_path is None else None
    if once:   # [ORCH-LEAN-GATE-1] one preflight per route at most: the record of the first is kept for the gate
        print(once, flush=True)
        log.info(once)
        return PREFLIGHT_EXIT["already ran"]
    rec = {"repo": ACTIVE_REPO_NAME, "branch": branch, "at": datetime.now().isoformat(), "base": diff.base,
           "tip": _git_read("git rev-parse HEAD", repo_path) or None,
           "diff": list(diff.paths) if diff.paths is not None else None}
    lines = []
    st = subprocess.run(["git", "-C", str(repo_path), "status", "--porcelain", "--untracked-files=all"],
                        capture_output=True, text=True)
    dirty = [l[3:] for l in (st.stdout or "").splitlines() if l[3:] and not _under_subdir(l[3:], briefs)]
    # [ORCH-ROUTE-TIME-1] T-1: the gate reuses a record only when this is [] (None: git could not say)
    rec["dirty"] = dirty if st.returncode == 0 else None
    if dirty:
        lines.append(f"⚠️  uncommitted outside {briefs}/: {', '.join(dirty[:BRIEFS_ONLY_NAMED_FILES])}"
                     f"{' …' if len(dirty) > BRIEFS_ONLY_NAMED_FILES else ''} — the gate runs on commits; commit, "
                     f"then run the preflight again")
    if diff.paths and all(_under_subdir(p, briefs) for p in diff.paths):
        rec.update(briefs_only=True, sit=None, unit=None, result="pass")
        lines.append(f"briefs-only — nothing to run ({len(diff.paths)} file(s) under {briefs}/; the gate runs no leg)")
        summary, code = "🧪 Preflight (executor): 0 SIT files / 0 unit files — pass", 0
    elif diff.paths is None:
        rec.update(sit=None, unit=None, result="not computed", why=diff.error)
        lines.append(f"the branch's diff cannot be computed: {diff.error}")
        summary = "🧪 Preflight (executor): ? SIT files / ? unit files — fail (not computed)"
        code = PREFLIGHT_EXIT["not computed"]
    else:
        reach = tests_reaching(repo_path, diff)
        state = _running_marker_dir() / PREFLIGHT_DIR
        sit = _preflight_sit(repo_path, diff, reach, state / "sit-archive")
        unit = _preflight_unit(repo_path, reach, label)
        worst = min((sit["status"], unit["status"]), key=("fail", "environment", "not computed", "pass").index)
        code = PREFLIGHT_EXIT[worst]
        rec.update(briefs_only=False, sit=sit, unit=unit, result=worst)
        for name, leg in (("SIT", sit), ("unit", unit)):
            n = "?" if leg["files"] is None else len(leg["files"])
            s = f"  {name}: {n} file(s) — {leg['status']} — {leg['why']}"
            if leg.get("gate_runs_full"):
                s += f" (the gate runs the FULL unit suite on this diff: {leg['gate_runs_full']})"
            if leg["failed"]:
                s += f"; failed: {', '.join(leg['failed'])}"
            if leg.get("flaky"):
                s += f"; passed alone (flaky, not blocking): {', '.join(leg['flaky'])}"
            lines.append(s)
        sn, un = (len(sit["files"]) if sit["files"] is not None else "?",
                  len(unit["files"]) if unit["files"] is not None else "?")
        summary = (f"🧪 Preflight (executor): {sn} SIT files / {un} unit files — "
                   + ("pass" if code == 0 else f"fail ({worst})"))
    rec.update(exit=code, summary=summary)
    lines.append(summary)
    out = json_path or (_running_marker_dir() / PREFLIGHT_DIR / f"{_marker_repo_slug(branch)}.json")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, indent=2))
        lines.append(f"   JSON: {out}")
    except OSError as e:
        lines.append(f"   JSON not written ({out}): {e}")
    for l in lines:
        print(l, flush=True)
    log.info(summary)
    return code


# ── [ORCH-ROUTE-TIME-1] T-1 · the gate reuses the executor's clean-green preflight (Kanban 698, D-S7CORE54-01) ──────
# 34 gated merges since 11-08: the unit leg was 25.1 % of a route, and a clinical-mp route's SIT leg ran the very
# files the executor's preflight had just run green on the same tree. run_pre_merge_gates now reads that record
# (state/preflight/<branch>.json, read-only; the executor may not edit it — the settings files' Edit deny) and a leg
# is PASS without running iff every condition below holds; any condition that cannot be proven runs the leg exactly
# as before, and one line names the first that failed. Never on `full-gate` / the nightly, never on the re-gate lane.
PREFLIGHT_REUSE_VAR = "ORCH_PREFLIGHT_REUSE"              # `off` ⇒ every leg runs, as before
PREFLIGHT_REUSE_MAX_H_VAR = "ORCH_PREFLIGHT_REUSE_MAX_H"  # the oldest record reused, in hours (not positive ⇒ off)
PREFLIGHT_REUSE_MAX_H = 2.0
UNIT_REUSED_SIGNAL = "reused-preflight"


def _preflight_record(branch_name: str) -> tuple:
    """(the record, None) or (None, why): state/preflight/<slug(branch)>.json, as preflight() wrote it. Read only."""
    f = _running_marker_dir() / PREFLIGHT_DIR / f"{_marker_repo_slug(branch_name)}.json"
    if not f.is_file():
        return None, f"no preflight record ({PREFLIGHT_DIR}/{f.name})"
    try:
        rec = json.loads(f.read_text())
    except (OSError, ValueError) as e:
        return None, f"the preflight record {PREFLIGHT_DIR}/{f.name} does not parse ({type(e).__name__})"
    if not isinstance(rec, dict):
        return None, f"the preflight record {PREFLIGHT_DIR}/{f.name} does not parse (not an object)"
    return rec, None


def _preflight_reuse_check(repo_path: Path, diff: BranchDiff, branch_name: Optional[str]) -> tuple:
    """(record, None) when every condition the SIT and unit legs share holds; else (None, the first that failed).
    Never raises: a check that raises is a condition not proven."""
    try:
        return _preflight_reuse_conditions(repo_path, diff, branch_name)
    except Exception as e:
        return None, f"the reuse check raised {type(e).__name__}: {e}"


def _preflight_reuse_conditions(repo_path: Path, diff: BranchDiff, branch_name: Optional[str]) -> tuple:
    if os.environ.get(PREFLIGHT_REUSE_VAR, "").strip().lower() == "off":
        return None, f"{PREFLIGHT_REUSE_VAR}=off"
    raw = os.environ.get(PREFLIGHT_REUSE_MAX_H_VAR)
    try:
        max_h = PREFLIGHT_REUSE_MAX_H if raw is None or not raw.strip() else float(raw)
    except ValueError:
        max_h = None
    if max_h is None or not (0 < max_h < float("inf")):
        return None, f"{PREFLIGHT_REUSE_MAX_H_VAR}={raw!r} is not a positive number — reuse is off"
    if REGATE is not None:
        return None, "the re-gate lane runs every leg itself (ORCH-REGATE-GATE-ONLY-1)"
    if not branch_name:
        return None, "the gate has no branch name to find a preflight record by"
    rec, why = _preflight_record(branch_name)
    if why:
        return None, why
    if rec.get("repo") != ACTIVE_REPO_NAME:
        return None, f"the record is for repo {rec.get('repo')!r}, not {ACTIVE_REPO_NAME!r}"
    if rec.get("branch") != branch_name:
        return None, f"the record is for branch {rec.get('branch')!r}, not {branch_name!r}"
    ex = rec.get("exit")
    if not isinstance(rec.get("sit"), dict) or not isinstance(ex, int) or isinstance(ex, bool):
        return None, f"the record is incomplete (sit: {type(rec.get('sit')).__name__}, exit: {ex!r})"
    if diff is None or not diff.base or rec.get("base") != diff.base:
        return None, (f"the record's merge base {str(rec.get('base'))[:7]} is not the gate's "
                      f"{str(diff.base if diff is not None else None)[:7]}")
    briefs = _active_briefs_subdir()
    if not isinstance(rec.get("dirty"), list):
        return None, "the record has no `dirty` list (written before ORCH-ROUTE-TIME-1, or git could not say)"
    if rec["dirty"]:
        return None, (f"the preflight ran with files uncommitted outside {briefs}/: "
                      f"{', '.join(map(str, rec['dirty'][:BRIEFS_ONLY_NAMED_FILES]))}")
    tip = _git_read("git rev-parse HEAD", repo_path) or ""
    ck_r, ck_g = _unit_content_key(repo_path, rec.get("tip")), _unit_content_key(repo_path, tip)
    if ck_r is None or ck_g is None or ck_r != ck_g:
        return None, (f"the gated tip {tip[:7] or '?'}'s non-briefs tree is not the preflight's "
                      f"({str(rec.get('tip'))[:7]})" + ("" if ck_r and ck_g else " — a content key could not be read"))
    st = subprocess.run(["git", "-C", str(repo_path), "--no-optional-locks", "status", "--porcelain",
                         "--untracked-files=all"], capture_output=True, text=True, timeout=120)
    here = [l[3:] for l in (st.stdout or "").splitlines() if l[3:] and not _under_subdir(l[3:], briefs)]
    if st.returncode != 0 or here:
        return None, (f"the gate's checkout has files uncommitted outside {briefs}/: "
                      f"{', '.join(here[:BRIEFS_ONLY_NAMED_FILES]) or '(git status failed)'}")
    try:
        age_h = (datetime.now() - datetime.fromisoformat(str(rec.get("at")))).total_seconds() / 3600
    except (TypeError, ValueError):
        return None, f"the record's time {rec.get('at')!r} does not parse"
    if age_h < 0:
        return None, f"the record's time {rec.get('at')} is in the future"
    if age_h > max_h:
        return None, f"the record is {age_h:.1f} h old (limit {max_h:g} h, {PREFLIGHT_REUSE_MAX_H_VAR})"
    return rec, None


def _sit_preflight_reuse(repo_path: Path, diff: BranchDiff, branch_name: Optional[str],
                         sit_enum: Optional[_SitEnumJob]) -> Optional[str]:
    """T-1: the SIT leg's `collection` when the executor's preflight record vouches for it — one sit-log entry
    (`reused: "preflight"`) and one line; None (one line naming why) when the leg must run. The enumeration
    worker is taken for the file-set check or discarded; one the check never reached is handed to the leg as before."""
    rec, why = _preflight_reuse_check(repo_path, diff, branch_name)
    sit = rec["sit"] if rec else {}
    if why is None:
        if sit.get("status") != "pass":   # [ORCH-LEAN-GATE-1] green after isolation is the gate's own PASS too
            why = f"the preflight SIT leg is {sit.get('status')!r}"
        elif not isinstance(sit.get("files"), list):
            why = "the preflight SIT leg names no file list"
    plan, related, note, taken = None, None, None, None
    if why is None:
        if sit_enum is not None:
            taken, note = sit_enum.take(repo_path)
        if taken is not None and taken.diff is diff:
            plan, related, how = taken.plan, taken.related, taken.how
        else:
            plan, how = _sit_plan(repo_path), None
            if plan is None:
                why = f"no {SIT_LIST_CMD_KEY} for {ACTIVE_REPO_NAME}: the gate runs the whole SIT suite"
            elif plan.error:
                why = f"the SIT suite could not be enumerated ({plan.error})"
            else:
                related, how = _sit_related_files(repo_path, plan, diff)
        if why is None:
            files = list(sit["files"])
            if related is None:
                why = f"the gate runs the FULL SIT suite on this diff — {how}"
            elif not related:
                why = "no SIT file relates to this diff — the leg runs nothing anyway"
            elif sorted(related) != sorted(files):
                gone, new = sorted(set(files) - set(related)), sorted(set(related) - set(files))
                why = (f"the SIT file set differs (gate {len(related)}, preflight {len(files)}"
                       + (f"; only the gate's: {', '.join(new[:BRIEFS_ONLY_NAMED_FILES])}" if new else "")
                       + (f"; only the preflight's: {', '.join(gone[:BRIEFS_ONLY_NAMED_FILES])}" if gone else "") + ")")
    if why:
        log.info(f"♻️  SIT: preflight not reused — {why}; the SIT leg runs")
        return None
    if sit_enum is not None and taken is None:
        sit_enum.discard("reused the executor preflight")
    at, tip = str(rec.get("at")), str(rec.get("tip") or "")
    scope = f"related {len(related)}/{len(plan.files)}"
    log.info(f"♻️  SIT: reused the executor preflight ({at}, tip {tip[:7]}) — sit[{scope} files] ran green there on "
             f"this tree; not run again")
    SIT_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    _log_sit_outcome(SIT_ARCHIVE_DIR, repo_path, True, 0, 0.0, None, scope=scope, enumeration=note,
                     reused="preflight", preflight_at=at, preflight_tip=tip or None)
    return f"sit[{scope} files] — reused preflight {at}"


def _unit_preflight_reuse(repo_path: Path, branch_name: Optional[str], diff: BranchDiff) -> tuple:
    """T-1: (the unit outcome, its scope) when the executor's preflight ran this exact related set clean green on this
    tree — one unit-log entry (_unit_done), nothing stored by the landing; else (None, the _unit_scope
    the check computed, for run_unit_gate, or None). Silent when the unit leg would not run (run_unit_gate says why)."""
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    if not test_cmd or ACTIVE_REPO_NAME not in _unit_gate_eligible_repos() or not UNIT_GATE_ENABLED or diff is None:
        return None, None
    started = time.time()
    rec, why = _preflight_reuse_check(repo_path, diff, branch_name)
    unit, scope = (rec.get("unit") if rec else None), None
    if why is None:   # [ORCH-LEAN-GATE-1] each leg on its own: a green unit leg is reused whatever the SIT leg said,
        # and a flaky-only one is the gate's own PASS (a file that passes alone never blocks)
        if not isinstance(unit, dict):
            why = "the record has no unit leg"
        elif unit.get("status") != "pass":
            why = f"the preflight unit leg is {unit.get('status')!r}"
        elif unit.get("failed") != []:
            why = f"the preflight unit leg names failures: {unit.get('failed')!r}"
        elif not isinstance(unit.get("files"), list) or not unit["files"]:
            why = "the preflight unit leg ran no file"
    if why is None:
        scope = _unit_scope(repo_path, test_cmd, diff)
        if not scope.capable or scope.files is None:
            why = f"the gate's unit scope is the full suite — {scope.reason}"
        elif not scope.files:
            why = "no unit file relates to this diff — the leg runs nothing anyway"
        elif sorted(scope.files) != sorted(unit["files"]):
            why = f"the unit file set differs (gate {len(scope.files)}, preflight {len(unit['files'])})"
    if why:
        log.info(f"♻️  unit: preflight not reused — {why}; the unit leg runs")
        return None, scope
    at, tip, n = str(rec.get("at")), str(rec.get("tip") or ""), len(scope.files)
    log.info(f"♻️  unit: reused the executor preflight ({at}, tip {tip[:7]}) — related {n}/{scope.total} files ran "
             f"green there on this tree; not run again"
             + (f" (flaky there, passed alone: {', '.join(unit['flaky'])})" if unit.get("flaky") else ""))
    o = UnitGateOutcome(passed=True, ran=False, signal=UNIT_REUSED_SIGNAL, scope=f"related {n}/{scope.total}",
                        scope_reason=scope.reason, related_files=tuple(scope.files),
                        branch_cmd=_unit_confirm_cmd(test_cmd, scope.files),
                        detail=f"reused the executor preflight ({at}, tip {tip[:7]})")
    return _unit_done(o, started, repo_path, None), scope


# ── [ORCH-RELIABILITY-1] Brief 2 · ORCH-PRELIST-1: the gate's pre-list, in the brief Toni reads ─────────────────────
# Four STOPs came from tests a hand-grepped pre-list missed (an index re-export, `vi.mock` factories). At fire, the
# brief's ALLOWED FILES become a synthetic diff — each path touched, uncommitted, in a detached worktree at the
# route's base, which `list --changed <base>` reads as changed — and tests_reaching names what the gate would run.
PRELIST_VAR = "ORCH_PRELIST"   # `off` ⇒ the brief is left byte-identical
PRELIST_HEADING = "## GATE PRE-LIST (generated at fire, {sha7}; D-S7CORE36-03)"
PRELIST_RULE = ("Each stays green unedited except under the brief's rule #8 lines (incl. D-S7CORE36-01 class (iii)); "
                "a red here is STOP (a) like any other.")
PRELIST_WORKTREE_PREFIX = "orch-prelist-"
_ALLOWED_HEAD_RE = re.compile(r"^##\s+(?:[^\n·]*·\s*)?ALLOWED FILES\b[^\n]*$", re.MULTILINE)
_SECTION_END_RE = re.compile(r"^#{1,2}\s", re.MULTILINE)


def brief_allowed_paths(text: str, repo_path: Path) -> list:
    """Every backticked path in the brief's ALLOWED FILES sections (`## ALLOWED FILES`, `## B2 · ALLOWED FILES…`)
    that is an existing non-test file in `repo_path` — a `:line` suffix dropped, first-seen order, each once."""
    briefs, out = _active_briefs_subdir(), []
    for m in _ALLOWED_HEAD_RE.finditer(text or ""):
        end = _SECTION_END_RE.search(text, m.end() + 1)
        for tok in re.findall(r"`([^`\n]+)`", text[m.end(): end.start() if end else len(text)]):
            p = re.sub(r":\d+(?:-\d+)?$", "", tok.strip()).removeprefix("./")
            if (not p or " " in p or p in out or _UNIT_TEST_FILE_RE.search(p) or _under_subdir(p, briefs)
                    or not (repo_path / p).is_file()):
                continue
            out.append(p)
    return out


def _prelist_reach(proj: Path, sha: str, paths: list) -> tuple:
    """(PathReach, None) for `paths` changed at `sha` — a detached worktree at `sha`, each path touched and left
    uncommitted, the dependency trees linked from `proj` (a listing runs nothing); (None, why) when it cannot be
    made. The worktree is removed after, its links first."""
    with tempfile.TemporaryDirectory(prefix=PRELIST_WORKTREE_PREFIX) as td:
        wt = Path(td) / "wt"
        add = subprocess.run(["git", "-C", str(proj), "worktree", "add", "--detach", str(wt), sha],
                             capture_output=True, text=True)
        if add.returncode != 0:
            return None, f"a detached worktree at {sha[:7]} could not be made: {(add.stderr or '').strip()[-200:]}"
        links = []
        try:
            links = _link_unit_deps(proj, wt)
            for p in paths:
                with open(wt / p, "a") as f:
                    f.write("\n")
            return tests_reaching(wt, BranchDiff(base=sha, tip="HEAD", paths=tuple(paths)), files_only=True), None
        finally:
            for d in links:
                d.unlink(missing_ok=True)
            subprocess.run(["git", "-C", str(proj), "worktree", "remove", "--force", str(wt)], capture_output=True)
            subprocess.run(["git", "-C", str(proj), "worktree", "prune"], capture_output=True)


def gate_prelist(brief: Path, proj: Path) -> Optional[str]:
    """[ORCH-RELIABILITY-1] F2.1: append the GATE PRE-LIST block to the route's copy of the brief — every test file
    the gate relates to its ALLOWED FILES that the brief does not already name. Returns the block, or None (the brief
    unchanged, the fire logging why). Never raises: a pre-list that cannot be made never stops a fire."""
    def _not(why: str):
        log.info(f"📋 Gate pre-list not generated: {why}")
        return None
    if os.environ.get(PRELIST_VAR, "").strip().lower() == "off":
        return _not(f"{PRELIST_VAR}=off")
    try:
        text = brief.read_text(encoding="utf-8")
        paths = brief_allowed_paths(text, proj)
        if not paths:
            return _not("the brief's ALLOWED FILES name no existing non-test file")
        sha = _git_read("git rev-parse HEAD", proj)
        if not sha:
            return _not(f"HEAD of {proj} is unreadable")
        reach, why = _prelist_reach(proj, sha, paths)
        if reach is None:
            return _not(why)
        # [ORCH-PRELIST-PARTIAL-1] one leg is enough: a leg that cannot be named is one line, never silently omitted
        missing = [(leg, w) for leg, s, w in (("SIT", reach.sit, reach.sit_why),
                                              ("unit", reach.unit, reach.unit_why)) if s is None]
        if len(missing) == 2:
            return _not("; ".join(f"{leg}: {w}" for leg, w in missing))
        named = lambda f: f in text or f.rsplit("/", 1)[-1] in text   # noqa: E731
        sit = [f for f in reach.sit or () if not named(f)]
        unit = [f for f in dict.fromkeys(reach.unit or ()) if not named(f) and f not in sit]
        rows = [f"- `{f}` (SIT)" for f in sit] + [f"- `{f}` (unit)" for f in unit]
        gaps = [f"- {leg} leg: {w}; the gate runs the full suite at merge" for leg, w in missing]
        block = "\n".join([PRELIST_HEADING.format(sha7=sha[:7]),
                           *(rows or ["- (none beyond the test files this brief already names)"]), *gaps,
                           PRELIST_RULE]) + "\n"
        with open(brief, "a", encoding="utf-8") as f:
            f.write(("" if text.endswith("\n") else "\n") + "\n" + block)
    except Exception as e:
        return _not(f"{type(e).__name__}: {e}")
    log.info(f"📋 Gate pre-list generated: {len(sit)} SIT + {len(unit)} unit files for {len(paths)} allowed files "
             f"at {sha[:7]}" + (f" (the gate's unit leg runs the full suite here: {reach.unit_full})"
                                if reach.unit_full else "") + "".join(f" ({leg}: {w})" for leg, w in missing))
    return block


def _sit_green_record(repo_path: Path, files: list, counts: dict, tallies: dict) -> Optional[dict]:
    """[RED-ON-MAIN-LIFTS-1] {"sha", "files"} of a related live run in which every file named was collected and every test
    passed on a commit as it stands; None when that cannot be said (a count that differs or is not stated, a test skipped,
    a file beside the handback that is not committed). The daemon reads it: was a live red of the last full test mended by a
    build since? Evidence only: never raises, no verdict reads it."""
    try:
        if (counts.get("test_files_total") != len(files) or counts.get("test_files_passed") != len(files)
                or not counts.get("tests_total") or counts.get("tests_passed") != counts["tests_total"]
                or any(tallies.get(k) for k in ("skipped", "todo"))):
            return None
        sha = _git_read("git rev-parse HEAD", repo_path)
        if not sha:
            return None
        st = subprocess.run(["git", "-C", str(repo_path), "--no-optional-locks", "status", "--porcelain",
                             "--untracked-files=all"], capture_output=True, text=True, timeout=120)
        briefs = (_active_briefs_subdir() or "briefs").rstrip("/") + "/"
        if st.returncode != 0 or any(not x[3:].startswith(briefs) for x in st.stdout.splitlines() if x):
            return None
        return {"sha": sha, "files": sorted(_norm_test_path(f) for f in files)}
    except Exception as e:
        log.warning(f"⚠️  SIT gate: the green files were not recorded ({type(e).__name__}: {e})")
        return None


def _log_sit_outcome(archive: Path, repo_path: Path, passed: bool, exit_code: int,
                     duration: float, report_path: Optional[str], error: Optional[str] = None,
                     error_excerpt: Optional[str] = None,
                     test_files_total: Optional[int] = None, test_files_passed: Optional[int] = None,
                     tests_total: Optional[int] = None, tests_passed: Optional[int] = None,
                     tests_failed: Optional[int] = None, batches: Optional[int] = None,
                     isolation: Optional[dict] = None, scope: Optional[str] = None,
                     not_applicable: Optional[str] = None, enumeration: Optional[str] = None,
                     reused: Optional[str] = None, preflight_at: Optional[str] = None,
                     preflight_tip: Optional[str] = None, green: Optional[dict] = None):
    """Append SIT outcome to orchestrator-sit-log.json. [ORCH-2] carries the four collection
    counts (null when the summary did not parse) so "was the gate ever thin?" is answerable
    historically. Old-shape entries without them still load.
    [GATE-SIT-2] `isolation` (SitIsolation.as_log()) is written only when the leg was owed;
    entries without the key are runs where it was not.
    [ORCH-GATE-COST-1] D3: `scope` ("related 2/113" | "full 113" | "none") and, for a leg declared not
    applicable, its sentence — written only when the per-merge leg selected its files.
    [RED-ON-MAIN-LIFTS-1] `green` (_sit_green_record): the files a build's own gate ran green, by name, and the commit."""
    log_file = archive / "orchestrator-sit-log.json"
    entries = []
    if log_file.exists():
        try:
            entries = json.loads(log_file.read_text())
        except (json.JSONDecodeError, IOError):
            entries = []

    entry = {
        "timestamp": datetime.now().isoformat(),
        "repo": str(repo_path),
        "passed": passed,
        "exit_code": exit_code,
        "duration_s": round(duration, 2),
        "report_path": report_path,
        "error": error,
        "test_files_total": test_files_total,
        "test_files_passed": test_files_passed,
        "tests_total": tests_total,
        "tests_passed": tests_passed,
        "tests_failed": tests_failed,  # [ORCH-11] the tally the verdict turned on; null = not stated
        "batches": batches,            # [SIT-RATE-1] null = one unbatched run
    }
    if error_excerpt is not None:
        entry["error_excerpt"] = error_excerpt
    if isolation is not None:
        entry["isolation"] = isolation
    if scope is not None:
        entry["scope"] = scope
    if not_applicable is not None:
        entry["not_applicable"] = not_applicable
    if enumeration is not None:   # [ORCH-SIT-ENUM-PARALLEL-1] only when a worker was started
        entry["enumeration"] = enumeration
    if reused is not None:        # [ORCH-ROUTE-TIME-1] T-1: nothing ran; the executor's preflight record vouched
        entry.update(reused=reused, preflight_at=preflight_at, preflight_tip=preflight_tip)
    if green is not None:
        entry["green"] = green
    entries.append(entry)
    log_file.write_text(json.dumps(entries, indent=2))
    _gate_fingerprint_note("sit", entries, archive)      # [GATE-FAILURE-FINGERPRINT-1] HX-2


def sit_report_aggregate(since: Optional[str] = None):
    """Aggregate archived SIT reports since a given date."""
    archive = SIT_ARCHIVE_DIR
    if not archive.exists():
        print("No SIT archive found."); return

    log_file = archive / "orchestrator-sit-log.json"
    if not log_file.exists():
        print("No SIT log entries found."); return

    entries = json.loads(log_file.read_text())
    if since:
        entries = [e for e in entries if e["timestamp"] >= since]

    if not entries:
        print(f"No SIT runs found since {since or 'beginning'}."); return

    total = len(entries)
    passed = sum(1 for e in entries if e["passed"])
    failed = total - passed
    # [ORCH-GATE-COST-1] D3: a per-merge leg ran a related set, the full suite, or nothing (not applicable)
    not_applicable = sum(1 for e in entries if e.get("not_applicable"))
    related = sum(1 for e in entries if str(e.get("scope") or "").startswith("related"))

    print(f"\n{'═'*60}")
    print(f"SIT REPORT AGGREGATE (since {since or 'all time'})")
    print(f"{'═'*60}")
    print(f"  Total runs:  {total}")
    print(f"  Passed:      {passed} ({100*passed/total:.0f}%)")
    print(f"  Failed:      {failed} ({100*failed/total:.0f}%)")
    if related or not_applicable:
        print(f"  Per-merge related runs: {related}; not applicable (no SIT file related to the diff): {not_applicable}")
    avg_dur = sum(e.get("duration_s", 0) for e in entries) / total
    print(f"  Avg duration: {avg_dur:.1f}s")
    print(f"\n  Recent entries:")
    for e in entries[-10:]:
        status = "✅" if e["passed"] else "❌"
        err = f" ({e['error']})" if e.get("error") else ""
        scope = (f" — {e['not_applicable']}" if e.get("not_applicable")
                 else f" — sit[{e['scope']} files]" if e.get("scope") else "")
        print(f"    {status} {e['timestamp'][:19]} — {e.get('duration_s', 0):.1f}s{err}{scope}")
    print(f"{'═'*60}\n")


# ═══════════════════════════════════════════════════════
# FULL GATE (S7-CORE-30 [ORCH-GATE-COST-1] D4 · D-S7CORE29-02)
# Per merge, SIT runs the related set (D3) and a briefs-only merge runs nothing (D1). The FULL SIT and unit
# suites run here instead: nightly (the queue daemon, `full_gate_nightly` in repos.yaml) and on demand before
# a tester session. Read-only on the repo: a detached worktree at <ref>, removed after; it never merges,
# pushes, or writes a branch. It holds the repo's fire lock while it runs, so no route starts over it.
# ═══════════════════════════════════════════════════════
def full_gate_state_file(repo_name: str) -> Path:
    """state/full-gate-<repo>.json — the last full-gate result for `repo_name` (qstat.sh and `queue_daemon.py
    status` read it). Resolved per call: ORCH_DIR is patched in tests."""
    return _running_marker_dir() / f"{FULL_GATE_PREFIX}{_marker_repo_slug(repo_name)}.json"


def _full_gate_refusal(repo_name: str) -> Optional[str]:
    """Why a full-gate for `repo_name` may not start now, or None. Any live fire lock for that repo — its lock,
    the mirror or a root marker naming it (or naming no repo: unattributable holds, the lock's own rule), or an
    admission claim — admission.live_routes, pid alive; or the queue daemon's own word that a route is live
    (queue-state.json current_batch, daemon pid alive)."""
    mine = os.getpid()
    held = [r for r in admission.live_routes(ORCH_DIR)
            if r.pid != mine and (r.repo == "?" or _marker_repo_slug(r.repo) == _marker_repo_slug(repo_name))]
    if held:
        return "fire lock held — " + "; ".join(r.describe(ORCH_DIR) for r in held)
    st = _read_marker(ORCH_DIR / "queue-state.json") or {}
    cb = st.get("current_batch") if isinstance(st.get("current_batch"), dict) else {}
    if cb.get("file") and st.get("pid") is not None and _pid_alive(st.get("pid")) is not False:
        return (f"the queue daemon (pid {st.get('pid')}) reports a route live — {cb['file']} since "
                f"{cb.get('started_at') or '?'}")
    return None


@dataclass
class FullGateLocalFiles:
    """[ORCH-FULLGATE-LOCAL-FILES-1] what FULL_GATE_LINK_FILES_KEY put into a full gate's worktree — paths only."""
    src: Path
    links: list = field(default_factory=list)       # the symlinks made, torn down with _link_unit_deps's
    linked: list = field(default_factory=list)      # repo-relative paths linked (checked only: present)
    not_linked: list = field(default_factory=list)  # (path, why) — D2: the SIT leg is BLOCKED before any batch
    missing: list = field(default_factory=list)     # the not_linked paths `src` does not have

    @property
    def listed(self) -> int:
        return len(self.linked) + len(self.not_linked)

    @property
    def blocked(self) -> Optional[str]:
        """D2: the SIT leg's BLOCKED sentence — `full_gate_link_files: <path> not in <checkout>` — or None."""
        if not self.not_linked:
            return None
        return f"{FULL_GATE_LINK_FILES_KEY}: " + "; ".join(f"{p} {why}" for p, why in self.not_linked)

    def as_state(self) -> dict:
        return {"linked": list(self.linked), "not_linked": [p for p, _ in self.not_linked]}


def _link_full_gate_files(src: Path, dst: Optional[Path]) -> FullGateLocalFiles:
    """[ORCH-FULLGATE-LOCAL-FILES-1] D1/D2: symlink each path FULL_GATE_LINK_FILES_KEY lists from the checkout `src`
    into the full gate's worktree `dst`, as _link_unit_deps links the dependency trees; `dst` None only checks (the
    dry run enumerating in the checkout). A path is not linked — and said, with why — when it is not repo-relative,
    `src` does not have it, `dst` has it already (tracked, or under a linked tree) or the link fails.
    Existence only: no file is opened, so no value can reach a log (canon §23.9d)."""
    raw = ACTIVE_REPO_CONFIG.get(FULL_GATE_LINK_FILES_KEY) or []
    out = FullGateLocalFiles(src=src)
    for rel in ([raw] if isinstance(raw, str) else raw if isinstance(raw, list) else [raw]):
        p = Path(str(rel))
        if not isinstance(rel, str) or not rel.strip() or p.is_absolute() or ".." in p.parts:
            out.not_linked.append((str(rel), "is not a repo-relative path"))
            continue
        s = src / p
        if not s.exists():
            out.not_linked.append((rel, f"not in {src}"))
            out.missing.append(rel)
            continue
        if dst is None:
            out.linked.append(rel)
            continue
        d = dst / p
        if d.exists() or d.is_symlink():
            out.not_linked.append((rel, "is in the worktree already (tracked, or under a linked tree) — not linked over"))
            continue
        try:
            d.parent.mkdir(parents=True, exist_ok=True)
            d.symlink_to(s.resolve(), target_is_directory=s.is_dir())
        except OSError as e:
            out.not_linked.append((rel, f"could not be linked ({e.strerror or type(e).__name__})"))
            continue
        out.links.append(d)
        out.linked.append(rel)
    return out


def _describe_local_files(lf: dict) -> str:
    """[ORCH-FULLGATE-LOCAL-FILES-1] D3: `local files linked 1/2: a (not linked: b)` — a leg's state["local_files"]."""
    linked, missed = lf.get("linked") or [], lf.get("not_linked") or []
    return (f"local files linked {len(linked)}/{len(linked) + len(missed)}"
            f"{': ' + ', '.join(linked) if linked else ''}{' (not linked: ' + ', '.join(missed) + ')' if missed else ''}")


def _full_gate_sit(wt: Path, archive: Path, previous: Optional[dict],
                   local: Optional[FullGateLocalFiles] = None) -> dict:
    """The full SIT leg on the worktree, judged as the per-merge gate judges a red (F-20, GATE-SIT-2 isolation,
    GATE-CLOCK-1), then compared against the previous full-gate's SIT failures: a confirmed failing file it did
    not have is new. No previous SIT measurement ⇒ every failing file is new."""
    env_name, env_path = _gate_env_file(wt)
    if env_name and not env_path.is_file():
        return {"ran": False, "outcome": "BLOCKED", "signal": "env-file-missing", "detail": f"{env_path} not found",
                "failing_files": None, "new": []}
    if local is not None and local.blocked:
        # [ORCH-FULLGATE-LOCAL-FILES-1] D2: every SIT file that reads it fails at setup — known only after the whole
        # suite (2026-10-16: 31 files down, 12 batches, 1421 s). Said now, before any batch; the unit leg still runs.
        return {"ran": False, "outcome": "BLOCKED", "signal": "local-file-missing", "detail": local.blocked,
                "failing_files": None, "new": []}
    so = run_sit_post_merge(wt, archive)
    out = {"ran": True, "collection": so.collection, "batches": so.batches, "duration_s": round(so.duration_s, 2),
           "clock": "plausible" if so.clock is None else str(so.clock), "contaminated": [], "new": []}
    n = so.test_files_total
    out["scope"] = f"full {'?' if n is None else n}"
    if so.passed and so.error is None:
        out.update(outcome="PASS", failing_files=[])
    elif so.error:
        # a machinery error, an empty collection — and a timeout, which the per-merge leg lets through as
        # advisory: here it is a suite that did not finish, so nothing about it is known
        why = (f"timeout — a batch exceeded its {_unit_repo_timeout(SIT_BATCH_TIMEOUT_KEY, SIT_TIMEOUT)}s budget"
               if so.error == "timeout-advisory" else so.error)
        out.update(outcome="BLOCKED", signal=so.error, detail=so.detail or why, failing_files=None)
    else:
        v = _classify_gate_failure("sit", so.output or "", wt, so.exit_code, tests_failed=so.tests_failed,
                                   files_failed=so.files_failed, isolation=so.isolation, clock=so.clock)
        for msg in sit_verdict_violations(so, v):
            log.error(f"⛔ GATE-SIT-2 invariant: {msg}")
        iso = so.isolation
        out["contaminated"] = list(iso.contaminated) if iso is not None else []
        if v.outcome is GateOutcome.PASS:
            out.update(outcome="PASS", signal=v.signal, detail=v.detail, failing_files=[])
        elif v.outcome is GateOutcome.BLOCKED_ENV:
            out.update(outcome="BLOCKED", signal=v.signal, detail=v.detail, failing_files=None)
        else:
            failing = (list(iso.confirmed) if iso is not None and not iso.skipped and iso.confirmed
                       else _sit_failing_files(so.output))
            out.update(outcome="FAIL(product)", signal=v.signal, detail=v.detail, failing_files=failing)
    if out["failing_files"]:
        before = set((previous or {}).get("failing_files") or ())
        out["previous"] = None if previous is None else {k: previous.get(k) for k in ("at", "sha")}
        out["new"] = [f for f in out["failing_files"] if previous is None or f not in before]
    return out


def _full_gate_unit(wt: Path, archive: Path, sha: str, ck: Optional[str], ref: str,
                    previous: Optional[dict]) -> dict:
    """The full unit suite on the worktree — the same suite, in the same kind of detached worktree, as a
    baseline leg (it is judged as one: `unit-baseline`). Compared against the content-keyed baseline for this
    tree (D2); else the nearest measured ancestor, said approximate; else the previous full-gate's unit
    failures; else nothing, and every failing file is new. A new failing file is confirmed alone ([ORCH-6]) —
    one that passes alone is a flake, named, not new. A plausible measurement with no content hit is cached as
    this tree's baseline: the next route off it reuses it.

    [ORCH-FULLGATE-CACHE-1] 1b: when the cache already holds a judged, fresh, full-suite measurement of this tree
    (_full_gate_reusable), that measurement is the leg — no suite run, `reused` in the state — judged as above
    against the chain from its second link (it is never its own baseline), and never stored back."""
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    if not test_cmd or ACTIVE_REPO_NAME not in _unit_gate_eligible_repos():
        return {"ran": False, "outcome": "not gated", "detail": f"{ACTIVE_REPO_NAME}: no test_cmd in repos.yaml",
                "failing_files": None, "new": []}
    label = f"full-gate {ref}@{sha[:7]}"
    load_check = _unit_load_check_said("full-gate unit")   # [ORCH-FULLGATE-WT-FSDENY-1] G-A4
    fg_load, fg_holders = None, ()   # [GATE-OVERLOAD-CLASSIFY-1] a reused leg has no clocks: no evidence
    reused, why_not = _full_gate_reusable(archive, sha, ck, test_cmd)
    if reused is not None:
        # [ORCH-FULLGATE-CACHE-1] 1b: this tree's judged full-suite measurement IS the unit leg — no suite run
        at, age = str(reused.get("sha") or "?"), _full_gate_age(reused)
        run = _unit_run_from_cache(reused, f"{label} (reused: measured at {at[:7]})")
        log.info(f"♻️ full-gate unit: reused measured run {at[:7]} ({age}) — {run.collection}; the suite is not run "
                 f"again on a tree measured {age} (≤ {_full_gate_reuse_max_h()} h, {FULL_GATE_REUSE_MAX_H_KEY}; "
                 f"{FULL_GATE_REUSE_VAR}=off runs it)")
    else:
        log.info(f"🧪 full-gate unit: {test_cmd} — {label}, the full suite (no measured run to reuse: {why_not})")
        run = _run_unit_suite(test_cmd, wt, label, timeout=_full_gate_unit_timeout())   # [FULLGATE-UNIT-BUDGET-1]
        log.info(f"🧪 full-gate unit run — {run.describe}")
        if _overload_on():   # [GATE-OVERLOAD-CLASSIFY-1] read before _judge_leg records the leg
            fg_load, fg_holders = _leg_load_said("unit-baseline", run.clocks, archive), _heavy_lock_holders()
        run.clock = _judge_leg("unit-baseline", run.clocks, archive, red=run.exit_code != 0 or bool(run.failures),
                               completed=run.error is None)
    out = {"ran": True, "command": test_cmd, "collection": run.collection, "duration_s": round(run.duration_s, 2),
           "clock": "plausible" if run.clock is None else str(run.clock), "new": [], "flaky": []}
    if reused is not None:
        out.update(ran=False, clock="plausible (judged when measured)",
                   reused={"sha": reused.get("sha"), "measured_at": reused.get("measured_at"), "age": age,
                           "measured_as": reused.get("measured_as") or "baseline",
                           "note": f"reused measured run {at[:7]}, {age}"})
    if run.error or not _unit_is_measurement(run) or run.failures is None:
        why = run.error or run.collection or "no parseable summary"
        return {**out, "outcome": "BLOCKED", "signal": "unmeasurable", "detail": f"the suite did not measure ({why})",
                "failing_files": None}
    out["failing_files"] = list(run.failing_files)
    # [ORCH-FULLGATE-WT-FSDENY-1] G-A2: files that could not load — never compared, never a later `previous`
    unloadable = _unit_unloadable(run) if load_check else {}
    if unloadable:
        out["failing_files"] = None
        out[UNIT_LOAD_SIGNAL] = {"files": len(unloadable), "first": next(iter(unloadable)),
                                 "denied": unloadable[next(iter(unloadable))]}
    # G-A3: the collection against the chain's measurements — a shrunken one is not a verdict
    coll = _full_gate_collection(archive, sha, ck, test_cmd, run, reused) if load_check and not unloadable else None
    if coll is not None:
        out["collection_check"] = coll
        if coll.get("blocked"):
            return {**out, "outcome": "BLOCKED", "signal": "collection-shrank", "detail": coll["line"],
                    "failing_files": None}
    # a reused leg is not its own baseline: the chain starts at the nearest measured ancestor of another tree
    hit = _unit_cache_lookup(archive, ACTIVE_REPO_NAME, sha, test_cmd, content_key=ck) if ck and reused is None \
        else None
    hit = hit if hit and _unit_cache_judged(hit) else None
    if hit:
        ref_files = set(hit.get("failing_files") or ())
        base = {"source": "cache", "sha": hit.get("sha"),
                "note": f"cache hit by content: measured at {str(hit.get('sha'))[:7]}, this tree {sha[:7]}"}
    elif (anc := _unit_cache_ancestor(PROJECT_ROOT, archive, ACTIVE_REPO_NAME, sha, test_cmd,
                                      exclude_ck=ck if reused is not None else None)) is not None:
        ref_files = set(anc.get("failing_files") or ())
        base = {"source": "ancestor-cache", "sha": anc.get("sha"),
                "note": f"nearest measured ANCESTOR {str(anc.get('sha'))[:7]}, {anc.get('ancestor_distance', '?')} "
                        f"commit(s) back — approximate, stated as such"}
    elif previous is not None:
        ref_files = set(previous.get("failing_files") or ())
        base = {"source": "previous-full-gate", "sha": previous.get("sha"),
                "note": f"no measured baseline for this tree or an ancestor; the previous full-gate "
                        f"({str(previous.get('sha'))[:7]}, {previous.get('at')})"}
    else:
        ref_files = set()
        base = {"source": "none", "sha": None, "note": "nothing measured to compare against — every failing file is new"}
    out["baseline"] = base
    suspects = tuple(sorted(set(run.failing_files) - ref_files - set(unloadable)))
    if suspects and run.file_errors is not None:   # [ORCH-FULLGATE-WT-FSDENY-1] G-B1
        out["confirm_errors"] = {f: list(run.file_errors.get(f, ())) for f in suspects}
    if suspects and run.test_errors is not None:   # [GATE-ERROR-ARCHIVE-1] each failing test of a suspect, its line
        out["confirm_tests"] = {t: run.test_errors.get(t) for t in (run.failing_tests or ())
                                if _unit_test_file(t) in suspects}
    if suspects and reused is None and _overload_on():   # [GATE-OVERLOAD-CLASSIFY-1] no branch: every file unrelated
        evidence = ([f"full-suite leg {fg_load}"] if fg_load else []) + (
            [f"full-suite leg IMPLAUSIBLE {run.clock}"] if run.clock is not None else []) + (
            [f"heavy.lock held by pid {', '.join(str(p) for p in fg_holders)} at the leg's end"] if fg_holders else [])
        fg_ovl = overload_judgement(suspects, run, (), evidence, *_overload_settings())
        _overload_say(fg_ovl, f"full gate {label}")
        if fg_ovl["overloaded"]:   # the state's unit leg carries it only then (today's keys otherwise)
            out["overload"] = fg_ovl
            _overload_record(archive, {"kind": "full-gate", "run": label, "files": list(suspects),
                                       "judgement": fg_ovl})
    if run.clock is None and hit is None and reused is None and ck and _unit_is_cacheable(run) \
            and not (coll or {}).get("dropped"):   # G-A3: a dropped collection is never a reference (no ratchet)
        _unit_cache_store(archive, ACTIVE_REPO_NAME, sha, test_cmd, run, repo_path=PROJECT_ROOT, content_key=ck)
        out["cached"] = True
    said = f"{out['reused']['note']}; " if reused is not None else ""

    def _denied(extra: str = "") -> dict:   # G-A2: nothing confirmed among the files that loaded
        d = f"{said}{_unit_load_said(tuple(unloadable.items()))} — no regression among the files that loaded{extra}"
        log.error(f"⛔ full-gate unit: {d} — BLOCKED(environment), not PASS, not FAIL(product)")
        return {**out, "outcome": "BLOCKED", "signal": UNIT_LOAD_SIGNAL, "detail": d}
    if not suspects:
        if unloadable:
            return _denied()
        return {**out, "outcome": "PASS", "detail": f"{said}{run.failures} failure(s), no failing file outside the "
                                                    f"baseline ({base['source']})"}
    if run.clock is not None:
        return {**out, "outcome": "BLOCKED", "signal": "clock-implausible",
                "detail": f"{run.clock} — failing file(s) {', '.join(suspects)} measured on that clock"}
    flakes, regressions, confirm = _unit_confirm_new_files(wt, test_cmd, label, suspects)
    if load_check and regressions and confirm is not None and confirm.load_denied:
        gone = _unit_unloadable(confirm)   # could not load ALONE either: not confirmed failing
        unloadable.update({f: gone[f] for f in regressions if f in gone})
        regressions = tuple(f for f in regressions if f not in gone)
        out["failing_files"] = None if unloadable else out["failing_files"]
    if confirm is not None:
        confirm.clock = _judge_leg("unit-confirm", confirm.clocks, archive, red=flakes is None or bool(regressions),
                                   completed=confirm.error is None, files=len(suspects))
        out["confirm_clock"] = "plausible" if confirm.clock is None else str(confirm.clock)
    if flakes is None:
        return {**out, "outcome": "BLOCKED", "signal": "confirmation-unmeasurable",
                "detail": f"failing file(s) {', '.join(suspects)} could not be confirmed alone"}
    out["flaky"] = list(flakes)
    if regressions and confirm.clock is not None:
        return {**out, "outcome": "BLOCKED", "signal": "clock-implausible",
                "detail": f"{confirm.clock} — {', '.join(regressions)} confirmed on that clock"}
    if regressions:
        also = f"; also {_unit_load_said(tuple(unloadable.items()))}" if unloadable else ""   # G-A2: the real red wins
        return {**out, "outcome": "FAIL(product)", "new": list(regressions),
                "detail": f"{said}failing alone, not in the baseline ({base['source']}): {', '.join(regressions)}{also}"}
    if unloadable:
        return _denied(f"; flaky in isolation, not new: {', '.join(flakes)}" if flakes else "")
    return {**out, "outcome": "PASS", "detail": f"{said}failing file(s) outside the baseline passed alone (flaky, not "
                                                f"new): {', '.join(flakes)}"}


# ── [ORCH-FULLGATE-WT-FSDENY-1] G-A3 · the full gate's collection against the chain's measurements ─────────────────
# 2026-11-12 08:04 the nightly collected 19543 tests on a tree the checkout had measured at 20300 and returned a
# verdict anyway. The unit leg's tests_total is compared with a fixed reference — the same tree's measurement, else
# the MAX of the nearest full_gate_collection_ref_n measured ancestors — less the tests in test files deleted since
# (a static `it(` / `test(` count: unit runs store no per-file counts). A drop beyond the threshold is
# BLOCKED(environment); any drop is never cached, so it never becomes a reference (no ratchet).
FULL_GATE_COLLECTION_DROP_PCT_KEY = "full_gate_collection_drop_pct"            # ancestor reference, percent
FULL_GATE_COLLECTION_DROP_PCT = 2.0
FULL_GATE_COLLECTION_DROP_SAME_PCT_KEY = "full_gate_collection_drop_same_pct"  # same content key, percent
FULL_GATE_COLLECTION_DROP_SAME_PCT = 0.5
FULL_GATE_COLLECTION_REF_N_KEY = "full_gate_collection_ref_n"                  # measured ancestors considered
FULL_GATE_COLLECTION_REF_N = 5
_UNIT_TEST_CALL_RE = re.compile(r"(?<![\w.$])(?:it|test)(?:\.(?:each|skip|only|todo))*\s*[(`]")
_UNIT_TEST_NAME_RE = re.compile(r"\.test\.[^/]+$")


def _full_gate_number(key: str, default, integer: bool = False):
    """A positive number from repos.yaml, else `default` — a bad value is ignored loudly, never an exception."""
    raw = ACTIVE_REPO_CONFIG.get(key)
    if raw in (None, ""):
        return default
    try:
        v = int(raw) if integer and not isinstance(raw, bool) else float(raw) if not isinstance(raw, bool) else -1
    except (TypeError, ValueError):
        v = -1
    if v <= 0:
        log.warning(f"⚠️  full-gate unit: repos.yaml {key}={raw!r} is not a positive number — using {default}")
        return default
    return v


def _unit_cache_measured_ancestors(repo_path: Path, archive: Path, repo_name: str, sha: str, cmd: str, n: int,
                                   exclude_ck: Optional[str] = None) -> list:
    """G-A3: the `n` nearest judged FULL-suite cache measurements of strict ancestors of `sha` that carry a
    tests_total, nearest first, each with `ancestor_distance`. `exclude_ck`: a reused leg's own tree never counts."""
    found = []
    for e in _unit_cache_load(archive).values():
        if not isinstance(e, dict) or e.get("repo") != repo_name or e.get("test_cmd") != cmd:
            continue
        if (exclude_ck and e.get("content_key") == exclude_ck) or not e.get("sha") or e.get("sha") == sha:
            continue
        if not _unit_cache_judged(e) or (e.get("scope") or "full") != "full" \
                or not isinstance(e.get("tests_total"), int) or isinstance(e.get("tests_total"), bool):
            continue
        if subprocess.run(["git", "-C", str(repo_path), "merge-base", "--is-ancestor", e["sha"], sha],
                          capture_output=True).returncode != 0:
            continue
        d = subprocess.run(["git", "-C", str(repo_path), "rev-list", "--count", f"{e['sha']}..{sha}"],
                           capture_output=True, text=True)
        try:
            found.append(dict(e, ancestor_distance=int((d.stdout or "").strip())))
        except ValueError:
            continue
    return sorted(found, key=lambda e: e["ancestor_distance"])[:n]


def _unit_deleted_tests(repo_path: Path, ref_sha: str, sha: str) -> tuple:
    """G-A3: (tests counted, [deleted test files counted], [deleted test files unreadable]) — every `*.test.*` file
    `git diff --name-status -M <ref_sha> <sha>` says was deleted, its `it(` / `test(` calls (with .each / .skip /
    .only / .todo) counted in `git show <ref_sha>:<file>`. A diff that cannot be read deletes nothing."""
    r = subprocess.run(["git", "-C", str(repo_path), "diff", "--name-status", "-M", ref_sha, sha],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return 0, [], []
    total, counted, unread = 0, [], []
    for line in (r.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 2 or parts[0] != "D" or not _UNIT_TEST_NAME_RE.search(parts[1]):
            continue
        s = subprocess.run(["git", "-C", str(repo_path), "show", f"{ref_sha}:{parts[1]}"],
                           capture_output=True, text=True)
        if s.returncode != 0:
            unread.append(parts[1])
            continue
        total += len(_UNIT_TEST_CALL_RE.findall(s.stdout or ""))
        counted.append(parts[1])
    return total, counted, unread


def _full_gate_collection(archive: Path, sha: str, ck: Optional[str], test_cmd: str, run: UnitSuiteRun,
                          reused: Optional[dict]) -> dict:
    """G-A3: the collection check's record (state `unit.collection_check`): `blocked` ⇒ the leg is
    BLOCKED(environment) with `line`; `dropped` ⇒ fewer tests than the reference — judged as today, never cached.
    No reference ⇒ judged as today, and the line says so. A reused leg is compared from the chain's second link."""
    n = run.tests_total
    if not isinstance(n, int):
        line = "🔎 full-gate unit: the run states no test total — no collection comparison; judged as today"
        log.info(line)
        return {"reference": None, "line": line}
    same = None
    if reused is None and ck:
        hit = _unit_cache_lookup(archive, ACTIVE_REPO_NAME, sha, test_cmd, content_key=ck)
        if hit and _unit_cache_judged(hit) and (hit.get("scope") or "full") == "full" \
                and isinstance(hit.get("tests_total"), int):
            same = hit
    if same is not None:
        refs, kind = [same], "same content key"
        pct, key = _full_gate_number(FULL_GATE_COLLECTION_DROP_SAME_PCT_KEY, FULL_GATE_COLLECTION_DROP_SAME_PCT), \
            FULL_GATE_COLLECTION_DROP_SAME_PCT_KEY
    else:
        k = _full_gate_number(FULL_GATE_COLLECTION_REF_N_KEY, FULL_GATE_COLLECTION_REF_N, integer=True)
        refs = _unit_cache_measured_ancestors(PROJECT_ROOT, archive, ACTIVE_REPO_NAME, sha, test_cmd, k,
                                              exclude_ck=ck if reused is not None else None)
        kind = f"max of the {len(refs)} nearest measured ancestor(s) ({FULL_GATE_COLLECTION_REF_N_KEY} {k})"
        pct, key = _full_gate_number(FULL_GATE_COLLECTION_DROP_PCT_KEY, FULL_GATE_COLLECTION_DROP_PCT), \
            FULL_GATE_COLLECTION_DROP_PCT_KEY
    if not refs:
        line = (f"🔎 full-gate unit: collected {n} tests — no measurement to compare the collection with (no judged "
                f"full-suite measurement of this tree{' other than the reused one' if reused is not None else ''} or "
                f"of a measured ancestor); judged as today")
        log.info(line)
        return {"reference": None, "tests_total": n, "line": line}
    ref = max(refs, key=lambda e: e["tests_total"])
    ref_sha = str(ref.get("sha"))
    deleted, counted, unread = _unit_deleted_tests(PROJECT_ROOT, ref_sha, sha)
    m = ref["tests_total"] - deleted
    said = []
    if counted:
        said.append(f"approx −{deleted} deleted ({len(counted)} test file(s) deleted since {ref_sha[:7]}, static "
                    f"it(/test( count)")
    if unread:
        said.append(f"{len(unread)} deleted test file(s) unreadable at {ref_sha[:7]}, not subtracted: "
                    f"{', '.join(unread[:BRIEFS_ONLY_NAMED_FILES])}")
    why = f"[{kind}; threshold {pct:g}% ({key}){'; ' + '; '.join(said) if said else ''}]"
    rec = {"reference": ref["tests_total"], "reference_sha": ref_sha, "kind": kind, "deleted_tests": deleted,
           "deleted_unreadable": unread, "compared_with": m, "tests_total": n, "threshold_pct": pct}
    if n >= m:
        rec["line"] = f"🔎 full-gate unit: collected {n} tests vs {m} at {ref_sha[:7]} — not fewer; judged as today {why}"
        log.info(rec["line"])
        return rec
    drop = (m - n) * 100.0 / m if m > 0 else 0.0
    rec.update(dropped=True, drop_pct=round(drop, 3))
    if drop > pct:
        rec.update(blocked=True, line=f"⛔ full-gate unit: collected {n} tests vs {m} at {ref_sha[:7]} (−{drop:.1f}%) "
                                      f"— BLOCKED(environment), not FAIL(product) {why}")
        log.error(rec["line"])
        return rec
    rec["line"] = (f"🔎 full-gate unit: collected {n} tests vs {m} at {ref_sha[:7]} (−{drop:.2f}%) — within the "
                   f"threshold: judged as today; NOT cached, never a reference (no ratchet) {why}")
    log.warning(rec["line"])
    return rec


# ── [ORCH-FULLGATE-CACHE-1] 1b · the nightly reuses a measured unit run (D-S7CORE33-36 fix #4) ────────────────────
FULL_GATE_REUSE_VAR = "ORCH_FULLGATE_REUSE"          # `off` ⇒ the full gate always runs the unit suite, as before
FULL_GATE_REUSE_MAX_H_KEY = "full_gate_reuse_max_h"  # repos.yaml: the oldest measurement a full gate reuses, hours
FULL_GATE_REUSE_MAX_H = 24


def _full_gate_reuse_max_h() -> int:
    return _unit_repo_timeout(FULL_GATE_REUSE_MAX_H_KEY, FULL_GATE_REUSE_MAX_H)


def _full_gate_age(e: dict) -> str:
    try:
        h = (datetime.now() - datetime.fromisoformat(str(e.get("measured_at")))).total_seconds() / 3600
    except (TypeError, ValueError):
        return "age unknown"
    return f"{h * 60:.0f} min old" if h < 1 else f"{h:.1f} h old"


def _full_gate_reusable(archive: Path, sha: str, ck: Optional[str], test_cmd: str, persist: bool = True) -> tuple:
    """(entry, None) when the content-keyed cache holds a measurement of this tree a full gate may use as its unit
    leg: judged plausible, a FULL-suite run of this very test_cmd, measured no more than full_gate_reuse_max_h ago
    (and not in the future); else (None, why not). Fails toward running the suite: anything unread is a no."""
    if os.environ.get(FULL_GATE_REUSE_VAR, "").strip().lower() == "off":
        return None, f"{FULL_GATE_REUSE_VAR}=off"
    if not ck:
        return None, "this tree's content key could not be read"
    e = _unit_cache_lookup(archive, ACTIVE_REPO_NAME, sha, test_cmd, content_key=ck, persist=persist)
    if not e:
        return None, f"no cached measurement of this tree for `{test_cmd}`"
    if not _unit_cache_judged(e):
        return None, f"the cached measurement at {str(e.get('sha'))[:7]} was never clock-judged"
    if (e.get("scope") or "full") != "full":
        return None, f"the cached measurement at {str(e.get('sha'))[:7]} is a {e.get('scope')}-only run, not the suite"
    if e.get("failures") is None:
        return None, f"the cached measurement at {str(e.get('sha'))[:7]} carries no failure count"
    try:
        age_h = (datetime.now() - datetime.fromisoformat(str(e.get("measured_at")))).total_seconds() / 3600
    except (TypeError, ValueError):
        return None, f"the cached measurement at {str(e.get('sha'))[:7]} has no readable measured_at"
    if age_h < 0:
        return None, f"the cached measurement at {str(e.get('sha'))[:7]} is dated in the future ({e.get('measured_at')})"
    if age_h > _full_gate_reuse_max_h():
        return None, (f"the cached measurement at {str(e.get('sha'))[:7]} is {age_h:.1f} h old (> "
                      f"{FULL_GATE_REUSE_MAX_H_KEY} {_full_gate_reuse_max_h()} h)")
    return e, None


def _full_gate_previous(state: dict, leg: str) -> Optional[dict]:
    """The newest earlier result that MEASURED `leg` ({"at", "sha", "failing_files"}), from the state file's
    last result and its history; None when no full-gate has measured it."""
    if not state:
        return None
    rows = [{"at": state.get("finished_at"), "sha": state.get("sha"),
             "failing_files": (state.get(leg) or {}).get("failing_files")}]
    rows += [{"at": h.get("at"), "sha": h.get("sha"), "failing_files": h.get(f"{leg}_failing_files")}
             for h in reversed(state.get("history") or []) if isinstance(h, dict)]
    return next((r for r in rows if r["failing_files"] is not None), None)


def _full_gate_dry_run(ref: str, sha: str, ck: Optional[str], refusal: Optional[str]) -> int:
    """Enumerate and print the plan; run nothing, take no lock. The suite is enumerated in the project checkout
    when it is clean at <ref>'s commit (nothing is written), else in a detached worktree removed after."""
    test_cmd = (ACTIVE_REPO_CONFIG.get("test_cmd") or "").strip()
    gates = tuple((PRE_MERGE_GATES.get(ACTIVE_REPO_NAME) or {}).get("gates") or ())
    print(f"full-gate --dry-run {ACTIVE_REPO_NAME} @ {ref} = {sha[:12]} (content key {ck or 'unreadable'})")
    print(f"  lock: {'HELD — a real run would refuse (exit 2): ' + refusal if refusal else 'free — a real run would start now'}")
    head = _git_read("git rev-parse HEAD", PROJECT_ROOT)
    clean = not _git_read("git status --porcelain", PROJECT_ROOT)
    rc = 0
    local = None
    if "sit" in gates:
        if head == sha and clean:
            where, plan = f"the project checkout {PROJECT_ROOT} (clean, at {sha[:7]})", _sit_plan(PROJECT_ROOT)
        else:
            with tempfile.TemporaryDirectory(prefix=FULL_GATE_WORKTREE_PREFIX) as td:
                wt = Path(td) / "wt"
                add = subprocess.run(["git", "-C", str(PROJECT_ROOT), "worktree", "add", "--detach", str(wt), sha],
                                     capture_output=True, text=True)
                links = _link_unit_deps(PROJECT_ROOT, wt) if add.returncode == 0 else []
                if add.returncode == 0:
                    local = _link_full_gate_files(PROJECT_ROOT, wt)     # [ORCH-FULLGATE-LOCAL-FILES-1] D1
                    links += local.links
                plan = _sit_plan(wt) if add.returncode == 0 else SitPlan(error="worktree-failed",
                                                                         detail=add.stderr.strip()[-300:])
                for d in links:
                    d.unlink(missing_ok=True)
                subprocess.run(["git", "-C", str(PROJECT_ROOT), "worktree", "remove", "--force", str(wt)],
                               capture_output=True)
                subprocess.run(["git", "-C", str(PROJECT_ROOT), "worktree", "prune"], capture_output=True)
            where = f"a detached worktree at {sha[:7]} (the checkout is at {head[:7] or '?'}"\
                    f"{'' if clean else ', dirty'}), removed after"
        if plan is None:
            print(f"  SIT: one unbatched run of the whole suite (no {SIT_LIST_CMD_KEY} in repos.yaml)")
        elif plan.error:
            print(f"  SIT: could not enumerate in {where} — {plan.error}: {plan.detail}")
            rc = 1
        else:
            print(f"  SIT: sit[full {len(plan.files)} files] — {len(plan.files)} files"
                  f"{'' if plan.tests_expected is None else f' / {plan.tests_expected} tests'} enumerated in {where}; "
                  f"{len(plan.batches)} batches of ≤{plan.batch_files}, {plan.pause_s}s pause between, "
                  f"{plan.timeout_s}s per batch")
    else:
        print(f"  SIT: not gated for {ACTIVE_REPO_NAME} (PRE_MERGE_GATES)")
    # [ORCH-FULLGATE-LOCAL-FILES-1] D2: each listed local file, present or missing — never opened
    local = local if local is not None else _link_full_gate_files(PROJECT_ROOT, None)
    for rel in local.linked:
        print(f"  local file {rel} ({FULL_GATE_LINK_FILES_KEY}): present in {PROJECT_ROOT} — would be linked into "
              f"the worktree")
    for rel, why in local.not_linked:
        effect = ("a real run's SIT leg would be BLOCKED before any batch, the unit leg still runs" if "sit" in gates
                  else "SIT is not gated here, so nothing is BLOCKED")
        print(f"  local file {rel} ({FULL_GATE_LINK_FILES_KEY}): {'MISSING' if rel in local.missing else 'NOT LINKED'}"
              f" — {rel} {why}; {effect}")
        rc = 1 if "sit" in gates else rc
    if test_cmd and ACTIVE_REPO_NAME in _unit_gate_eligible_repos():
        hit = (_unit_cache_lookup(SIT_ARCHIVE_DIR, ACTIVE_REPO_NAME, sha, test_cmd, content_key=ck, persist=False)
               if ck else None)
        base = (f"cache hit by content (measured at {str(hit.get('sha'))[:7]})" if hit and _unit_cache_judged(hit)
                else "no content-keyed entry — the nearest measured ancestor, else the previous full-gate")
        reuse, why_not = (_full_gate_reusable(SIT_ARCHIVE_DIR, sha, ck, test_cmd, persist=False) if hit else (None, "no entry"))
        if reuse is not None:   # [ORCH-FULLGATE-CACHE-1] 1b
            print(f"  unit: `{test_cmd}` — NOT run: reused measured run {str(reuse.get('sha'))[:7]} "
                  f"({_full_gate_age(reuse)}); baseline: the nearest measured ancestor, else the previous full-gate")
        else:
            print(f"  unit: `{test_cmd}` — the full suite, budget "
                  f"{_full_gate_unit_timeout()}s; baseline: {base}")
    else:
        print(f"  unit: not gated for {ACTIVE_REPO_NAME} (no test_cmd)")
    print(f"  writes: {LOG_DIR / LOG_SUBDIR}/{FULL_GATE_PREFIX}<ts>.log, {full_gate_state_file(ACTIVE_REPO_NAME)} "
          f"— nothing run, nothing written (--dry-run)")
    return rc


def _full_gate_due(due: Optional[str], started: datetime) -> dict:
    """[NIGHTLY-MISSED-SAID-1] {due_at, began_late_min} of a scheduled run; {} without a time that can be read."""
    try:
        at = datetime.fromisoformat(str(due)) if due else None
        return {"due_at": at.isoformat(), "began_late_min": max(0, int((started - at).total_seconds() // 60))} if at else {}
    except (TypeError, ValueError):
        return {}


def full_gate(ref: str = "", dry_run: bool = False, log_path: Optional[str] = None,
              trigger: str = "on-demand", requested_by: Optional[str] = None, due: Optional[str] = None) -> int:
    """[ORCH-GATE-COST-1] D4: the `full-gate` subcommand for the active repo. Exit 0 only when nothing is new
    (PASS); 1 for NEW FAILURES or BLOCKED; 2 when refused — a fire lock for the repo held, the daemon reporting a
    route live, or a ref that is not a commit — with nothing run. Writes `log_path` (else
    logs/<log_subdir>/full-gate-<ts>.log) and state/full-gate-<repo>.json.
    [ORCH-FULLGATE-CACHE-1] 1c: `requested_by` — who asked for an on-demand run (main() refuses one without it);
    recorded in the state file.
    [NIGHTLY-MISSED-SAID-1] `due`: when a scheduled run was due (the daemon says it); the state file then holds `due_at`
    and `began_late_min`."""
    repo, ref = ACTIVE_REPO_NAME, ref or MERGE_TARGET
    sha = _git_read(f"git rev-parse --verify -q {shlex.quote(ref + '^{commit}')}", PROJECT_ROOT)
    if not sha:
        print(f"⛔ full-gate {repo}: refused — {ref!r} is not a commit in {PROJECT_ROOT}; nothing run", file=sys.stderr)
        return 2
    ck = _unit_content_key(PROJECT_ROOT, sha)
    refusal = _full_gate_refusal(repo)
    if dry_run:
        return _full_gate_dry_run(ref, sha, ck, refusal)
    if refusal:
        print(f"⛔ full-gate {repo}: refused — {refusal}; nothing run", file=sys.stderr)
        log.error(f"⛔ full-gate {repo}: refused — {refusal}; nothing run")
        return 2
    started = datetime.now()
    ts = started.strftime("%Y%m%d-%H%M%S")
    handler = None
    if not log_path:
        log_path = str(ensure_log_subdir(LOG_SUBDIR) / f"{FULL_GATE_PREFIX}{ts}.log")
        handler = logging.FileHandler(log_path)
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)-7s] %(message)s", datefmt="%H:%M:%S"))
        log.addHandler(handler)
    lock = _running_marker_path(repo)
    td = Path(tempfile.mkdtemp(prefix=FULL_GATE_WORKTREE_PREFIX))
    wt = td / "wt"
    # the repo's fire lock, as a route takes it: no route starts over this run; a dead one is P-STALE's, and its
    # route_worktree tells dead-route recovery the main checkout was never this run's
    _write_running_marker(Path(f"{FULL_GATE_PREFIX}{ts}"), repo, PROJECT_ROOT, f"full-gate {ref}", None, False,
                          route_worktree=wt)
    links, state = [], {}
    try:
        late = _full_gate_refusal(repo)
        if late:
            print(f"⛔ full-gate {repo}: refused — {late}; nothing run", file=sys.stderr)
            log.error(f"⛔ full-gate {repo}: refused — {late} (taken between the check and the lock); nothing run")
            return 2
        log.info(f"🌙 full-gate {repo} @ {ref} = {sha[:7]} ({trigger}"
                 f"{f', requested by {requested_by}' if requested_by else ''}) — the full SIT and unit suites in a detached "
                 f"worktree {wt}; content key {ck or 'unreadable'}; log {log_path}")
        add = subprocess.run(["git", "-C", str(PROJECT_ROOT), "worktree", "add", "--detach", str(wt), sha],
                             capture_output=True, text=True)
        prior = _read_marker(full_gate_state_file(repo)) or {}
        if add.returncode != 0:
            sit = unit = {"ran": False, "outcome": "BLOCKED", "signal": "worktree-failed",
                          "detail": (add.stderr or "").strip()[-300:], "failing_files": None, "new": []}
        else:
            links = _link_unit_deps(PROJECT_ROOT, wt)
            local = _link_full_gate_files(PROJECT_ROOT, wt)     # [ORCH-FULLGATE-LOCAL-FILES-1] D1: torn down with them
            links += local.links
            gates = tuple((PRE_MERGE_GATES.get(repo) or {}).get("gates") or ())
            if local.listed:
                log.info(f"🔗 full-gate {repo}: {FULL_GATE_LINK_FILES_KEY} — {_describe_local_files(local.as_state())}")
            if local.blocked:
                (log.error if "sit" in gates else log.warning)(
                    f"⛔ full-gate {repo}: {local.blocked} — "
                    + ("the SIT leg is BLOCKED before any batch; the unit leg runs" if "sit" in gates
                       else "SIT is not gated here"))
            sit = (_full_gate_sit(wt, SIT_ARCHIVE_DIR, _full_gate_previous(prior, "sit"), local) if "sit" in gates else
                   {"ran": False, "outcome": "not gated", "detail": f"{repo}: no SIT leg (PRE_MERGE_GATES)",
                    "failing_files": None, "new": []})
            unit = _full_gate_unit(wt, SIT_ARCHIVE_DIR, sha, ck, ref, _full_gate_previous(prior, "unit"))
            if local.listed:
                for l in (sit, unit):                           # D3: each leg says what it ran with
                    l["local_files"] = local.as_state()
        legs = (sit, unit)
        outcome = ("NEW FAILURES" if any(l.get("new") for l in legs)
                   else "BLOCKED" if any(l.get("outcome") == "BLOCKED" for l in legs) else "PASS")
        finished = datetime.now()
        state = {"repo": repo, "ref": ref, "sha": sha, "content_key": ck, "trigger": trigger,
                 **({"requested_by": requested_by} if requested_by else {}), **_full_gate_due(due, started),
                 "started_at": started.isoformat(), "finished_at": finished.isoformat(),
                 "duration_s": round((finished - started).total_seconds(), 1), "outcome": outcome,
                 "exit_code": 0 if outcome == "PASS" else 1, "log": log_path, "sit": sit, "unit": unit,
                 "clock": {"sit": sit.get("clock", "not measured"), "unit": unit.get("clock", "not measured"),
                           "unit_confirm": unit.get("confirm_clock", "not engaged")}}
        history = list(prior.get("history") or [])
        if prior.get("sha"):
            history.append({"at": prior.get("finished_at"), "sha": prior.get("sha"), "outcome": prior.get("outcome"),
                            "sit_failing_files": (prior.get("sit") or {}).get("failing_files"),
                            "unit_failing_files": (prior.get("unit") or {}).get("failing_files")})
        state["history"] = history[-FULL_GATE_HISTORY_KEEP:]
        try:
            full_gate_state_file(repo).parent.mkdir(parents=True, exist_ok=True)
            tmp = full_gate_state_file(repo).with_suffix(".json.tmp")
            tmp.write_text(json.dumps(state, indent=2, default=str))
            os.replace(tmp, full_gate_state_file(repo))
        except OSError as e:
            log.error(f"⛔ full-gate {repo}: state file not written ({e})")
        if unit.get("confirm_errors"):   # [GATE-ERROR-ARCHIVE-1] the census's run id: full-gate:<the log's stamp>
            m = _FULL_GATE_RUN_RE.search(str(log_path))
            _gate_errors_note(SIT_ARCHIVE_DIR, f"full-gate:{m.group(1)}-{m.group(2)}" if m else f"full-gate:{ts}",
                              "full-gate", unit.get("confirm_errors"), tuple(unit.get("confirm_tests") or ()),
                              unit.get("confirm_tests"), unit.get("flaky") or (), trigger=trigger,
                              at=started.isoformat())

        def _leg(name: str, l: dict) -> str:
            new = f"; NEW: {', '.join(l['new'])}" if l.get("new") else ""
            files = f"; {_describe_local_files(l['local_files'])}" if l.get("local_files") else ""
            reused = f"; {l['reused']['note']}" if l.get("reused") else ""   # [ORCH-FULLGATE-CACHE-1]
            return f"{name} {l.get('outcome')} ({l.get('collection') or l.get('detail') or '-'}){reused}{files}{new}"
        line = (f"🌙 full-gate {repo} @ {sha[:7]} ({ref}): {outcome} — {_leg('sit', sit)} | {_leg('unit', unit)} "
                f"| {state['duration_s']:.0f}s → {full_gate_state_file(repo)}")
        (log.info if outcome == "PASS" else log.error)(line)
        return state["exit_code"]
    finally:
        _unit_links_forget(wt)
        for d in links:
            d.unlink(missing_ok=True)
        subprocess.run(["git", "-C", str(PROJECT_ROOT), "worktree", "remove", "--force", str(wt)], capture_output=True)
        subprocess.run(["git", "-C", str(PROJECT_ROOT), "worktree", "prune"], capture_output=True)
        shutil.rmtree(td, ignore_errors=True)
        held = _read_marker(lock) or {}
        if held.get("pid") == os.getpid():
            _clear_running_marker(repo)      # ours; a lock another process took over is not ours to release
        else:
            _refresh_legacy_running_mirror()
        if handler is not None:
            log.removeHandler(handler)
            handler.close()


# ═══════════════════════════════════════════════════════
# BATCH RUNNER
# ═══════════════════════════════════════════════════════
# ═══════════════════════════════════════════════════════
# [ORCH-HANDBACK-STOP-STATUS-1] A ROUTE WHOSE HANDBACK SAYS STOP IS NOT REPORTED `passed`
# ═══════════════════════════════════════════════════════
# Route 685 STOPPED (g), merged its briefs-only handback and was reported `FINAL STATUS: passed`. The reader
# below judges the handback FILE's first STATUS line; it only ever turns `passed` into `stopped` (fail-open:
# no file / no status line / unreadable ⇒ None, today's verdict) and never changes what merges.
HANDBACK_STATUS_LINES = 40
_HB_STATUS_LABEL_RE = re.compile(r"^(route\s+)?status\s*:", re.IGNORECASE)
_HB_STOP_LETTER_RE = re.compile(r"\bSTOP\s*\(([^()]{1,20})\)")
_HB_STOP_TOKEN_RE = re.compile(r"\bSTOP\s*\([^()]{1,20}\)|\bSTOPPED\b|\bHELD\b")
_HB_NEGATED_RE = re.compile(r"did not fire|not hit|was not hit|no STOP|not STOP", re.IGNORECASE)


@dataclass(frozen=True)
class HandbackStatus:
    """The first `Status:` / `Route status:` line of a handback, classified (G-1)."""
    verdict: str            # "STOP" | "PARTIAL" | "DONE" (DONE = any status line that is not a stop)
    letter: Optional[str]   # "g" for `STOP (g)`; None when the line names no STOP letter
    line: str               # the status line as written (whitespace-stripped)
    path: str

    @property
    def is_stop(self) -> bool:
        return self.verdict in ("STOP", "PARTIAL")

    @property
    def label(self) -> str:
        return f"STOP ({self.letter})" if self.verdict == "STOP" and self.letter else self.verdict


def _classify_handback_status(text: str) -> tuple[str, Optional[str]]:
    """The text after the status label's colon ⇒ (verdict, STOP letter). G-1 steps (1)-(5), in order."""
    m = re.match(r"[A-Za-z]+", text)
    first = m.group(0).upper() if m else ""
    lm = _HB_STOP_LETTER_RE.search(text)
    letter = lm.group(1).strip() if lm else None
    if first in ("STOP", "STOPPED", "HELD"):
        return "STOP", letter
    if first == "PARTIAL" or re.search(r"DONE except", text, re.IGNORECASE):
        return "PARTIAL", None
    for sentence in re.split(r"(?<=[.;!?])\s+", text):
        if _HB_STOP_TOKEN_RE.search(sentence) and not _HB_NEGATED_RE.search(sentence):
            return "PARTIAL", None
    return "DONE", None


def _read_handback_status(path: Path) -> tuple[Optional[HandbackStatus], str]:
    """(status, why-none). The first of the first HANDBACK_STATUS_LINES lines that, stripped of markdown
    (`#`, `*`, `_`, backticks) and whitespace, starts `status:` or `route status:` (any case) is THE line."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[:HANDBACK_STATUS_LINES]
    except FileNotFoundError:
        return None, "no handback file"
    except (OSError, UnicodeDecodeError) as e:
        return None, f"unreadable: {type(e).__name__}: {str(e)[:120]}"
    for raw in lines:
        clean = re.sub(r"[*`]+", "", raw).strip().strip("#_ \t")
        m = _HB_STATUS_LABEL_RE.match(clean)
        if m:
            verdict, letter = _classify_handback_status(clean[m.end():].strip(" \t#_"))
            return HandbackStatus(verdict, letter, raw.strip(), str(path)), ""
    return None, f"no status line in its first {HANDBACK_STATUS_LINES} lines"


def handback_status(path: Path) -> Optional[HandbackStatus]:
    """[ORCH-HANDBACK-STOP-STATUS-1] G-1: the handback's first status line, classified; None ⇒ no file, no
    status line in its first 40 lines, or unreadable (the route keeps today's verdict). Pure: reads one file."""
    return _read_handback_status(Path(path))[0]


def route_handback_path(proj: Path, stem: str) -> Path:
    """The route's handback: `<briefs_subdir>/<stem>.handback.md`; when absent and the stem carries a queue-order
    zero prefix (`0686-…`), the zero-less name (`686-…`) a front-of-queue copy's executor writes, if that exists."""
    d = proj / ACTIVE_REPO_CONFIG.get("briefs_subdir", "briefs")
    exact = d / f"{stem}.handback.md"
    if not exact.exists() and re.match(r"0+\d", stem):
        alt = d / f"{re.sub(r'^0+(?=\d)', '', stem)}.handback.md"
        if alt.exists():
            return alt
    return exact


def route_commit_message(stem: str, n_briefs: int, hb_status: Optional[HandbackStatus]) -> str:
    """[ORCH-STOP-COMMIT-SUBJECT-1] (Kanban 885) — the subject of the orchestrator's own route commit. A route whose
    handback's first status line is a STOP or PARTIAL lands as `stop: …` / `partial: …` naming the handback's label, so
    `git log` on the merge target never reads a stopped route as a fix (route 873, 2026-11-22: `fix: 000000873-build-
    tsc-heap-1 — 1 briefs` landed only the brief and a `## STATUS: STOP (guard)` handback, and a watcher keyed on the
    subject re-fired a route on it). Any other route — no handback, DONE, unreadable — keeps today's subject byte for
    byte. What merges, the verdict and the git note are unchanged."""
    if hb_status is not None and hb_status.is_stop:
        kind = "partial" if hb_status.verdict == "PARTIAL" else "stop"
        return f"{kind}: {stem} — {n_briefs} briefs — handback {hb_status.label}"
    return f"fix: {stem} — {n_briefs} briefs"


def _log_handback_status(path: Path) -> Optional[HandbackStatus]:
    """Read the route's handback once and say what its status line was — one `🛑 handback-status:` line."""
    hs, why = _read_handback_status(path)
    log.info(f"🛑 handback-status: {hs.label if hs else f'none ({why})'} ({path})")
    return hs


# ═══════════════════════════════════════════════════════
# [ORCH-HANDBACK-GUARD-1] A ROUTE THAT SAYS IT IS UNFINISHED DOES NOT MERGE
# ═══════════════════════════════════════════════════════
# The executor sometimes starts a long verification in the background and ends its turn:
# `claude` exits 0 and the route went on to commit, gate and merge a coherent tree missing its
# last step. 27 of 829 fire_toni logs up to route 54 advertise outstanding work; at least 10
# merged. The predicate and its rules live in canon_assert / config/handback-guard.json.
@dataclass(frozen=True)
class HandbackHold:
    """Why a route's merge is withheld before any gate runs."""
    status: Status          # INCOMPLETE (the executor said so) | BLOCKED (the guard could not judge)
    verdict: str            # INCOMPLETE_VERDICT | GateOutcome.BLOCKED_ENV.value
    label: str              # "<rule> at line <n>" | the unjudgeable reason
    error: str              # the Result.error line; for INCOMPLETE it quotes the matched line
    source: str = "HANDBACK GUARD"   # the git-note prefix; "EXECUTOR EXIT" for _executor_exit_hold


def _handback_hold(out_log: str) -> Optional[HandbackHold]:
    """Resolve the rules once and judge the route's fire_toni log once. None ⇒ nothing outstanding
    is advertised and the route goes on to its gates as before. Unjudgeable (rules unresolved,
    log unreadable, no fire_toni header) ⇒ BLOCKED(environment): fail-closed, never INCOMPLETE."""
    rules = load_outstanding_work_rules(HANDBACK_GUARD_CONFIG)
    if rules is None:
        reason = "handback-guard-unconfigured"
    else:
        found = check_handback_invariants(Path(out_log), rules)
        if not found:
            # [ORCH-HANDBACK-SILENT-PASS] P-SAY: a control that passes says so — absence then means "not engaged".
            log.info(f"🛡 handback-guard: CLEAN — no outstanding work advertised ({len(rules)} rules, {out_log})")
            return None
        if found[0].reason == "outstanding-work":
            for v in found:
                log.error(f"⛔ {INCOMPLETE_VERDICT}: {v.rule} at line {v.line_no}: \"{v.line}\"")
            v = found[0]
            log.error(f"🛡 handback-guard: HOLD — {INCOMPLETE_VERDICT}: {v.rule} at line {v.line_no} "
                      f"({len(found)} rule(s) matched, {out_log})")
            return HandbackHold(
                Status.INCOMPLETE, INCOMPLETE_VERDICT, f"{v.rule} at line {v.line_no}",
                f"{INCOMPLETE_VERDICT} — executor output advertises outstanding work: "
                f"{v.rule} at line {v.line_no}: \"{v.line}\"")
        reason = found[0].reason
    log.error(f"⛔ {GateOutcome.BLOCKED_ENV.value} — handback guard: {reason} ({out_log})")
    log.error(f"🛡 handback-guard: BLOCKED — {reason} ({out_log})")
    return HandbackHold(Status.BLOCKED, GateOutcome.BLOCKED_ENV.value, reason,
                        f"{GateOutcome.BLOCKED_ENV.value} — handback guard: {reason}")


# [DEMOTION-WORKTREE-MAIN-DETECT-1] (Kanban 938; AP-GEMMA demotion trigger (628), D-S7CORE61-04; George go by name
# 2026-11-24 12:56 ET, D-S7CORE62-08): an agent worktree that checks out MERGE_TARGET while a route is live makes the
# route's merge impossible (route 628, 2026-11-19). ORCH-MERGE-CHECKOUT-SILENT-1 (802) refuses that merge AFTER the gates;
# this names the holder BEFORE them, so the gates are not spent and the trigger is reported with its cause.
DEMOTION_WORKTREE_MAIN = "DEMOTION-WORKTREE-MAIN"


def _worktree_main_hold(proj: Path) -> Optional[HandbackHold]:
    """None — no checkout but `proj` holds MERGE_TARGET (or none does); else a BLOCKED(environment) hold naming the
    checkout that holds it. Read-only (`git worktree list --porcelain`). [938r] A declared control (C `worktree-main`,
    tests/test_control_verdict_lines.py): one `🛡 worktree-main:` line either way (P-SAY)."""
    holder = _checkout_holding(MERGE_TARGET, proj)
    if holder is None or holder.resolve() == Path(proj).resolve():
        log.info(f"🛡 worktree-main: CLEAN — no other checkout holds {MERGE_TARGET}")
        return None
    reason = (f"{DEMOTION_WORKTREE_MAIN}: {MERGE_TARGET} is checked out at {holder} — an agent worktree holds the merge "
              f"target (AP-GEMMA demotion trigger 628); move it off {MERGE_TARGET} or remove it, then re-fire")
    log.error(f"🛡 worktree-main: HOLD — {GateOutcome.BLOCKED_ENV.value} — {reason}")
    return HandbackHold(Status.BLOCKED, GateOutcome.BLOCKED_ENV.value, reason,
                        f"{GateOutcome.BLOCKED_ENV.value} — {reason}", source="DEMOTION TRIGGER")


# [DEMOTION-STRAY-IN-LIVE-DETECT-1] (Kanban 939; AP-GEMMA demotion trigger (761) PDT-57-3, D-S7CORE61-04; George go by
# name 2026-11-24 12:56 ET, D-S7CORE62-08): an agent's copy or worktree left inside the live checkout is swept into the
# route by `git add -A` and gated as the route's own (761 2026-11-21: a stray `c1a435c7/` copy turned its unit gate red).
# Named BEFORE the sweep: a path the merge target's tree has no top-level entry for, that the brief's ALLOWED FILES do not
# name, untracked in the live checkout — or a linked worktree under it. Measured 2026-11-25: of 210 merged clinical-mp
# routes, 2 added a new top-level entry (`.github`/`.npmrc` in 631, `config` in 718), both named in their ALLOWED FILES.
DEMOTION_STRAY_IN_LIVE = "DEMOTION-STRAY-IN-LIVE"
STRAY_NAMED = 5


def _stray_in_live_hold(proj: Path, batch_file: Path) -> Optional[HandbackHold]:
    """None — nothing stray in `proj` (or it cannot be judged); else a BLOCKED(environment) hold naming the stray paths.
    Read-only (`git ls-tree`, `git status`, `git worktree list`). A declared control (C `stray-in-live`,
    tests/test_control_verdict_lines.py): one `🛡 stray-in-live:` line every main-checkout fire (P-SAY)."""
    briefs = _active_briefs_subdir()
    roots = set((_git_read(f"git ls-tree --name-only {MERGE_TARGET}", proj) or "").split())
    try:
        st = subprocess.run(["git", "-C", str(proj), "--no-optional-locks", "status", "--porcelain",
                             "--untracked-files=normal", "-z"], capture_output=True, text=True, timeout=120)
        fields = st.stdout.split("\0") if st.returncode == 0 and isinstance(st.stdout, str) else None
    except (OSError, subprocess.TimeoutExpired):
        fields = None
    if fields is None or not roots:
        log.warning(f"🛡 stray-in-live: UNKNOWN — not judged: `git status` or {MERGE_TARGET}'s tree could not be read")
        return None
    try:
        text = batch_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    allowed = ""
    for m in _ALLOWED_HEAD_RE.finditer(text):
        end = _SECTION_END_RE.search(text, m.end() + 1)
        allowed += text[m.end(): end.start() if end else len(text)]
    named = {t.strip().removeprefix("./").split("/")[0] for t in re.findall(r"`([^`\n]+)`", allowed)}
    strays = []
    for f in fields:
        # an untracked DIRECTORY at the top level (`?? c1a435c7/`, git's `normal` mode collapses it): a copy's shape.
        # A new root FILE is the route's own work, swept as before.
        if f[:2] != "??" or not f.endswith("/"):
            continue
        p = f[3:]
        top = p.rstrip("/")
        if not top or "/" in top or _under_subdir(p, briefs) or top in roots or top in named:
            continue
        strays.append(p)
    me = Path(proj).resolve()
    for line in (_git_read("git worktree list --porcelain", proj) or "").splitlines():
        if line.startswith("worktree "):
            wt = Path(line[len("worktree "):]).resolve()
            if wt != me and me in wt.parents:
                rel = f"{wt.relative_to(me)}/"
                strays = [s for s in strays if s != rel] + [f"{rel} (a linked worktree)"]
    if not strays:
        log.info(f"🛡 stray-in-live: CLEAN — nothing outside {MERGE_TARGET}'s tree and the brief's ALLOWED FILES "
                 f"in the live checkout")
        return None
    shown = ", ".join(strays[:STRAY_NAMED]) + (f", … +{len(strays) - STRAY_NAMED} more" if len(strays) > STRAY_NAMED else "")
    reason = (f"{DEMOTION_STRAY_IN_LIVE}: {shown} in the live checkout {proj} — not in {MERGE_TARGET}'s tree and not "
              f"named in the brief's ALLOWED FILES (AP-GEMMA demotion trigger 761); move it out of the live checkout, "
              f"then re-fire")
    log.error(f"🛡 stray-in-live: HOLD — {GateOutcome.BLOCKED_ENV.value} — {reason}")
    return HandbackHold(Status.BLOCKED, GateOutcome.BLOCKED_ENV.value, reason,
                        f"{GateOutcome.BLOCKED_ENV.value} — {reason}", source="DEMOTION TRIGGER")


def _executor_exit_hold(ec: int, branch: str, out_log: Optional[str] = None) -> Optional[HandbackHold]:
    """[ORCH-TIMEOUT-HOLD-1] P-MERGE: merged(r) ⇒ ec(r) == 0 ∧ handback(r) CLEAN ∧ gates(r) PASS. None
    ⇒ exit 0, and the handback guard judges next. An executor that did not exit 0 but left work on
    the tree is INCOMPLETE — exit -1 (fire_toni's timeout kill) ⇒ INCOMPLETE(timeout), any other ⇒
    INCOMPLETE(executor-error) — and is held exactly like a handback hold: the work is committed on
    its branch, no gate runs, nothing merges. Salvage stays possible and is an operator act; the
    error names the command that starts it. One `🛡 executor-exit:` line either way (P-SAY).
    [ORCH-EXECUTOR-AUTH-PROBE-1] G-C4: a non-zero exit (not the timeout kill) whose short output in `out_log` is a
    sign-in failure ⇒ INCOMPLETE(executor-auth), the line quoted."""
    if ec == 0:
        log.info("🛡 executor-exit: CLEAN — exit 0")
        return None
    auth_line = None
    if ec != -1 and out_log:
        try:
            lines = Path(out_log).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        rules = [i for i, l in enumerate(lines) if l.strip() == "=" * 60]   # fire_toni's header rule … trailer rule
        if rules:
            body = lines[rules[0] + 1:rules[-1] if len(rules) > 1 else len(lines)]
            auth_line = executor_auth.auth_failure_line("\n".join(body))
    if auth_line:
        verdict = INCOMPLETE_EXECUTOR_AUTH_VERDICT
        error = (f"{verdict} — the executor could not sign in (exit {ec}): \"{auth_line}\". No gate run, nothing "
                 f"merged. {executor_auth.AUTH_FIX} Then re-enqueue the brief; inspect: cd {PROJECT_ROOT} && git log "
                 f"--oneline {MERGE_TARGET}..{branch}")
        log.error(f"⛔ {error}")
        log.error(f"🛡 executor-exit: HOLD — {verdict}: exit {ec} on {branch}")
        return HandbackHold(Status.INCOMPLETE, verdict, f"exit {ec}", error, source="EXECUTOR EXIT")
    verdict = INCOMPLETE_TIMEOUT_VERDICT if ec == -1 else INCOMPLETE_EXECUTOR_ERROR_VERDICT
    why = f"killed at the {TONI_TIMEOUT // 60}m route timeout" if ec == -1 else "the executor did not exit 0"
    error = (f"{verdict} — executor exit {ec} ({why}) with work on the tree; no gate run, nothing "
             f"merged. Salvage is an operator act — inspect: cd {PROJECT_ROOT} && git log --oneline "
             f"{MERGE_TARGET}..{branch}")
    log.error(f"⛔ {error}")
    log.error(f"🛡 executor-exit: HOLD — {verdict}: exit {ec} with work on {branch}")
    return HandbackHold(Status.INCOMPLETE, verdict, f"exit {ec}", error, source="EXECUTOR EXIT")


# ═══════════════════════════════════════════════════════
# [ORCH-REGATE-GATE-ONLY-1] A RE-GATE RUNS THE GATES, NOT THE EXECUTOR (D-S7CORE33-36 fix #3)
# ═══════════════════════════════════════════════════════
# An environment-blocked route was re-gated by firing Toni on a brief that only cherry-picked the preserved commit
# (112r, 115r, 279, 281r, …). A queue file with `## Re-gate of: <route branch> <sha>` now builds no executor command:
# the branch must be at <sha>, and the verdict the route lane recorded on that tip (its `PRE-MERGE GATE:` git note)
# must be BLOCKED(environment) — a leg timeout or an implausible clock is one; FAIL(product), an executor hold
# (timeout, STOP, incomplete) and a refused prefire are not, and a tip with no note was never gated. The route lane
# then cuts the re-gate's branch from MERGE_TARGET, merges <sha> into it as a landing merges, appends a note to the
# route's handback, and from there everything — gates, landing, cache store, notify — is the normal route's.
REGATE_VAR = "ORCH_REGATE_GATES_ONLY"      # `off` ⇒ a `## Re-gate of:` file is refused, not fired
REGATE_REFUSED = "RE-GATE REFUSED"
_REGATE_NOTE_RE = re.compile(r"^PRE-MERGE GATE: (\S+) — (.*)$")
_REGATE_OVERRIDE_RE = re.compile(r"^PRE-MERGE GATE OVERRIDE: (\S+) — by (.+?): (.*)$")   # ORCH-QUEUE-PARK-RED-1 G-3
REGATE: Optional["RegateSpec"] = None      # set by run_batch for the route it runs; read by _run_batch_inner


@dataclass(frozen=True)
class RegateSpec:
    branch: str        # the route branch named by `## Re-gate of:`
    sha: str           # its tip, full
    prior: str         # the recorded verdict line (the git note)


def _regate_check(batch_file: Path) -> tuple:
    """(None, None) — not a re-gate; (RegateSpec, None) — cleared; (None, why) — refused, typed. Read-only."""
    raw = prefire.regate_line(batch_file)
    if raw is None:
        return None, None
    if os.environ.get(REGATE_VAR, "").strip().lower() == "off":
        return None, f"{REGATE_VAR}=off — a `## Re-gate of:` file is refused, not fired"
    named = prefire.parse_regate(batch_file)
    if named is None:
        return None, f"malformed — `## Re-gate of: {raw}` is not `<route branch> <sha>`"
    branch, sha = named
    if IS_META_FIRE:
        return None, ("the meta-fire lane does not re-gate gates-only — its gate verdicts are not recorded on the "
                      "branch tip")
    if branch == f"{BRANCH_PREFIX}-{batch_file.stem}":
        return None, f"the re-gate file's own branch would be {branch}, the route branch itself — rename the file"
    tip = _git_read(f"git rev-parse --verify -q {shlex.quote('refs/heads/' + branch)}", PROJECT_ROOT)
    if not tip:
        return None, f"the route branch {branch} does not exist in {PROJECT_ROOT}"
    want = _git_read(f"git rev-parse --verify -q {shlex.quote(sha + '^{commit}')}", PROJECT_ROOT)
    if want != tip:
        return None, (f"the route branch {branch} moved — its tip is {tip[:7]}, the file names "
                      f"{sha[:7]}{'' if want else ' (not a commit here)'}")
    note = _git_read(f"git notes show {tip}", PROJECT_ROOT).strip().splitlines()
    gate = next((l for l in note if _REGATE_NOTE_RE.match(l)), None)
    if gate is None:
        said = f" (its note: {note[0][:160]!r})" if note else ""
        return None, (f"no recorded gate verdict on {branch}@{tip[:7]}{said} — not BLOCKED(environment), so not "
                      f"re-gated without the executor")
    outcome = _REGATE_NOTE_RE.match(gate).group(1)
    prior = gate[len("PRE-MERGE GATE: "):]
    # [ORCH-QUEUE-PARK-RED-1] G-3: a verdict override is appended (queue_daemon.py override — approver and reason), never
    # written over the gate's line; the newest one decides, and the gate's own verdict is kept beside it.
    over = [m for m in map(_REGATE_OVERRIDE_RE.match, note) if m]
    if over:
        outcome, prior = over[-1].group(1), f"{over[-1].group(0)[len('PRE-MERGE GATE OVERRIDE: '):]} (gate: {prior})"
    # [ORCH-MERGE-HOLD-1] (757): a HELD tip (gates PASS, a `MERGE HOLD:` line) that George or Gemma released (a
    # `MERGE HOLD RELEASE:` line, queue_daemon.py release-hold) is re-gated and, green again, lands; unreleased, refused.
    if outcome == GateOutcome.PASS.value and any(l.startswith(MERGE_HOLD_PREFIX) for l in note):
        released = [l for l in note if l.startswith(MERGE_HOLD_RELEASE_PREFIX)]
        if not released:
            return None, (f"{branch}@{tip[:7]} is {MERGE_HOLD_VERDICT} and not released — "
                          f"queue_daemon.py release-hold first")
        return RegateSpec(branch, tip, f"{prior} ({released[-1]})"), None
    if outcome != GateOutcome.BLOCKED_ENV.value:
        return None, f"the recorded gate verdict on {branch}@{tip[:7]} is {prior} — not BLOCKED(environment)"
    return RegateSpec(branch, tip, prior), None


def _regate_refused(batch_file: Path, why: str) -> Result:
    log.error(f"⛔ {REGATE_REFUSED} — {batch_file.name}: {why}; nothing fired, nothing merged")
    log.info(f"🏁 FINAL STATUS: {Status.FAILED.value} | gate: not run ({REGATE_REFUSED} — {why})")
    now = datetime.now().isoformat()
    return Result(batch_file=batch_file.name, status=Status.FAILED, started=now, finished=now, duration_s=0.0,
                  exit_code=2, briefs=0, error=f"{REGATE_REFUSED} — {why}")


def _regate_route_stem(spec: RegateSpec) -> str:
    """The re-gated route's own stem — its branch less BRANCH_PREFIX — whose handback _regate_bring appends to."""
    return spec.branch[len(BRANCH_PREFIX) + 1:] if spec.branch.startswith(BRANCH_PREFIX + "-") else spec.branch


def _regate_bring(proj: Path, branch_name: Optional[str], batch_file: Path, spec: RegateSpec) -> Optional[str]:
    """On the re-gate's freshly cut branch (from MERGE_TARGET): merge the route's tip as a landing merges, then
    append the orchestrator's note to the route's handback and commit. None ⇒ done; else the typed refusal, with
    the merge aborted and the tree clean."""
    if not branch_name:
        return "no route branch was cut for the re-gate (this lane runs on the current branch)"
    r = subprocess.run(["git", "-C", str(proj), "merge", "--no-edit", spec.sha], capture_output=True, text=True)
    if r.returncode != 0:
        unmerged = _git_read("git diff --name-only --diff-filter=U", proj).split()
        subprocess.run(["git", "-C", str(proj), "merge", "--abort"], capture_output=True)
        return (f"conflict bringing {spec.branch}@{spec.sha[:7]} onto {MERGE_TARGET} "
                f"({', '.join(unmerged) or (r.stderr or r.stdout).strip()[-200:]})")
    briefs = ACTIVE_REPO_CONFIG.get("briefs_subdir", "briefs")
    hb = proj / briefs / f"{_regate_route_stem(spec)}.handback.md"
    hb.parent.mkdir(parents=True, exist_ok=True)
    with hb.open("a") as f:
        f.write(f"\n\n## Re-gate (orchestrator, gates only — ORCH-REGATE-GATE-ONLY-1)\n\n"
                f"- {datetime.now().isoformat(timespec='seconds')}: `{batch_file.stem}` re-ran the pre-merge gates on "
                f"`{spec.branch}` @ `{spec.sha[:12]}`, brought onto {MERGE_TARGET} as a landing merges. No executor "
                f"ran and no product code changed.\n- Prior recorded verdict: {spec.prior}\n")
    subprocess.run(["git", "-C", str(proj), "add", "-A"], capture_output=True)
    c = subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m",
                        f"regate: {batch_file.stem} — gates only for {spec.branch}@{spec.sha[:7]} "
                        f"(ORCH-REGATE-GATE-ONLY-1)"], capture_output=True, text=True)
    if c.returncode != 0:
        return f"the handback note could not be committed: {(c.stderr or c.stdout).strip()[-200:]}"
    return None


# ═══════════════════════════════════════════════════════
# [ORCH-APPLY-PATCH-1] LAND THE VERIFIED PATCH; DO NOT BUILD IT AGAIN (SD-1 trial)
# ═══════════════════════════════════════════════════════
# George 2026-11-16 17:40 SD-1 "approved" (build each change once), conditions 17:52 "Yes". A queue file with
# `## Apply patch: <path> <sha256>` builds no executor command: prefire.apply_patch_problems clears it (the sha256, no
# never-autonomous path, every path in ALLOWED FILES, no ungranted change to a test, a verifier who is not the author
# and wrote none of it), here as well as in prefire so --force cannot skip it; the route lane cuts its branch from
# MERGE_TARGET, `git apply --index` lands that exact patch (no fuzz, no 3-way), the orchestrator writes the handback and
# commits, and from there everything — gates, landing, cache store, notify — is the normal route's. The trial is
# APPLY_TRIAL_CAP routes, counted as distinct (brief stem, patch sha256) pairs in state/apply-patch-trial.jsonl when a
# patch is applied (r2, verifier M-3: a reused stem with a new patch is a new route); the cap is this file's constant,
# so extending it is a route on George's go by name (OPX-3). A `## Re-gate of:` line beside it wins (SD-2's automatic
# re-check of an applied route re-gates the branch as built; the patch is not applied again). r2: the brief's repo must
# be the fire's (M-2); the bytes judged are the bytes applied, through stdin (m-6); only the patch, the handback and
# the brief copy are staged, and nothing else lands (m-5).
APPLY_VAR = "ORCH_APPLY_PATCH"             # `off` ⇒ an `## Apply patch:` file is refused, not fired
APPLY_REFUSED = "APPLY-PATCH REFUSED"
APPLY_TRIAL_CAP = 5                        # SD-1: "the next five small changes off protected areas"
APPLY_TRIAL_LEDGER = "apply-patch-trial.jsonl"   # under ORCH_DIR / "state"
APPLY: Optional["ApplySpec"] = None        # set by run_batch for the route it runs; read by _run_batch_inner


@dataclass(frozen=True)
class ApplySpec:
    patch: Path        # the saved patch named by `## Apply patch:`
    sha: str           # its sha256, as named and as read
    files: tuple       # ((path, kind), …) — prefire.patch_files
    author: str        # `## Patch author:`
    n: int             # this route's number in the trial


def _apply_trial_routes() -> Optional[list]:
    """The (brief stem, patch sha256) pairs the trial has applied, in order, once each; None when the ledger cannot be
    read (fail closed)."""
    ledger = ORCH_DIR / "state" / APPLY_TRIAL_LEDGER
    if not ledger.exists():
        return []
    try:
        routes: list = []
        for line in ledger.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                pair = (row["stem"], str(row.get("sha256", "")).lower())
                if pair not in routes:
                    routes.append(pair)
        return routes
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _applypatch_check(batch_file: Path) -> tuple:
    """(None, None) — not an apply-patch brief; (ApplySpec, None) — cleared; (None, why) — refused, typed. Read-only."""
    raw = prefire.apply_line(batch_file)
    if raw is None:
        return None, None
    if os.environ.get(APPLY_VAR, "").strip().lower() == "off":
        return None, f"{APPLY_VAR}=off — an `## Apply patch:` file is refused, not fired"
    if IS_META_FIRE:
        return None, ("the meta-fire lane does not land a saved patch in the SD-1 trial — its merge is the worktree "
                      "branch's --ff-only")
    named = parse_repo_from_brief(batch_file)          # r2 (M-2): protected paths are judged by the brief's repo
    if named and named != ACTIVE_REPO_NAME:
        return None, (f"the brief names repo {named} and this fire is for {ACTIVE_REPO_NAME} — its protected paths "
                      f"would be judged against the wrong list")
    parsed = prefire.parse_apply(batch_file)
    try:
        data = parsed[0].read_bytes() if parsed else None
    except OSError:
        data = None
    problems = prefire.apply_patch_problems(batch_file, data, project=PROJECT_ROOT,
                                            briefs_subdir=ACTIVE_REPO_CONFIG.get("briefs_subdir", "briefs"))
    if problems:
        return None, "; ".join(x[len(prefire.APPLY_PREFIX):] for x in problems[:3])
    patch, sha = parsed
    files, _ = prefire.patch_files(data.decode("utf-8", errors="replace"))
    routes = _apply_trial_routes()
    if routes is None:
        return None, f"the trial ledger state/{APPLY_TRIAL_LEDGER} cannot be read — the cap cannot be judged (fails closed)"
    if (batch_file.stem, sha) in routes:
        n = routes.index((batch_file.stem, sha)) + 1   # a re-fire of the same patch is the same trial route
    elif len(routes) >= APPLY_TRIAL_CAP:
        return None, (f"the SD-1 trial has had its {APPLY_TRIAL_CAP} routes "
                      f"({', '.join(f'{s}@{h[:7]}' for s, h in routes)}) — George extends it by name (APPLY_TRIAL_CAP)")
    else:
        n = len(routes) + 1
    return ApplySpec(patch, sha, tuple(files), prefire.patch_author(batch_file), n), None


def _applypatch_refused(batch_file: Path, why: str) -> Result:
    log.error(f"⛔ {APPLY_REFUSED} — {batch_file.name}: {why}; nothing fired, nothing merged")
    log.info(f"🏁 FINAL STATUS: {Status.FAILED.value} | gate: not run ({APPLY_REFUSED} — {why})")
    now = datetime.now().isoformat()
    return Result(batch_file=batch_file.name, status=Status.FAILED, started=now, finished=now, duration_s=0.0,
                  exit_code=2, briefs=0, error=f"{APPLY_REFUSED} — {why}")


def _applypatch_bring(proj: Path, branch_name: Optional[str], batch_file: Path, spec: ApplySpec) -> Optional[str]:
    """On the route's freshly cut branch (from MERGE_TARGET): apply the patch exactly, write the handback, commit, and
    count the route in the trial ledger. None ⇒ done; else the typed refusal, with the tree back at the branch base."""
    if not branch_name:
        return "no route branch was cut for the patch (this lane runs on the current branch)"
    try:
        data = spec.patch.read_bytes()
    except OSError as e:
        return f"the patch {spec.patch} cannot be read at the fire ({e.strerror or e})"
    if hashlib.sha256(data).hexdigest() != spec.sha:
        return f"the patch {spec.patch.name} changed after it was cleared — its sha256 is no longer {spec.sha[:12]}…"
    base = _git_read("git rev-parse HEAD", proj)

    def undo(why: str, hb_new: Optional[Path] = None) -> str:
        subprocess.run(["git", "-C", str(proj), "reset", "-q", "--hard", base], capture_output=True)
        if hb_new is not None:
            hb_new.unlink(missing_ok=True)
        return why
    # r2 (m-6): the bytes hashed are the bytes applied — through stdin, never the path read a second time
    r = subprocess.run(["git", "-C", str(proj), "apply", "--index", "--whitespace=nowarn", "-"],
                       input=data, capture_output=True)
    if r.returncode != 0:
        err = (r.stderr or r.stdout or b"").decode("utf-8", errors="replace").strip()[-200:]
        return undo(f"{spec.patch.name} does not apply clean on {MERGE_TARGET}@{base[:7]} "
                    f"({err}) — the author re-bases it and the verifier re-checks it")
    want = {path for path, _ in spec.files}
    briefs = ACTIVE_REPO_CONFIG.get("briefs_subdir", "briefs")
    hb = proj / briefs / f"{batch_file.stem}.handback.md"
    hb_new = None if hb.exists() else hb
    hb.parent.mkdir(parents=True, exist_ok=True)
    with hb.open("a") as f:
        if hb_new is not None:
            f.write(f"## STATUS: DONE\n\n# {batch_file.stem} — handback (orchestrator)\n")
        f.write(f"\n## Apply patch (orchestrator, no executor — ORCH-APPLY-PATCH-1, SD-1 trial route "
                f"{spec.n}/{APPLY_TRIAL_CAP})\n\n"
                f"- {datetime.now().isoformat(timespec='seconds')}: applied `{spec.patch}` sha256 `{spec.sha}` to "
                f"`{branch_name}`, cut from {MERGE_TARGET} @ `{base[:12]}`, with `git apply --index` (no fuzz, no "
                f"3-way). No executor ran; the code is the patch the author's dry run built and the verifier "
                f"checked.\n- Patch author: {spec.author}\n"
                f"- Files ({len(spec.files)}): " + ", ".join(f"`{p}` ({k})" for p, k in spec.files) + "\n")
    # r2 (m-5): stage the handback and the brief copy by name — never `git add -A` — then check what is staged is
    # exactly the cleared paths plus those two: a stray file in the checkout is not swept into the landing.
    extras = {f"{briefs}/{batch_file.stem}.handback.md", f"{briefs}/{batch_file.name}"}
    subprocess.run(["git", "-C", str(proj), "add", "--", *[e for e in sorted(extras) if (proj / e).exists()]],
                   capture_output=True)
    staged = set(_git_read("git diff --cached --name-only --no-renames", proj).split())
    if staged - extras != want - extras or want & extras:      # r3 (n-4): the judge refuses a carried handback first
        return undo(f"the applied paths are not the cleared ones (applied {sorted(staged - extras - want) or '-'}, "
                    f"missing {sorted(want - staged) or '-'}, carried {sorted(want & extras) or '-'})", hb_new)
    c = subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m",
                        f"apply-patch: {batch_file.stem} — {spec.patch.name} sha256 {spec.sha[:12]} "
                        f"(ORCH-APPLY-PATCH-1, SD-1 trial {spec.n}/{APPLY_TRIAL_CAP})"], capture_output=True, text=True)
    if c.returncode != 0:
        return undo(f"the applied patch could not be committed: {(c.stderr or c.stdout).strip()[-200:]}", hb_new)
    try:
        ledger = ORCH_DIR / "state" / APPLY_TRIAL_LEDGER
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"stem": batch_file.stem, "patch": str(spec.patch), "sha256": spec.sha,
                                "repo": ACTIVE_REPO_NAME, "branch": branch_name, "base": base,
                                "at": datetime.now().isoformat(timespec="seconds")}) + "\n")
    except OSError as e:
        return undo(f"the trial ledger could not be written ({e.strerror or e}) — the cap cannot be kept (fails "
                    f"closed)")
    return None


def _executor_auth_check(batch_file: Path) -> Optional[Result]:
    """[ORCH-EXECUTOR-AUTH-PROBE-1] G-C3: one `🛡 executor-auth:` line per fire. None ⇒ fire; a Result ⇒ refused before
    any branch or worktree is cut (exit 2, Status.FAILED, no gate — a prefire refusal's shape, never FAIL(product)).
    The queue daemon's own fresh check (EXECUTOR_AUTH_CHECKED) is not repeated: one live call per fire."""
    if PREFIRE_BYPASS:
        log.warning("🛡 executor-auth: SKIPPED — --force bypasses all safety checks")
        return None
    if executor_auth.probe_off():
        log.warning(f"🛡 executor-auth: OFF — {executor_auth.PROBE_VAR}=off, not checked")
        return None
    checked = executor_auth.checked_by_daemon()
    if checked:
        log.info(f"🛡 executor-auth: CLEAN — checked by the queue daemon at {checked}")
        return None
    timeout = prefire_timeout(batch_file)
    v = executor_auth.probe(within_s=timeout[0] * 60 if timeout else None)
    if v.ok:
        log.info(f"🛡 executor-auth: CLEAN — {v.detail}")
        return None
    fix = executor_auth.fix_for(v.kind)
    log.error(f"🛡 executor-auth: BLOCKED — {v.detail}; not fired. {fix}")
    error = (f"executor-auth: {v.detail} — not fired, no branch cut. {fix}" if v.kind == "auth" else
             f"BLOCKED(environment) — executor check: {v.detail} — not fired, no branch cut. {fix}")
    _now = datetime.now().isoformat()
    return Result(batch_file=batch_file.name, status=Status.FAILED, started=_now, finished=_now, duration_s=0.0,
                  exit_code=2, briefs=0, error=error)


def run_batch(batch_file: Path, worktree: Optional[Path]=None) -> Result:
    # HOOK-1 / D-S7CORE4-02 — assertions checked at the moment of action.
    if not PREFIRE_BYPASS and not prefire.report(batch_file, timeout=prefire_timeout(batch_file)):
        log.error('Pre-fire assertions FAILED - not firing %s' % batch_file.name)
        _now = datetime.now().isoformat()
        return Result(batch_file=batch_file.name, status=Status.FAILED,
                      started=_now, finished=_now, duration_s=0.0,
                      exit_code=2, briefs=0,
                      error='pre-fire assertions failed (A1/A2/A8) — HOOK-1')
    # [ORCH-REGATE-GATE-ONLY-1] a `## Re-gate of:` file: cleared here (gates only) or refused, before anything is cut
    global REGATE
    REGATE, why = _regate_check(batch_file)
    if why:
        return _regate_refused(batch_file, why)
    # [ORCH-APPLY-PATCH-1] an `## Apply patch:` file: cleared here (no executor) or refused, before anything is cut
    global APPLY
    APPLY = None
    if REGATE is None:
        APPLY, why = _applypatch_check(batch_file)
        if why:
            return _applypatch_refused(batch_file, why)
    if REGATE is not None:
        log.info(f"🔁 Re-gate (gates only): {REGATE.branch}@{REGATE.sha[:7]} — prior verdict {REGATE.prior}; no "
                 f"executor runs ({REGATE_VAR}=off refuses such a file)")
        if prefire.apply_line(batch_file) is not None:
            log.info("🩹 the `## Apply patch:` line is not applied again — the re-gate brings the route branch as built")
    elif APPLY is not None:
        log.info(f"🩹 Apply patch (no executor): {APPLY.patch.name} sha256 {APPLY.sha[:12]} — {len(APPLY.files)} "
                 f"file(s); SD-1 trial route {APPLY.n}/{APPLY_TRIAL_CAP}; author {APPLY.author} ({APPLY_VAR}=off "
                 f"refuses such a file)")
    else:
        # [ORCH-EXECUTOR-AUTH-PROBE-1] G-C3: the executor's login, before any branch or worktree is cut
        refused = _executor_auth_check(batch_file)
        if refused is not None:
            return refused
    # [ORCH-PREFIRE-RUNTIME-1] D3: read once per route; _create_route_worktree and _run_unit_baseline use it.
    global ISOLATED_DEPS
    ISOLATED_DEPS = parse_isolated_deps(batch_file)
    log.info("📦 deps: ISOLATED (## Isolated deps: true) — a route worktree and a unit-baseline worktree build "
             "their own dependency trees (L-92)" if ISOLATED_DEPS else
             "📦 deps: linked — a route worktree and a unit-baseline worktree link the main checkout's "
             "dependency trees (UNIT_BASELINE_LINK_PATHS)")
    meta_wt = None
    meta_branch = None
    is_self_mod = IS_META_FIRE and (PROJECT_ROOT.resolve() == ORCH_DIR)

    if IS_META_FIRE and worktree is None:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        meta_wt = Path(f"/tmp/orch-fire-{ts}")
        meta_branch = f"{BRANCH_PREFIX}-{batch_file.stem}"
        stale_err = None
        try:
            if meta_wt.exists():
                subprocess.run(f"cd {PROJECT_ROOT} && git worktree remove {meta_wt} --force",
                    shell=True, capture_output=True)
            # ORCH-STALEBASE-1: never adopt an existing route branch — retire it, cut fresh
            # from the merge target (the self-mod merge is --ff-only and needs that base).
            try:
                retire_stale_branch(PROJECT_ROOT, meta_branch, MERGE_TARGET)
            except Exception as e:
                stale_err = str(e)
            if stale_err is None:
                r = subprocess.run(
                    f"cd {PROJECT_ROOT} && git worktree add {meta_wt} -b {meta_branch} {MERGE_TARGET}",
                    shell=True, capture_output=True, text=True)
                if r.returncode == 0:
                    log.info(f"Meta-fire worktree: {meta_wt} (branch: {meta_branch})")
                    worktree = meta_wt
                    v = check_branch_freshness_invariants(
                        QueueRepo(ACTIVE_REPO_NAME, PROJECT_ROOT, MERGE_TARGET, BRANCH_PREFIX),
                        [batch_file.name])
                    if v:
                        stale_err = str(v[0])
                        cleanup_worktree(meta_wt)
                else:
                    log.error(f"Meta-fire worktree failed: {r.stderr}")
        except Exception as e:
            log.error(f"Meta-fire worktree error: {e}")
        if stale_err is not None:
            return _stale_base_result(batch_file, datetime.now(), 0, stale_err)

    # [ORCH-CONTROL-SCOPE-1] C4: a `worktree_mode: parallel` repo's route runs in its own worktree. One
    # that cannot be made is not fired — never in the main checkout instead.
    route_wt = None
    if WORKTREE_MODE == "parallel" and worktree is None and not IS_META_FIRE:
        route_wt, why = _create_route_worktree(batch_file)
        if route_wt is None:
            log.error(f"⛔ ROUTE WORKTREE — {why} — not firing.")
            _now = datetime.now().isoformat()
            return Result(batch_file=batch_file.name, status=Status.FAILED, started=_now, finished=_now,
                          duration_s=0.0, exit_code=2, briefs=0, error=f"route-worktree: {why}")

    proj = worktree or route_wt or PROJECT_ROOT
    started = datetime.now()
    briefs_preview = parse_batch(batch_file)
    write_running(batch_file, len(briefs_preview))
    _write_running_marker(
        batch_file, ACTIVE_REPO_NAME, PROJECT_ROOT,
        meta_branch or f"{BRANCH_PREFIX}-{batch_file.stem}",
        meta_wt, is_self_mod, route_worktree=route_wt,
    )
    result = None
    try:
        result = _run_batch_inner(batch_file, proj, started, worktree,
                                  **({"route_wt": route_wt} if route_wt is not None else {}))
    finally:
        REGATE = None   # [ORCH-REGATE-GATE-ONLY-1] this route's only: never seen by the next one
        APPLY = None    # [ORCH-APPLY-PATCH-1] likewise
        clear_running()
        # [ORCH-4]: release THIS repo's lock. Another repo's concurrent fire keeps its own.
        _clear_running_marker(ACTIVE_REPO_NAME)
        if meta_wt:
            if is_self_mod and meta_branch:
                # [ORCH-HANDBACK-STOP-STATUS-1] G-3: a STOPPED route merges exactly what `passed` would
                if result is not None and result.exit_code == 0 and result.status in (Status.PASSED, Status.STOPPED):
                    # [ORCH-1] gate verdict was rendered in _run_batch_inner on the worktree checkout
                    merged = _self_mod_auto_merge(ORCH_DIR, meta_branch, gate_outcome=result.gate_outcome,
                                                  batch_file=batch_file)
                    if merged:
                        cleanup_worktree(meta_wt)
                elif result is not None and result.status == Status.INCOMPLETE:
                    # [ORCH-HANDBACK-GUARD-1] no gate ran, so gate_outcome is None: name the verdict here
                    # rather than fall through to the generic "Self-mod fire failed".
                    log.error(
                        f"⛔ Self-mod merge WITHHELD — {result.error}. "
                        f"Branch preserved: {meta_branch}. Worktree preserved: {meta_wt}. "
                        f"Re-fire, or after review: cd {ORCH_DIR} && git merge --ff-only {meta_branch}"
                    )
                elif result is not None and result.gate_outcome not in (None, GateOutcome.PASS.value):
                    log.error(
                        f"⛔ Self-mod merge WITHHELD — {result.gate_outcome}: {result.error}. "
                        f"Branch preserved: {meta_branch}. Worktree preserved: {meta_wt}. "
                        f"After review: cd {ORCH_DIR} && git merge --ff-only {meta_branch}"
                    )
                else:
                    log.warning(
                        f"Self-mod fire failed; branch preserved: {meta_branch}. "
                        f"Inspect {meta_wt} for state."
                    )
            else:
                cleanup_worktree(meta_wt)
        if route_wt is not None:
            _finish_route_worktree(route_wt, result)
    return result

def _run_batch_inner(batch_file: Path, proj: Path, started: datetime, worktree=None,
                     route_wt: Optional[Path] = None) -> Result:
    # [ORCH-CONTROL-SCOPE-1] C4: `route_wt` is set when proj IS a route worktree (run_batch made it). The
    # route lane runs unchanged in it — branch cut, executor, commit, gate — except that it never checks
    # out MERGE_TARGET, and the merge is _land_from_route_worktree.
    if APPLY is not None and worktree is not None:   # [ORCH-APPLY-PATCH-1] r2 (m-9): never the executor's lane
        return _applypatch_refused(batch_file, "an apply-patch route runs only in the route lane (a worktree was "
                                               "handed in) — nothing fired")
    briefs_subdir = ACTIVE_REPO_CONFIG.get("briefs_subdir", "briefs")
    target = proj / briefs_subdir / batch_file.name
    if not batch_file.is_relative_to(proj):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(batch_file.read_bytes())
        log.info(f"Copied brief to {target}")
    briefs = parse_batch(batch_file)

    # A62: resolve timeout from env-var > brief-declared > default
    global TONI_TIMEOUT
    timeout_min, timeout_src = resolve_timeout(batch_file)
    TONI_TIMEOUT = timeout_min * 60
    log.info(f"timeout={timeout_min}min source={timeout_src}")

    # Auto branch creation (D-148) — skip if using worktrees
    # ORCH-STALEBASE-1: an existing route branch is never adopted. It is retired (renamed) and
    # the route branch is cut afresh, explicitly from MERGE_TARGET, then the freshness
    # predicate is asserted BEFORE capture_handoff — a violation does not fire Toni.
    branch_name = None
    if worktree is None:
        branch_name = f"{BRANCH_PREFIX}-{batch_file.stem}"
        stale_err = None
        retired = None
        try:
            retired = retire_stale_branch(proj, branch_name, MERGE_TARGET)
        except Exception as e:
            stale_err = str(e)
        if stale_err is None:
            try:
                r = subprocess.run(
                    f"git checkout -b {branch_name} {MERGE_TARGET}",
                    shell=True, capture_output=True, text=True, cwd=str(proj)
                )
                if r.returncode == 0:
                    tip = _git_read(f"git rev-parse {MERGE_TARGET}", proj)
                    log.info(f"🌿 Branch: {branch_name} (from {MERGE_TARGET} @ {tip[:7]})")
                    v = check_branch_freshness_invariants(
                        QueueRepo(ACTIVE_REPO_NAME, proj, MERGE_TARGET, BRANCH_PREFIX),
                        [batch_file.name])
                    if v:
                        stale_err = str(v[0])
                        subprocess.run(f"git checkout {MERGE_TARGET}", shell=True,
                                       capture_output=True, cwd=str(proj))
                elif retired is not None or route_wt is not None:
                    stale_err = (f"could not cut {branch_name} from {MERGE_TARGET}"
                                 + (f" after retiring {retired}" if retired else f" in the route worktree {proj}")
                                 + f": {r.stderr.strip()}")
                else:
                    log.warning(f"⚠️ Could not create branch: {r.stderr.strip()}. Running on current branch.")
                    branch_name = None
            except Exception as e:
                if retired is not None or route_wt is not None:
                    stale_err = (f"could not cut {branch_name}"
                                 + (f" after retiring {retired}" if retired else f" in the route worktree {proj}")
                                 + f": {e}")
                else:
                    log.warning(f"⚠️ Branch creation failed: {e}. Running on current branch.")
                    branch_name = None
        if stale_err is not None:
            return _stale_base_result(batch_file, started, len(briefs), stale_err)

    mig_before = get_migrations()
    # [ORCH-10] S1: record the route's expected state at the hand-off point — the branch
    # name, its SHA, and the repo's HEAD ref — at the moment control passes to the executor.
    # Meta-fire lane excluded on purpose: S5 is report-only for this route.
    regate = REGATE if worktree is None else None   # [ORCH-REGATE-GATE-ONLY-1]
    applied = APPLY if worktree is None and regate is None else None   # [ORCH-APPLY-PATCH-1]
    if regate is not None or applied is not None:
        why = (_regate_bring(proj, branch_name, batch_file, regate) if regate is not None
               else _applypatch_bring(proj, branch_name, batch_file, applied))
        if why:
            _leave_route_branch(proj, route_wt, detach=True)
            if branch_name:
                subprocess.run(["git", "-C", str(proj), "branch", "-D", branch_name], capture_output=True)
            if not batch_file.is_relative_to(proj) and not _git_read(f"git ls-files -- {shlex.quote(str(target))}",
                                                                     proj):
                target.unlink(missing_ok=True)   # the copy this run made; nothing of the re-gate stays behind
            return _regate_refused(batch_file, why) if regate is not None else _applypatch_refused(batch_file, why)
        handoff, ec, out_log = None, 0, ""     # no executor was handed anything
    else:
        if target.resolve() != batch_file.resolve():   # [ORCH-RELIABILITY-1] F2.1: the route's copy, never the queue's
            gate_prelist(target, proj)
        else:
            log.info(f"📋 Gate pre-list not generated: {target} is the queued brief itself, not a route copy")
        handoff = capture_handoff(proj, branch_name) if worktree is None else None
        ec, out_log = fire_toni(target, proj)
    finished = datetime.now()
    dur = (finished - started).total_seconds()
    # [ORCH-10] S2: re-check all three BEFORE the no-changes decision is made. `has_changes`
    # below is computed from MERGE_TARGET..HEAD, which is meaningless once HEAD has moved —
    # that is precisely how the incident's commit-on-main read as "produced no changes".
    tamper = check_route_integrity(proj, handoff) if handoff is not None else None
    # S6S49 fix: claude-code 2.1.123 returns a NON-ZERO exit even on a fully
    # successful run (thinking-block teardown regression). Trusting ec alone
    # made the orchestrator discard good work (006/007 produced correct,
    # compiling code yet were logged FAILED, leaving edits uncommitted).
    # Real success signal = Toni produced work (commits ahead of target OR
    # staged/unstaged changes in the tree). The post-merge BUILD GATE remains
    # the quality arbiter, so this cannot merge broken code — it only stops a
    # bad exit code from throwing away good code. ec is still recorded.
    # S7-CORE-16 [ORCH-TIMEOUT-HOLD-1]: the work is still never thrown away, but it no longer merges:
    # a non-zero exit with work on the tree is INCOMPLETE (_executor_exit_hold) — committed on its
    # branch, never gated. The meta-fire worktree is a route branch too and is measured the same way.
    if tamper is not None:
        # [ORCH-10] S2: the work-produced signals all read the wrong ref now. Do not compute them.
        _produced_work = False
    elif (worktree is None and branch_name) or (worktree is not None and IS_META_FIRE):
        _staged = subprocess.run("git status --porcelain", shell=True,
            capture_output=True, text=True, cwd=str(proj)).stdout.strip()
        _ahead = subprocess.run(f"git rev-list --count {MERGE_TARGET}..HEAD",
            shell=True, capture_output=True, text=True, cwd=str(proj)).stdout.strip()
        try: _ahead_n = int(_ahead)
        except ValueError: _ahead_n = 0
        _produced_work = bool(_staged) or _ahead_n > 0
    else:
        _produced_work = (ec == 0)
    status = Status.PASSED if (ec == 0 or _produced_work) else Status.FAILED
    # [ORCH-HANDBACK-GUARD-1] T2.1: judge the executor's closing words once, here. A tampered
    # route is not judged — TAMPERED already stops it. A hold keeps `status` PASSED until its
    # lane below has committed the work onto the route branch, then replaces the gate.
    # [ORCH-TIMEOUT-HOLD-1] a non-zero exit is held on the exit code alone: the closing words of an
    # executor that was killed, or that failed, are not asked (the guard is not engaged).
    hold = None
    if tamper is None and status == Status.PASSED and regate is None and applied is None:   # no executor to judge
        hold = (_executor_exit_hold(ec, branch_name or f"{BRANCH_PREFIX}-{batch_file.stem}", out_log)
                or _handback_hold(out_log))
    # [ORCH-HANDBACK-STOP-STATUS-1] G-2: the handback FILE's first status line, read once here; acted on only
    # after the landed invariant below, and only on a `passed`. A re-gate's is the re-gated route's handback.
    hb_status = _log_handback_status(route_handback_path(
        proj, _regate_route_stem(regate) if regate is not None else batch_file.stem))
    if tamper is not None:
        # [ORCH-10] S2: not `passed`, and not `failed(product)` either — the run was handed a
        # repo it no longer recognises, so it has no opinion about the product at all.
        status = Status.TAMPERED
        for line in tamper.log_lines():
            log.error(line)
        try:
            _log_tamper_outcome(SIT_ARCHIVE_DIR, proj, tamper)
        except Exception as e:
            log.warning(f"⚠️  {TAMPER_VERDICT}: could not persist outcome: {e}")
    mig_after = get_migrations()
    new_mig = sorted(mig_after - mig_before)
    if new_mig:
        log.warning(f"⚠️  NEW MIGRATIONS — apply manually:")
        for m in new_mig:
            log.warning(f"  npx supabase db query --linked -f supabase/migrations/{m}")
    pw_ok, pw_cnt = (None, 0)
    # [ORCH-10] S2: a tampered run runs no gate — Playwright included. Its result would
    # describe a tree the route does not own, and a red one would overwrite the verdict.
    if RUN_PLAYWRIGHT and ec == 0 and worktree is None and tamper is None and hold is None:
        pw_ok, pw_cnt = run_playwright()
        if not pw_ok: status = Status.FAILED

    # Auto-commit + merge back to main (D-148)
    no_change_run = False
    gate_outcome: Optional[str] = None   # [ORCH-1] PASS | BLOCKED(environment) | FAIL(product) | None (gate not run)
    gate_error: Optional[str] = None     # [ORCH-1] human verdict line (never a secret value)
    gate_collection: Optional[str] = None  # [ORCH-2] "7 files/18 tests, 6.6s" when the SIT summary parsed
    unit_collection: Optional[str] = None  # [ORCH-3] both sides of the unit baseline when that gate ran
    route_tip: Optional[str] = None      # [ORCH-CONFLICT-1] route branch tip as the merge was attempted
    if tamper is not None:
        # [ORCH-10] S2/S3: no gate, no commit, no merge, no checkout, no branch delete.
        # Detect and report only — the ordinary path below both gates AND moves refs
        # (`git checkout MERGE_TARGET`, `git branch -D`), and a wrong automatic move on a
        # repo somebody else is standing in is worse than a loud stop. AC-O10-04 asserts
        # that every ref is byte-identical after a tampered run.
        gate_error = tamper.label
        log.error(f"⛔ {TAMPER_VERDICT} — no gate run, nothing merged, no ref touched. "
                  f"Branch preserved: {branch_name or '(none)'}.")
    elif branch_name and worktree is None:
        try:
            if status == Status.PASSED:
                # [DEMOTION-STRAY-IN-LIVE-DETECT-1] (939): a stray copy or worktree in the live checkout is named
                # BEFORE the sweep below would commit it as the route's (main-checkout lane only).
                if hold is None and route_wt is None:
                    hold = _stray_in_live_hold(proj, batch_file)
                # Commit all changes on feature branch — not on an applied route: its one commit is made
                if applied is None:   # [ORCH-APPLY-PATCH-1] r2 (m-5): nothing beyond the patch is swept in
                    subprocess.run("git add -A", shell=True, cwd=str(proj), capture_output=True)

                diff_check = subprocess.run(
                    "git diff --cached --quiet",
                    shell=True, capture_output=True, cwd=str(proj)
                )
                # OBS-S6S17-02: Toni (post-OBS-S6S16-01) commits autonomously — staging
                # may be empty even though Toni made commits on the branch. Count commits
                # ahead of merge target, OR-combine with staged-changes check.
                rev_count_proc = subprocess.run(
                    f"git rev-list --count {MERGE_TARGET}..HEAD",
                    shell=True, capture_output=True, text=True, cwd=str(proj)
                )
                toni_commits = (
                    int(rev_count_proc.stdout.strip())
                    if rev_count_proc.returncode == 0 and rev_count_proc.stdout.strip().isdigit()
                    else 0
                )
                has_staged_changes = diff_check.returncode != 0
                has_changes = has_staged_changes or toni_commits > 0
                if toni_commits > 0:
                    log.info(f"📦 Toni made {toni_commits} commit(s) on {branch_name}")

                if has_changes:
                    if has_staged_changes:
                        # [ORCH-STOP-COMMIT-SUBJECT-1] (885): the subject names a STOP / PARTIAL handback; the message
                        # is passed as one argument (a handback's STOP letter is the executor's text, never a shell word).
                        commit_msg = route_commit_message(batch_file.stem, len(briefs), hb_status)
                        r = subprocess.run(
                            ["git", "commit", "-m", commit_msg],
                            capture_output=True, text=True, cwd=str(proj)
                        )
                        if r.returncode == 0:
                            log.info(f"📦 Committed: {commit_msg}")
                        else:
                            log.warning(f"⚠️ Commit failed: {r.stderr.strip()}")
                    else:
                        log.info(f"📦 Skipping orchestrator commit — Toni already committed {toni_commits} commit(s)")

                    # S7-CORE-4 [ORCH-1]: GATE-THEN-MERGE. Gates run HERE, on the route branch
                    # (still checked out at proj), BEFORE `git merge`. Red gate ⇒ no merge,
                    # MERGE_TARGET tip untouched, branch preserved for review.
                    # (2026-09-09: merge-then-gate let a red sit:gate land on main.)
                    # Gate set is per-repo via PRE_MERGE_GATES (clinical-mp: build → SIT, S6S47).
                    # [ORCH-HANDBACK-GUARD-1] T2.3: a held route is committed above (the failed-batch
                    # branch below would check out MERGE_TARGET WITHOUT committing, dragging the work
                    # into the target's checkout), then gets no gate and no merge. Its status is set
                    # after the lanes, from the hold.
                    # [DEMOTION-WORKTREE-MAIN-DETECT-1] (938): the main-checkout lane merges in `proj`; another checkout
                    # holding MERGE_TARGET is named now, before the gates (a route worktree merges by update-ref: not judged).
                    if hold is None and route_wt is None:
                        hold = _worktree_main_hold(proj)
                    verdict = None
                    if hold is None:
                        verdict = run_pre_merge_gates(proj, branch_name)
                        gate_outcome = verdict.outcome.value
                        gate_collection = verdict.collection
                        unit_collection = verdict.unit_collection
                    if verdict is None:
                        subprocess.run(
                            f'git notes add -m "{hold.source}: {hold.verdict} — {hold.label}"',
                            shell=True, capture_output=True, cwd=str(proj)
                        )
                        _leave_route_branch(proj, route_wt)
                        log.error(
                            f"⛔ {hold.verdict} — {MERGE_TARGET} NOT merged, no gate run. Branch preserved: "
                            f"{branch_name}. {hold.error}"
                        )
                    elif verdict.outcome is not GateOutcome.PASS:
                        gate_error = verdict.label
                        subprocess.run(
                            f'git notes add -m "PRE-MERGE GATE: {gate_outcome} — {verdict.gate}: {verdict.signal}"',
                            shell=True, capture_output=True, cwd=str(proj)
                        )
                        status = Status.BLOCKED if verdict.outcome is GateOutcome.BLOCKED_ENV else Status.FAILED
                        _leave_route_branch(proj, route_wt)
                        log.error(
                            f"⛔ {gate_outcome} — {MERGE_TARGET} NOT merged. Branch preserved: {branch_name}. "
                            f"Inspect: cd {proj} && git log --oneline {MERGE_TARGET}..{branch_name} "
                            f"&& git diff {MERGE_TARGET}...{branch_name}"
                        )
                    elif (held := _merge_hold_verdict(proj, branch_name)) is not None:
                        # [ORCH-MERGE-HOLD-1] (757): green, but the diff touches a listed path — held for a human
                        # merge. The gate's own PASS and the hold are appended to the tip's note (never written over),
                        # so a release can re-gate exactly this tip; nothing merged; the branch kept; no pause.
                        for line in (f"PRE-MERGE GATE: {gate_outcome} — {verdict.label}", held):
                            subprocess.run(["git", "notes", "append", "-m", line, "HEAD"], capture_output=True, cwd=str(proj))
                        _leave_route_branch(proj, route_wt)
                        status = Status.HELD
                        gate_error = f"{MERGE_HOLD_VERDICT} — {held}"
                        log.warning(
                            f"⏸ {MERGE_HOLD_VERDICT} — gates {gate_outcome}, {MERGE_TARGET} NOT merged. Branch preserved: "
                            f"{branch_name}. {held}. Release: python3 queue_daemon.py release-hold {ACTIVE_REPO_NAME} "
                            f"{branch_name} --by George|Gemma --reason \"<why>\""
                        )
                    elif route_wt is not None:
                        # [ORCH-CONTROL-SCOPE-1] C4: green gate only, merged FROM the route worktree.
                        route_tip = _git_read("git rev-parse HEAD", proj) or None
                        unlanded = _land_from_route_worktree(proj, branch_name, toni_commits)
                        if unlanded is None:
                            retire_batch_file(batch_file)   # QUEUE-RETIRE-1, as below
                            subprocess.run(f"git branch -d {branch_name}", shell=True, capture_output=True, cwd=str(proj))
                            # [ORCH-BASELINE-REUSE-1] R3: the worktree's detached HEAD is the commit that landed
                            _unit_cache_store_landed(proj, verdict, _git_read("git rev-parse HEAD", proj),
                                                     SIT_ARCHIVE_DIR, route_tip=route_tip)
                        else:
                            status = Status.FAILED
                            gate_error = f"{unlanded}; gate was {gate_outcome}"
                    else:
                        # Merge back to merge target — green gate only
                        # [ORCH-CONFLICT-1] the route branch is still checked out: its tip is the
                        # evidence the landed invariant checks, since a good merge deletes the ref.
                        route_tip = subprocess.run(
                            "git rev-parse HEAD",
                            shell=True, capture_output=True, text=True, cwd=str(proj)
                        ).stdout.strip() or None
                        pre_merge_tip = subprocess.run(
                            f"git rev-parse {MERGE_TARGET}",
                            shell=True, capture_output=True, text=True, cwd=str(proj)
                        ).stdout.strip()
                        # [ORCH-MERGE-CHECKOUT-SILENT-1] (Kanban 802): the checkout's exit is read. Refused (route
                        # 628, 2026-11-19: an authoring worktree held MERGE_TARGET) → the merge never runs — it
                        # would run on the route branch itself, "Already up to date", exit 0 — and the run is
                        # NOT LANDED, naming the checkout that holds MERGE_TARGET; the branch is kept.
                        co = subprocess.run(f"git checkout {MERGE_TARGET}", shell=True, capture_output=True,
                                            text=True, cwd=str(proj))
                        r = (subprocess.run(
                            f"git merge {branch_name} --no-edit",
                            shell=True, capture_output=True, text=True, cwd=str(proj)
                        ) if co.returncode == 0 else None)
                        if r is None:
                            holder = _checkout_holding(MERGE_TARGET, proj)
                            where = f"it is checked out at {holder}" if holder else "no checkout holds it"
                            status = Status.FAILED
                            gate_error = (f"{ROUTE_NOT_LANDED_VERDICT} — could not check out {MERGE_TARGET} to merge "
                                          f"{branch_name} ({where}): {co.stderr.strip()[-300:]}; gate was {gate_outcome}")
                            log.error(f"❌ {gate_error}. {MERGE_TARGET} NOT merged. Branch preserved: {branch_name}.")
                        elif r.returncode == 0:
                            post_merge_tip = subprocess.run(
                                f"git rev-parse {MERGE_TARGET}",
                                shell=True, capture_output=True, text=True, cwd=str(proj)
                            ).stdout.strip()
                            if post_merge_tip == pre_merge_tip and toni_commits > 0:
                                # OBS-S6S17-02: defense-in-depth — main didn't advance despite
                                # Toni having made commits. This is the silent-failure mode.
                                log.error(
                                    f"❌ Merge reported success but {MERGE_TARGET} tip unchanged "
                                    f"({pre_merge_tip[:7]}). Toni had {toni_commits} commit(s) on "
                                    f"{branch_name}. NOT deleting branch — manual recovery needed."
                                )
                                status = Status.FAILED
                                gate_error = (f"{ROUTE_NOT_LANDED_VERDICT} — {MERGE_TARGET} tip unchanged "
                                              f"({pre_merge_tip[:7]}) after merging {branch_name}; gate was {gate_outcome}")
                            else:
                                log.info(f"🔀 Merged {branch_name} → {MERGE_TARGET} ({pre_merge_tip[:7]} → {post_merge_tip[:7]})")
                                # QUEUE-RETIRE-1 / D-S7CORE14-02: retire the originating brief
                                # HERE, as part of the merge's own completion — first thing
                                # after the merge is known good, before the branch is deleted
                                # and long before this process returns to the scheduler. No-op
                                # unless the batch file is sitting in queue/.
                                retire_batch_file(batch_file)
                                # Clean up feature branch
                                subprocess.run(f"git branch -d {branch_name}", shell=True, capture_output=True, cwd=str(proj))
                                # [ORCH-BASELINE-REUSE-1] R3: landed — its branch run may be the next route's baseline
                                _unit_cache_store_landed(proj, verdict, post_merge_tip, SIT_ARCHIVE_DIR,
                                                         route_tip=route_tip)
                        else:
                            # [ORCH-CONFLICT-1] a merge that did not land is never `passed`. Abort it
                            # so MERGE_TARGET is left at its pre-merge tip with a clean tree; keep
                            # the branch (and the brief) for manual resolution.
                            log.error(f"⚠️ Merge conflict on {branch_name} — MANUAL RESOLUTION NEEDED")
                            log.error(f"   {r.stdout.strip()}")
                            log.error(f"   {r.stderr.strip()}")
                            unmerged = subprocess.run(
                                "git diff --name-only --diff-filter=U",
                                shell=True, capture_output=True, text=True, cwd=str(proj)
                            ).stdout.split()
                            a = subprocess.run("git merge --abort", shell=True, capture_output=True,
                                               text=True, cwd=str(proj))
                            if a.returncode != 0:
                                log.error(f"❌ git merge --abort failed on {MERGE_TARGET}: {a.stderr.strip()}")
                            status = Status.FAILED
                            gate_error = (f"{MERGE_CONFLICT_VERDICT} — {branch_name} → {MERGE_TARGET} "
                                          f"({', '.join(unmerged)}); gate was {gate_outcome}")
                else:
                    log.warning(
                        "⚠️ Toni produced no changes — skipping commit "
                        "(usually means idempotent re-fire or halt-and-report)."
                    )
                    no_change_run = True
                    _leave_route_branch(proj, route_wt, detach=True)
                    subprocess.run(f"git branch -D {branch_name}", shell=True, capture_output=True, cwd=str(proj))
                    if hold is not None:
                        # [ORCH-HANDBACK-GUARD-1] nothing to merge, but still not `passed` (set below).
                        log.error(f"⛔ {hold.verdict} — produced no changes and said it had not finished. "
                                  f"{hold.error}")
            else:
                # Failed batch — switch back to merge target, leave branch for inspection
                _leave_route_branch(proj, route_wt)
                log.warning(f"⚠️ Batch failed — branch {branch_name} left for inspection")
        except Exception as e:
            log.warning(f"⚠️ Git automation error: {e}")
            # Ensure we're back on merge target
            _leave_route_branch(proj, route_wt)
    elif worktree is not None and IS_META_FIRE and status == Status.PASSED:
        # S7-CORE-4 [ORCH-1] meta-fire lane: the route branch is the worktree checkout at
        # `proj`. Gate it HERE so the Result carries the verdict BEFORE run_batch decides
        # whether to call _self_mod_auto_merge (--ff-only). Red ⇒ run_batch withholds the merge.
        meta_branch = f"{BRANCH_PREFIX}-{batch_file.stem}"
        if hold is not None:
            # [ORCH-HANDBACK-GUARD-1] T2.4: no gate; run_batch merges only `passed` (set below).
            log.error(f"⛔ {hold.verdict} — no gate run, self-mod merge withheld. "
                      f"Branch preserved: {meta_branch}. {hold.error}")
        else:
            try:
                verdict = run_pre_merge_gates(proj, meta_branch)
            except Exception as e:
                verdict = _classify_gate_failure("build", str(e), proj, -1)
                log.error(f"⛔ Pre-merge gate raised on {meta_branch}: {e} → {verdict.label}")
            gate_outcome = verdict.outcome.value
            gate_collection = verdict.collection
            unit_collection = verdict.unit_collection
            if verdict.outcome is not GateOutcome.PASS:
                gate_error = verdict.label
                status = Status.BLOCKED if verdict.outcome is GateOutcome.BLOCKED_ENV else Status.FAILED

    if hold is not None and status == Status.PASSED:
        # [ORCH-HANDBACK-GUARD-1] every lane above, and any it does not name (no route branch, a
        # parallel worktree, a git automation error): a held route is never reported `passed`.
        # BLOCKED(environment) is a GateOutcome and fills the gate field; INCOMPLETE is not.
        status, gate_error = hold.status, hold.error
        if hold.status is Status.BLOCKED:
            gate_outcome = hold.verdict

    # [ORCH-CONFLICT-1] the landed invariant: a route-lane `passed` that produced changes has its
    # tip on MERGE_TARGET and leaves the repo not mid-merge. Acted on, not just logged — this
    # guards the one line every downstream claim is built on.
    if (tamper is None and branch_name and worktree is None and status is Status.PASSED
            and not no_change_run and route_tip is not None):
        unlanded = check_route_landed_invariants(
            QueueRepo(ACTIVE_REPO_NAME, proj, MERGE_TARGET, BRANCH_PREFIX), batch_file.name, route_tip)
        for v in unlanded:
            log.error(f"⛔ ORCH-CONFLICT-1 invariant: {v}")
        if unlanded:
            status = Status.FAILED
            gate_error = f"ORCH-CONFLICT-1 invariant — {unlanded[0]}; gate was {gate_outcome}"

    # [ORCH-HANDBACK-STOP-STATUS-1] G-2: after every lane has merged (or not) and the landed invariant is judged —
    # so a STOPPED route merged exactly what `passed` would have. Only a `passed` is demoted; a red stays red.
    stop_error, stop_tag = None, ""
    if status is Status.PASSED and hb_status is not None and hb_status.is_stop:
        status, stop_tag = Status.STOPPED, f" | handback: {hb_status.label}"
        stop_error = f"handback STATUS: {hb_status.label} — \"{hb_status.line[:160]}\""

    # [ORCH-10] AC-O10-05: `tampered` in the status field and `TAMPERED` in the gate field —
    # distinct from `passed` and from `FAIL(product)`, and greppable either way.
    incomplete = hold.label if hold is not None and status == Status.INCOMPLETE else None
    log.info(f"🏁 FINAL STATUS: {status.value} | gate: "
             f"{_gate_status_label(gate_error, gate_outcome, gate_collection, unit_collection, tamper and tamper.label, incomplete, hold.verdict if hold else INCOMPLETE_VERDICT)}"
             f"{stop_tag}")
    # [ORCH-LEDGER-CHAIN-1] (623): the route's gate verdict, hold and merge, after every lane and the landed invariant —
    # so `merge` is written only for a route lane whose tip is on MERGE_TARGET (the invariant demotes one that is not).
    # The meta lane's merge is written where it happens, in run_batch (_self_mod_auto_merge).
    lane = "route" if worktree is None else ("meta" if IS_META_FIRE else "parallel")
    merged = (lane == "route" and tamper is None and bool(branch_name) and status in (Status.PASSED, Status.STOPPED)
              and not no_change_run and route_tip is not None)
    _ledger_route_outcome(
        batch_file.name, branch_name, lane, status,
        gate_outcome if not (hold is not None and gate_outcome == hold.verdict) else None,
        stop_error or gate_error,
        hold.verdict if hold is not None else (MERGE_HOLD_VERDICT if status is Status.HELD else None),
        merged, route_tip, _git_read(f"git rev-parse {MERGE_TARGET}", proj) if merged else None)
    result = Result(batch_file=batch_file.name, status=status,
        started=started.isoformat(), finished=finished.isoformat(),
        duration_s=dur, exit_code=ec, briefs=len(briefs),
        playwright_ok=pw_ok, pw_tests=pw_cnt,
        new_migrations=new_mig, log_file=out_log,
        worktree=str(worktree) if worktree else None,
        no_changes=no_change_run, gate_outcome=gate_outcome, gate_collection=gate_collection,
        unit_collection=unit_collection, error=stop_error or gate_error,
        tampered=(tamper.label if tamper is not None else None))  # [ORCH-10]
    notify(result)
    rate_limiter.record(batch_file.name, len(briefs), dur, status.value)

    # Dependency cascade: check if this completion unblocks anything
    if status == Status.PASSED:
        unblocked = find_unblocked()
        if unblocked:
            log.info(f"🔓 {len(unblocked)} batch(es) unblocked by {batch_file.name}")

    return result

# ═══════════════════════════════════════════════════════
# QUEUE (SEQUENTIAL)
# ═══════════════════════════════════════════════════════
def _record_result(state: dict, r: Result) -> None:
    """[ORCH-HANDBACK-STOP-STATUS-1] G-5: state.json's list for one result — completed / stopped / failed."""
    key = {Status.PASSED: "completed", Status.STOPPED: "stopped", Status.HELD: "held"}.get(r.status, "failed")   # [ORCH-MERGE-HOLD-1]
    state.setdefault(key, []).append(asdict(r))


def _exit_code_of(results: list) -> int:
    """0 — every result passed; EXIT_STOPPED — every one passed or stopped, at least one stopped; EXIT_HELD — every one
    passed, stopped or held, at least one held ([ORCH-MERGE-HOLD-1]: a hold outranks a stop — nothing of it merged);
    else 1."""
    if all(r.status == Status.PASSED for r in results):
        return 0
    if all(r.status in (Status.PASSED, Status.STOPPED, Status.HELD) for r in results) and any(
            r.status == Status.HELD for r in results):
        return EXIT_HELD
    if all(r.status in (Status.PASSED, Status.STOPPED) for r in results):
        return EXIT_STOPPED
    return 1


def _stopped_tag(results: list) -> str:
    """`, N stopped` for the QUEUE DONE / PARALLEL DONE line — empty when none stopped (today's line)."""
    n = sum(1 for r in results if r.status == Status.STOPPED)
    return f", {n} stopped" if n else ""


def run_queue(files: list[Path], force: bool = False, skip_deps: bool = False):
    state = load_state(); results = []
    log.info(f"\n{'═'*60}\nQUEUE: {len(files)} batches\n{'═'*60}")
    for i, bf in enumerate(files):
        log.info(f"\n{'─'*60}\nBATCH {i+1}/{len(files)}: {bf.name}\n{'─'*60}")
        # Dependency check
        if not skip_deps:
            all_met, met, unmet = check_batch_deps(bf, state)
            if not all_met:
                log.warning(f"⏭️  Skipping {bf.name} — unmet deps: {unmet}")
                continue
        # Rate check
        briefs = parse_batch(bf)
        if not rate_check(len(briefs), force):
            log.error(f"⛔ Queue HALTED at batch {i+1} — rate limit exceeded")
            break
        r = run_batch(bf); results.append(r)
        _record_result(state, r)
        save_state(state)
        # [ORCH-10] TAMPERED halts too: the working directory is not the one the route was
        # handed, so firing the next batch in it would compound the damage, not survive it.
        # [ORCH-HANDBACK-STOP-STATUS-1] G-5: STOPPED halts like INCOMPLETE (the daemon does not pause — OPEN (d)).
        if r.status in (Status.FAILED, Status.BLOCKED, Status.TAMPERED, Status.INCOMPLETE, Status.STOPPED):
            rem = len(files)-i-1
            why = r.status.value if r.status is Status.STOPPED else (r.gate_outcome or r.status.value)
            if rem: log.error(f"⛔ Queue HALTED ({why}) — {rem} batches skipped")
            break
        if i < len(files)-1:
            log.info(f"Cooldown {TONI_COOLDOWN}s..."); time.sleep(TONI_COOLDOWN)
    p = sum(1 for r in results if r.status==Status.PASSED)
    nc = sum(1 for r in results if r.no_changes)
    t = sum(r.duration_s for r in results)
    b = sum(r.briefs for r in results)
    nc_tag = f" ({nc} no changes)" if nc else ""
    nc_tag += _stopped_tag(results)
    log.info(f"\n{'═'*60}\nQUEUE DONE: {p}/{len(results)} passed{nc_tag} | {b} briefs | {t:.0f}s\n{'═'*60}")
    return results

# ═══════════════════════════════════════════════════════
# PARALLEL
# ═══════════════════════════════════════════════════════
def run_parallel(files: list[Path], force: bool = False):
    if len(files) > MAX_PARALLEL:
        log.error(f"Max {MAX_PARALLEL} workers"); return
    total_briefs = 0
    for f in files:
        total_briefs += len(parse_batch(f))
    if not rate_check(total_briefs, force):
        return
    log.info(f"\n{'═'*60}\nPARALLEL: {len(files)} batches\n{'═'*60}")
    wts = []
    for i, bf in enumerate(files):
        wt = create_worktree(bf.stem, i+1)
        if not wt:
            for w in wts: cleanup_worktree(w)
            return
        wts.append(wt)
    results = []
    with ThreadPoolExecutor(max_workers=len(files)) as ex:
        futs = {ex.submit(run_batch, bf, wt): (bf, wt) for bf, wt in zip(files, wts)}
        for f in as_completed(futs):
            bf, wt = futs[f]
            try:
                r = f.result(); results.append((r, wt))
            except Exception as e:
                log.error(f"Worker crash: {bf.name} — {e}")
    # [ORCH-CONTROL-SCOPE-1] C5 / ORCH-PARALLEL-GATE-1: this lane merged with no pre-merge gate. Every
    # branch is now gated in its own worktree BEFORE any merge — PASS merges; anything else is preserved.
    branches = {r.batch_file: f"{BRANCH_PREFIX}-{Path(r.batch_file).stem}-w{wts.index(wt)+1}" for r, wt in results}
    log.info("\nGating each branch before any merge...")
    green = {r.batch_file for r, wt in sorted(results, key=lambda x: x[0].batch_file)
             if r.status in (Status.PASSED, Status.STOPPED)   # [ORCH-HANDBACK-STOP-STATUS-1] G-3
             and _gate_parallel_branch(wt, branches[r.batch_file]).outcome is GateOutcome.PASS}
    log.info("\nMerging sequentially...")
    for r, wt in sorted(results, key=lambda x: x[0].batch_file):
        if r.status in (Status.PASSED, Status.STOPPED) and r.batch_file in green:
            br = branches[r.batch_file]
            if merge_branch(br) and RUN_PLAYWRIGHT:
                ok, _ = run_playwright()
                if not ok: log.error("PW failed post-merge — stopping"); break
        cleanup_worktree(wt)
    p = sum(1 for r,_ in results if r.status==Status.PASSED)
    nc = sum(1 for r,_ in results if r.no_changes)
    nc_tag = f" ({nc} no changes)" if nc else ""
    nc_tag += _stopped_tag([r for r, _ in results])
    log.info(f"\nPARALLEL DONE: {p}/{len(results)} passed{nc_tag}")

# ═══════════════════════════════════════════════════════
# WATCHER
# ═══════════════════════════════════════════════════════
def watch():
    BRIEFS_DIR.mkdir(parents=True, exist_ok=True)
    state = load_state()
    log.info(f"\n{'═'*60}\nWATCHER: {BRIEFS_DIR}\n⚠️  AUTO-FIRE DISABLED (D-184) — approval required\nDependency cascade: ON\nCtrl+C to stop\n{'═'*60}\n")
    try:
        while True:
            for f in sorted(BRIEFS_DIR.glob("*.md")):
                h = fhash(f)
                if h not in state.get("watched", {}):
                    log.info(f"📄 New brief: {f.name}")
                    state.setdefault("watched", {})[h] = {"file": f.name, "at": datetime.now().isoformat()}
                    save_state(state)

                    # Check dependencies first
                    all_met, met, unmet = check_batch_deps(f, state)
                    if not all_met:
                        log.info(f"🔒 {f.name} blocked — unmet deps: {unmet}")
                        continue

                    # Approval gate
                    briefs = parse_batch(f)
                    if approval_gate(f, briefs, approve=False, force=False):
                        r = run_batch(f)
                        _record_result(state, r)
                        save_state(state)

                        # Re-check blocked batches for cascade
                        if r.status == Status.PASSED:
                            unblocked = find_unblocked(state)
                            for ub in unblocked:
                                log.info(f"🔓 Cascade: {ub.name} now eligible")
                    else:
                        log.info(f"⏭️  Skipped {f.name} — not approved")
                    log.info("Resuming watch...\n")
            time.sleep(5)
    except KeyboardInterrupt:
        log.info("\nWatcher stopped.")

# ═══════════════════════════════════════════════════════
# STATUS
# ═══════════════════════════════════════════════════════
def show_status():
    s = load_state()
    print(f"\n{'═'*60}\nSPECTRICOM ORCHESTRATOR v3.1 STATUS\n{'═'*60}")

    # [ORCH-4] AC-O4-03: `status` reads the per-repo locks now, and falls back to the legacy
    # state/running.json when there are none — so a marker written by the pre-[ORCH-4] code,
    # or by a still-running old process, is still shown rather than silently dropped.
    markers = sorted((ORCH_DIR / "state").glob(_RUNNING_MARKER_GLOB))
    if not markers and _legacy_running_marker().exists():
        markers = [_legacy_running_marker()]
    if not markers:
        print(f"\n  No active fire.")
    for marker in markers:
        try:
            data = json.loads(marker.read_text())
            pid = data.get("pid", 0)
            pid_alive = _pid_alive(pid) is not False

            if pid_alive:
                started_str = data.get("started_at", "?")
                elapsed = ""
                try:
                    start_dt = datetime.fromisoformat(started_str)
                    elapsed_s = (datetime.now().astimezone() - start_dt).total_seconds()
                    elapsed = f" ({int(elapsed_s // 60)}m {int(elapsed_s % 60)}s elapsed)"
                except Exception:
                    pass
                print(f"\n  🔥 ACTIVE FIRE:")
                print(f"    PID:      {pid}")
                print(f"    Batch:    {data.get('batch_id', '?')}")
                print(f"    Repo:     {data.get('repo', '?')}")
                print(f"    Branch:   {data.get('branch', '?')}")
                print(f"    Started:  {started_str}{elapsed}")
                if data.get("meta_fire_worktree"):
                    print(f"    Worktree: {data['meta_fire_worktree']}")
            else:
                print(f"\n  ⚠️  Stale {marker.name} from {data.get('started_at', '?')} "
                      f"(pid {pid} no longer alive)")
                print(f"    Cleaning up stale marker...")
                marker.unlink(missing_ok=True)
        except (json.JSONDecodeError, IOError):
            print(f"\n  ⚠️  Corrupt {marker.name} — cleaning up")
            marker.unlink(missing_ok=True)
    if markers:
        _refresh_legacy_running_mirror()

    print(f"  Project:    {PROJECT_ROOT}")
    c, f = s.get("completed",[]), s.get("failed",[])
    print(f"\n  Completed: {len(c)}")
    for x in c[-5:]: print(f"    ✅ {x['batch_file']} — {x.get('duration_s',0):.0f}s, {x.get('briefs','?')} briefs")
    if f:
        print(f"\n  Failed: {len(f)}")
        for x in f[-5:]: print(f"    ❌ {x['batch_file']}")
    if BRIEFS_DIR.exists():
        done = {x["batch_file"] for x in c} | {x["batch_file"] for x in f}
        pend = [b for b in BRIEFS_DIR.glob("*.md") if b.name not in done]
        if pend:
            print(f"\n  Pending: {len(pend)}")
            for p in pend:
                deps = parse_batch_deps(p)
                dep_str = f" ← deps: {deps}" if deps else ""
                all_met, _, unmet = check_batch_deps(p, s)
                status = "🔒 BLOCKED" if deps and not all_met else "📋 READY"
                print(f"    {status} {p.name}{dep_str}")

    # Rate + Slack status
    rate_limiter.show()
    if HAS_SLACK:
        url = slack_notify.load_webhook()
        print(f"\n  Slack: {'✅ configured' if url else '❌ not configured'}")
    else:
        print(f"\n  Slack: — (slack_notify.py not found)")

    print(f"\n  Logs: {LOG_DIR}\n{'═'*60}\n")

def show_deps(filepath: Path):
    """Show dependency status for a batch file."""
    deps = parse_batch_deps(filepath)
    if not deps:
        print(f"  {filepath.name}: no dependencies declared")
        return
    all_met, met, unmet = check_batch_deps(filepath)
    print(f"\n  {filepath.name} dependencies:")
    for d in deps:
        status = "✅" if d in met else "❌"
        print(f"    {status} {d}")
    print(f"\n  Status: {'🟢 ALL MET — ready to run' if all_met else '🔒 BLOCKED — ' + str(len(unmet)) + ' unmet'}")


# ═══════════════════════════════════════════════════════
# BRANCH SWEEP (B3)
# ═══════════════════════════════════════════════════════
def _get_current_branch(repo_path: Path) -> str:
    """Get currently checked-out branch name."""
    r = subprocess.run(
        "git rev-parse --abbrev-ref HEAD",
        shell=True, capture_output=True, text=True, cwd=str(repo_path),
    )
    return r.stdout.strip() if r.returncode == 0 else ""


def _is_branch_merged(repo_path: Path, branch: str, target: str = "main") -> bool:
    """Check if branch is an ancestor of target (i.e., fully merged)."""
    r = subprocess.run(
        f"git merge-base --is-ancestor {branch} {target}",
        shell=True, capture_output=True, cwd=str(repo_path),
    )
    return r.returncode == 0


def retire_stale_branch(proj: Path, branch_name: str, merge_target: str) -> Optional[str]:
    """If refs/heads/<branch_name> exists, rename it to
    <branch_name>--stale-<YYYYmmdd-HHMMSS> (git branch -m) and return the new name.
    Returns None when the branch does not exist (nothing to retire).
    Raises RuntimeError when the branch exists and the rename fails — the caller must
    NOT fall through to running on the stale branch.

    ORCH-STALEBASE-1. Rename, never delete: the previous attempt's commits are evidence a
    human may want. A second retirement inside the same second gets a `-2`, `-3`, … suffix
    rather than failing. A brief stem never contains `--stale-`, so a retired name is never
    `QueueRepo.branch_for(any brief)` and stays out of check_branch_freshness_invariants.
    """
    if not _git_read(f"git rev-parse --verify --quiet refs/heads/{branch_name}", proj):
        return None
    behind = _git_read(f"git rev-list --count {branch_name}..{merge_target}", proj)
    base = f"{branch_name}--stale-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    new_name, n = base, 2
    while _git_read(f"git rev-parse --verify --quiet refs/heads/{new_name}", proj):
        new_name, n = f"{base}-{n}", n + 1
    r = subprocess.run(f"git branch -m {branch_name} {new_name}",
                       shell=True, capture_output=True, text=True, cwd=str(proj))
    if r.returncode != 0:
        raise RuntimeError(f"could not retire {branch_name} → {new_name}: {r.stderr.strip()}")
    where = f"at {merge_target} tip" if behind == "0" else f"was {behind or '?'} behind {merge_target}"
    log.info(f"♻️  Retired stale branch {branch_name} → {new_name} ({where})")
    return new_name


def _stale_base_result(batch_file: Path, started: datetime, briefs: int, err: str) -> Result:
    """ORCH-STALEBASE-1: the route was not fired — its branch could not be made fresh."""
    log.error(f"⛔ STALE-BASE — {err} — not firing.")
    now = datetime.now()
    return Result(batch_file=batch_file.name, status=Status.FAILED,
                  started=started.isoformat(), finished=now.isoformat(),
                  duration_s=(now - started).total_seconds(),
                  exit_code=2, briefs=briefs, error=f"stale-base: {err}")


def list_branches(repo_path: Path, pattern: str = "orch-*") -> list:
    """List branches matching pattern with merge status. Returns list of tuples."""
    r = subprocess.run(
        f"git for-each-ref 'refs/heads/{pattern}' "
        f"--format='%(refname:short) %(committerdate:iso-strict) %(subject)'",
        shell=True, capture_output=True, text=True, cwd=str(repo_path),
    )
    if r.returncode != 0:
        print(f"Error listing branches: {r.stderr}")
        return []

    branches = []
    for line in r.stdout.strip().split("\n"):
        if not line.strip():
            continue
        parts = line.split(" ", 2)
        if len(parts) < 2:
            continue
        name = parts[0]
        date = parts[1] if len(parts) > 1 else "?"
        subject = parts[2] if len(parts) > 2 else ""
        merged = _is_branch_merged(repo_path, name)
        branches.append((name, date, subject, merged))

    branches.sort(key=lambda x: x[1], reverse=True)

    if not branches:
        print(f"No branches matching '{pattern}' found.")
        return branches

    print(f"\n{'═'*80}")
    print(f"BRANCHES matching '{pattern}' in {repo_path}")
    print(f"{'═'*80}")
    for name, date, subject, merged in branches:
        status = "✅ merged" if merged else "❌ unmerged"
        print(f"  {status}  {name}  {date[:19]}  {subject[:50]}")
    print(f"{'═'*80}")
    merged_count = sum(1 for _, _, _, m in branches if m)
    unmerged_count = sum(1 for _, _, _, m in branches if not m)
    print(f"  Total: {len(branches)} ({merged_count} merged, {unmerged_count} unmerged)")

    return branches


def clean_branches(repo_path: Path, pattern: str = "orch-*", force: bool = False):
    """Delete branches matching pattern. Only merged by default; --force for unmerged."""
    current = _get_current_branch(repo_path)
    branches = list_branches(repo_path, pattern)

    if not branches:
        return

    deleted = 0
    skipped = 0
    for name, date, subject, merged in branches:
        if name in PROTECTED_BRANCHES:
            print(f"  ⛔ Protected: {name} — skipping")
            skipped += 1
            continue
        if name == current:
            print(f"  ⛔ Current HEAD: {name} — skipping")
            skipped += 1
            continue

        if merged:
            r = subprocess.run(
                f"git branch -d {name}",
                shell=True, capture_output=True, text=True, cwd=str(repo_path),
            )
            if r.returncode == 0:
                print(f"  🗑️  Deleted (merged): {name}")
                deleted += 1
            else:
                print(f"  ⚠️  Failed to delete {name}: {r.stderr.strip()}")
        elif force:
            r = subprocess.run(
                f"git branch -D {name}",
                shell=True, capture_output=True, text=True, cwd=str(repo_path),
            )
            if r.returncode == 0:
                print(f"  🗑️  Deleted (force): {name}")
                deleted += 1
            else:
                print(f"  ⚠️  Failed to delete {name}: {r.stderr.strip()}")
        else:
            print(f"  ⏭️  Skipping unmerged: {name} (use --force to delete)")
            skipped += 1

    print(f"\n  Summary: {deleted} deleted, {skipped} skipped")


# ═══════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════
def resolve(p: str) -> Path:
    for candidate in [Path(p), BRIEFS_DIR/Path(p).name, PROJECT_ROOT/p]:
        if candidate.exists(): return candidate.resolve()
    raise FileNotFoundError(f"Brief not found: {p}")

EXECUTOR_CMDS = ("run", "queue", "parallel", "watch")   # the subcommands that fire an executor
# [ORCH-YORSIE-SAFETY-1] the subcommands that act on ONE repo's tree. Each is named its repo — --repo, or
# the brief's own header — or refused: there is no default to fall back to. The rest (deps, sit:report,
# flaky, handback-scan) read orchestrator state only and run without one.
# [ORCH-GATE-COST-1] D4: `full-gate` runs one repo's suites — named with --repo, or refused.
REPO_CMDS = EXECUTOR_CMDS + ("status", "branches", "full-gate", "preflight", "named-tests")


def _named_repo(a) -> tuple[str, Optional[str]]:
    """[ORCH-YORSIE-SAFETY-1] (repo, None): --repo, else the one repo every brief argument names.
    ("", why) when none is named or the briefs disagree — never a default."""
    if getattr(a, "repo", ""):
        return a.repo, None
    one = getattr(a, "batch_file", None)
    batches = [one] if one else list(getattr(a, "batch_files", None) or [])
    if not batches:
        return "", f"{a.cmd}: no repo named — pass --repo <name> (config/repos.yaml); there is no default repo"
    named, unnamed = set(), []
    for b in batches:
        try:
            n = parse_repo_from_brief(resolve(b))
        except FileNotFoundError:
            n, b = None, f"{b} (not found)"
        if n:
            named.add(n)
        else:
            unnamed.append(b)
    if unnamed:
        return "", (f"no repo named for {', '.join(unnamed)} — pass --repo <name>, or name it in the brief "
                    f"(`#!queue repo=…` or `## Repo:`); there is no default repo")
    if len(named) > 1:
        return "", (f"the briefs name different repos ({', '.join(sorted(named))}) — one invocation runs "
                    f"one repo; pass --repo, or fire them apart")
    return named.pop(), None


def main():
    ap = argparse.ArgumentParser(description="Spectricom Orchestrator v3.1")
    sp = ap.add_subparsers(dest="cmd")
    stp = sp.add_parser("status")
    stp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")
    wp = sp.add_parser("watch")
    wp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")

    rp = sp.add_parser("run")
    rp.add_argument("batch_file")
    rp.add_argument("--approve", action="store_true", help="Pre-approve execution")
    rp.add_argument("--force", action="store_true", help="Skip ALL safety checks")
    rp.add_argument("--skip-deps", action="store_true", help="Ignore dependency check")
    rp.add_argument("--skip-sit", action="store_true", help="Skip post-merge SIT smoke test")
    rp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")
    rp.add_argument("--model", default="", help=f"Executor model (default: env TONI_MODEL or {DEFAULT_EXECUTOR_MODEL})")
    rp.add_argument("--effort", default="", help=f"Executor effort (default: env TONI_EFFORT or {DEFAULT_EXECUTOR_EFFORT})")

    qp = sp.add_parser("queue")
    qp.add_argument("batch_files", nargs="+")
    qp.add_argument("--approve", action="store_true", required=True)
    qp.add_argument("--force", action="store_true")
    qp.add_argument("--skip-deps", action="store_true")
    qp.add_argument("--skip-sit", action="store_true", help="Skip post-merge SIT smoke test")
    qp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")
    qp.add_argument("--model", default="", help=f"Executor model (default: env TONI_MODEL or {DEFAULT_EXECUTOR_MODEL})")
    qp.add_argument("--effort", default="", help=f"Executor effort (default: env TONI_EFFORT or {DEFAULT_EXECUTOR_EFFORT})")

    pp = sp.add_parser("parallel")
    pp.add_argument("batch_files", nargs="+")
    pp.add_argument("--approve", action="store_true", required=True)
    pp.add_argument("--force", action="store_true")
    pp.add_argument("--skip-sit", action="store_true", help="Skip post-merge SIT smoke test")
    pp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")
    pp.add_argument("--model", default="", help=f"Executor model (default: env TONI_MODEL or {DEFAULT_EXECUTOR_MODEL})")
    pp.add_argument("--effort", default="", help=f"Executor effort (default: env TONI_EFFORT or {DEFAULT_EXECUTOR_EFFORT})")

    dp = sp.add_parser("deps")
    dp.add_argument("batch_file")
    dp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")

    sit_rp = sp.add_parser("sit:report")
    sit_rp.add_argument("--since", default=None, help="ISO date to filter from (e.g. 2026-05-01)")
    sit_rp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")

    bp = sp.add_parser("branches")
    bp.add_argument("action", choices=["list", "clean"])
    bp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml)")
    bp.add_argument("--pattern", default="orch-*", help="Branch glob pattern (default: orch-*)")
    bp.add_argument("--force", action="store_true", help="Delete unmerged branches too")

    fkp = sp.add_parser("flaky", help="Report the accumulated flaky-file tail (read-only)")
    fkp.add_argument("--repo", default="", help="Narrow the report to one repo (from config/repos.yaml)")

    hsp = sp.add_parser("handback-scan",
                        help="Check fire_toni logs for executor output that advertises outstanding work (read-only)")
    hsp.add_argument("paths", nargs="*", help="toni-*.log files or directories (default: every repo's log dir)")
    hsp.add_argument("--until", default=None, help="Only logs whose filename timestamp is <= YYYYMMDD-HHMMSS")

    # [ORCH-LANE-1] O3: no --repo — the brief names its repo, and nothing here acts on a tree.
    vp = sp.add_parser("verify", help="One route's evidence: FINAL STATUS/gate/unit lines, handback-scan, "
                                      "git show --stat, the handback head (read-only; never reads stdin)")
    vp.add_argument("stem", help="the brief's stem, e.g. 109-minime-rules-1")
    vp.add_argument("--commit", default=None, help="the commit to show (default: the orch log's merge line, else "
                                                   "the route branch, else the newest merge-target commit "
                                                   "touching the handback)")

    # [ORCH-GATE-COST-1] D4 (D-S7CORE29-02): the FULL SIT + unit suites, nightly (queue daemon) and on demand.
    fgp = sp.add_parser("full-gate", help="Run the FULL SIT and unit suites on a ref in a detached worktree; exit 0 "
                                          "only when nothing is new; refused (exit 2) while the repo's fire lock is "
                                          "held or a route is live; never merges or pushes")
    fgp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml) — required")
    fgp.add_argument("--ref", default="", help="the ref to gate (default: the repo's merge_target)")
    fgp.add_argument("--dry-run", action="store_true", help="enumerate and print the plan; run nothing, take no lock")
    fgp.add_argument("--log-file", default=None, help=argparse.SUPPRESS)   # the queue daemon's: it holds the stdout
    fgp.add_argument("--trigger", default="on-demand", choices=("on-demand", "nightly"), help=argparse.SUPPRESS)
    fgp.add_argument("--due", default="", help=argparse.SUPPRESS)          # [NIGHTLY-MISSED-SAID-1] the queue daemon's
    # [ORCH-FULLGATE-CACHE-1] 1c (D-S7CORE33-36): an on-demand full gate is George's — who asked is required
    fgp.add_argument("--requested-by", default="", help="who asked for this on-demand run (required unless "
                                                          "--trigger nightly or --dry-run); recorded in the state file")

    # [RED-ON-MAIN-LIFTS-1] the queue daemon's: is the test a red-on-main pause names green on the new main?
    ntp = sp.add_parser("named-tests", help="Run the named unit test files alone on a commit in a detached worktree; exit "
                                            "0 all green, 1 red, 2 not measured; never merges or records")
    ntp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml) — required")
    ntp.add_argument("--sha", required=True)
    ntp.add_argument("files", nargs="+")

    # [ORCH-RELIABILITY-1] Brief 1: the executor's own run of the gate's related SIT + unit set, in its checkout
    pfp = sp.add_parser("preflight", help="Run the SIT and unit files the gate relates to this checkout's branch "
                                          "diff; exit 0 only when both are green (1 fail, 2 environment, 3 not "
                                          "computed); never a full suite, never merges")
    pfp.add_argument("--repo", default="", help="Target repo (from config/repos.yaml) — required")
    pfp.add_argument("--json", default=None, help="where the JSON goes (default: state/preflight/<branch>.json)")

    a = ap.parse_args()

    # OI-026 A3: resolve repo — --repo CLI > the brief's own header. [ORCH-YORSIE-SAFETY-1] no default:
    # a repo command named none is refused here, before any lock, branch or executor.
    repo_name, why = _named_repo(a)
    if why and a.cmd in REPO_CMDS:
        print(f"⛔ {why} — refused, nothing fired", file=sys.stderr)
        sys.exit(1)
    if repo_name:
        try:
            set_active_repo(repo_name)
        except RuntimeError as e:
            print(str(e), file=sys.stderr)
            sys.exit(1)

    # HOOK-1: --force is the single documented bypass for the assertions.
    global PREFIRE_BYPASS
    if getattr(a, 'force', False):
        PREFIRE_BYPASS = True
        log.warning('--force: pre-fire assertions (A2/A8) BYPASSED; A1 Kanban READY not checked')
        # S7-CORE-8 [ORCH-3] / AC-O3-11: --force bypasses the PRE-FIRE assertions. It does not,
        # and has never, bypassed the PRE-MERGE gates. State that in the same breath, in the
        # same wording A2/A8 report in, so "ALL safety checks bypassed" is never read as
        # covering the gates. The unit gate's own escape is DISABLE_UNIT_GATE, alongside
        # DISABLE_BUILD_GATE / DISABLE_SIT_BLOCKING; each logs itself as a bypass when used.
        log.warning('--force: pre-merge gates NOT bypassed — build, SIT and the unit baseline '
                    'gate still run and still block the merge '
                    '(escapes: DISABLE_BUILD_GATE / DISABLE_SIT_BLOCKING / DISABLE_UNIT_GATE)')

    # Apply --skip-sit globally before any command runs
    global SKIP_SIT
    if getattr(a, 'skip_sit', False):
        SKIP_SIT = True

    # Executor model/effort override (S7-CORE-4 [MODEL-1], D-S7CORE3-05)
    global TONI_MODEL, TONI_EFFORT
    if getattr(a, 'model', ''):
        TONI_MODEL = a.model
    if getattr(a, 'effort', ''):
        TONI_EFFORT = a.effort
    # [EXECUTOR-DEFAULT-1] only a command that fires an executor names one: a read-only command
    # (handback-scan, status, deps, …) printing `Executor:` reads as a route that never ran.
    if a.cmd in EXECUTOR_CMDS:
        log.info(f"Executor: model={TONI_MODEL} effort={TONI_EFFORT}")

    if a.cmd == "run":
        # [ORCH-4]: the lock is per repo — a live fire in a DIFFERENT repo does not refuse
        # this one. set_active_repo() ran above, so ACTIVE_REPO_NAME is resolved by here.
        _check_stale_marker(ACTIVE_REPO_NAME)
        bf = resolve(a.batch_file)
        # [ORCH-CAPACITY-1] C1 · L-70: one Toni route at a time across every repo, and only with memory to spare.
        # A direct run is refused (exit 2) with the reason; a daemon-fired one adopts the daemon's claim; --force
        # bypasses, and says so in A2/A8's words.
        admitted, why = admission.admit_run(ACTIVE_REPO_NAME, bf.stem, force=a.force, orch_dir=ORCH_DIR,
                                            config_path=REPOS_CONFIG_PATH)
        if not admitted:
            log.error(f"⛔ ADMISSION — {why} — refused, nothing fired (wait, or --force)")
            print(f"⛔ ADMISSION — {why} — refused, nothing fired (wait, or --force)", file=sys.stderr)
            sys.exit(2)
        if a.force:
            log.warning(why)
        else:
            log.info(f"🚦 admission: {why}")
        briefs = parse_batch(bf)
        if not approval_gate(bf, briefs, approve=a.approve, force=a.force,
                            skip_deps=getattr(a, 'skip_deps', False)):
            log.info("Execution cancelled.")
            sys.exit(2)
        if a.approve and not a.force:
            if not rate_check(len(briefs)):
                sys.exit(2)
        r = run_batch(bf)
        s = load_state()
        _record_result(s, r)
        save_state(s)
        sys.exit(_exit_code_of([r]))

    elif a.cmd == "queue":
        files = [resolve(f) for f in a.batch_files]
        rs = run_queue(files, force=a.force, skip_deps=getattr(a, 'skip_deps', False))
        sys.exit(_exit_code_of(rs))

    elif a.cmd == "watch":
        watch()

    elif a.cmd == "parallel":
        run_parallel([resolve(f) for f in a.batch_files], force=a.force)

    elif a.cmd == "deps":
        show_deps(resolve(a.batch_file))

    elif a.cmd == "sit:report":
        sit_report_aggregate(since=a.since)

    elif a.cmd == "status":
        show_status()

    elif a.cmd == "branches":
        repo_path = PROJECT_ROOT
        if a.action == "list":
            list_branches(repo_path, a.pattern)
        elif a.action == "clean":
            clean_branches(repo_path, a.pattern, force=a.force)

    elif a.cmd == "flaky":
        flaky_report(getattr(a, "repo", "") or "")

    elif a.cmd == "handback-scan":
        sys.exit(handback_scan(a.paths, a.until))

    elif a.cmd == "verify":
        sys.exit(verify_route(a.stem, a.commit))

    elif a.cmd == "full-gate":
        who = (a.requested_by or "").strip()
        if a.trigger == "on-demand" and not who and not a.dry_run:
            # [ORCH-FULLGATE-CACHE-1] 1c: the nightly is the daemon's; an on-demand run is George's to ask for
            print(f"⛔ full-gate {ACTIVE_REPO_NAME}: refused — an on-demand full gate needs --requested-by <name> "
                  f"(D-S7CORE33-36: on-demand full gates are George's; the nightly is the queue daemon's); "
                  f"nothing run", file=sys.stderr)
            sys.exit(2)
        sys.exit(full_gate(a.ref, a.dry_run, a.log_file, a.trigger,
                           **({"requested_by": who} if who and a.trigger == "on-demand" else {}),
                           **({"due": a.due} if a.due and a.trigger == "nightly" else {})))

    elif a.cmd == "named-tests":
        sys.exit(named_tests(a.sha, a.files))

    elif a.cmd == "preflight":
        top = _git_read("git rev-parse --show-toplevel", Path.cwd())
        if not top:
            print(f"⛔ preflight: {Path.cwd()} is not a git work tree — run it inside the route checkout",
                  file=sys.stderr)
            sys.exit(PREFLIGHT_EXIT["not computed"])
        sys.exit(preflight(Path(top), Path(a.json) if a.json else None))

    else:
        ap.print_help()

if __name__ == "__main__":
    main()
