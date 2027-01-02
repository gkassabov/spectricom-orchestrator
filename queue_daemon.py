#!/usr/bin/env python3
"""
SPECTRICOM QUEUE DAEMON v1.0
==============================
Background thread that watches ~/spectricom-orchestrator/queue/ for batch files
and fires them sequentially through the orchestrator.

D-256: AAI Layer A — subscription billing only.
D-184: Inherits orchestrator safety gates (rate limiter, deps, approval).

Integrated into orch-dashboard.py v5 as a background thread.
Can also run standalone for testing:
  python3 queue_daemon.py              # run daemon — PAUSED at start when work is queued (start:queue-non-empty)
  python3 queue_daemon.py --start-running   # run daemon, firing the queue at once (the pre-C2 start)
  python3 queue_daemon.py enqueue <f>  # copy batch to queue/
  python3 queue_daemon.py status [--json]   # show queue state (line 1: daemon_status, paused_reason, paused_at,
                                            # and a paused daemon's notice: next brief, the resume command;
                                            # --json: the JSON alone)
  python3 queue_daemon.py pause        # ask the RUNNING daemon to pause (control file; no restart)
  python3 queue_daemon.py resume [--reset-consecutive] [--reason <paused_reason>]   # ask it to resume the pause
                                       # it is in when asked (or the one named); a pause it was not asked about
                                       # is not lifted — the request expires (ORCH-CONTROL-SCOPE-1); a pause only
                                       # George lifts is refused to every resume form (ORCH-RESUME-GUARD-1)
  python3 queue_daemon.py owner-resume --reason <paused_reason> --by George --words "<his words>"   # lifts the
                                       # George-only pause it names, exactly; who and his words go to the daemon log
                                       # and queue-state.json `owner_resumes` (ORCH-RESUME-GUARD-1); recheck-red: is
                                       # lifted by `resume` again (RECHECK-RED-RESUME-1, E-5)
  python3 queue_daemon.py depth [--json]   # QUEUE-DEPTH-2: queued briefs not firing; exit 1 when below the floor
                                           # (2, ORCH_QUEUE_DEPTH_MIN) — the authoring spawner's signal; read-only
  python3 queue_daemon.py config <key> <value>   # max_consecutive | cooldown_seconds | stop_on_failure,
                                                 # no daemon running; anything else is refused, exit 1
  python3 queue_daemon.py check        # boot assert B6: queued briefs whose route already merged
  python3 queue_daemon.py check-logs   # ORCH-STDOUT-1: recorded routes without a readable log
  python3 queue_daemon.py kill [--reason "<text>"]   # ORCH-TONI-GUARDS-1: write KILL (every fire's tool calls are
                                       # denied, nothing fires), then end the running fire's process groups
  python3 queue_daemon.py unkill --reason "<text>"   # remove KILL; logged, with the reason, in logs/kill-switch.log

  ORCH-GATE-COST-1 D4: a repo with `full_gate_nightly: "HH:MM"` in config/repos.yaml gets
  `orchestrator.py full-gate --repo <it>` once a local day, between routes, while running and idle;
  `status` line 1 names each repo's last full-gate result.
"""

import contextlib, hashlib, os, re, sys, json, time, shlex, shutil, signal, threading, subprocess
from pathlib import Path
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Callable, Optional

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import admission   # [ORCH-CAPACITY-1] C1: whether a route may start now; C4: the wall it runs under
import executor_auth   # [ORCH-EXECUTOR-AUTH-PROBE-1] G-C2: is the executor logged in, once per fire after admission
import prefire     # [ORCH-DEPENDS-ON-1] D4: a brief's `## Depends-on:` routes, judged as A11 judges them
import canon_assert   # [KANBAN-AUTO-CLOSE-1] route_merged: the commit a passed route merged as
import ledger_chain      # [ORCH-LEDGER-CHAIN-1] (623): kill, unkill, override and release-hold append to logs/ledger.jsonl
import agentic_pin       # [AGENTIC-PIN-DRIFT-1] after a merge: is the agentic daemon's pinned tree behind its own code
# QUEUE-RETIRE-1: one implementation of the trunk invariant, shared by the boot path and the
# tests. It lives with the other boot asserts; nothing here reimplements it.
from canon_assert import (DEFAULT_EXECUTOR_EFFORT, DEFAULT_EXECUTOR_MODEL, EXECUTOR_ENV,
                          GateLogViolation, QueueRepo, Violation, check_gate_log_invariants,
                          check_queue_trunk_invariants, executor_default, queue_header)
# [DEMOTION-SELF-MERGE-DETECT-1] (937): the two predicates of AP-GEMMA's demotion trigger PDT-57-1, and git.
from canon_assert import (git as _ca_git, ledger_merge_tips, live_checkout_writes,  # noqa: E402
                          logged_merge_ranges, unrecorded_merges)

ORCH_DIR = Path.home() / "spectricom-orchestrator"
QUEUE_DIR = ORCH_DIR / "queue"
QUEUE_DONE = QUEUE_DIR / "done"
QUEUE_FAILED = QUEUE_DIR / "failed"
QUEUE_STATE = ORCH_DIR / "queue-state.json"
LOG_DIR = ORCH_DIR / "logs"   # the same root orchestrator.py writes to
ORCHESTRATOR = ORCH_DIR / "orchestrator.py"
REPOS_CONFIG = ORCH_DIR / "config" / "repos.yaml"
# [ORCH-HANDBACK-STOP-STATUS-1] G-6: orchestrator.py's EXIT_STOPPED, mirrored (the daemon does not import
# orchestrator.py; tests/test_handback_stop_status.py pins the two equal). Ran clean, merged as `passed` would,
# but the handback's status line says STOP / PARTIAL.
EXIT_STOPPED = 5
# [ORCH-MERGE-HOLD-1] (route 757): orchestrator.py's EXIT_HELD, mirrored (pinned equal by tests/test_merge_hold.py) — a
# green route held for a human merge: its brief goes to queue/held/merge-hold/, no pause, nothing merged.
EXIT_HELD = 6

# S7-CORE-16 [QUEUE-PAUSE-OPAQUE]. The CLI is another process: it cannot touch the daemon's memory, so
# it leaves a request in the CONTROL FILE (state/queue-control.json, a monotonic `id`) and the daemon
# applies it at its next poll and acknowledges it by writing the id back into queue-state.json
# (`control_ack`). One writer per file: the CLI writes the control file, the daemon writes the state.
CONTROL_FILE_NAME = "queue-control.json"
PAUSED_POLL_S = 5          # a paused daemon polls this often; `resume` lands within one interval
CONTROL_ACK_WAIT_S = 15    # how long `pause` / `resume` wait for the acknowledgement
# What only the running daemon knows. A CLI process that saves state (enqueue, clear, a script's
# reset) writes these back as it found them, never its own — it is not the daemon.
DAEMON_OWNED_KEYS = ("daemon_status", "started_at", "current_batch", "paused_reason", "paused_at",
                     "pid", "control_ack", "control_result", "waiting", "full_gate_nightly", "full_gate_running",
                     "depends_waiting", "owner_resumes", "side_batch", "idle_since", "dry_census", "test_turn")
# [ORCH-LANE-1] O2 · S7-CORE-19: 104 sat unfired behind `[QUEUE] PAUSED — max-consecutive:10`, a line in the
# daemon log and nowhere else, until Gemma read that log. Every pause the daemon takes writes its NOTICE
# here (reason, at, next brief, the exact resume command) and sends it to Slack when a webhook is
# configured; `status` shows it on line 1; leaving the pause removes it. The daemon is its one writer.
PAUSE_NOTICE_NAME = "queue-paused.json"

# [ORCH-CONTROL-SCOPE-1] S7-CORE-18 L-46: a restarted daemon fired the first queued brief at once (95, out
# of order). A start with work queued is a pause, until an operator resumes it or starts it --start-running.
START_PAUSED_REASON = "start:queue-non-empty"
USAGE = ("Usage: python3 queue_daemon.py [--start-running] | enqueue <file> | status [--json | --full] | pause | "
         "resume [--reset-consecutive] [--reason <paused_reason>] | owner-resume --reason <paused_reason> --by George "
         "--words \"<his words>\" | config <key> <value> | check | check-logs "
         "| clear | kill [--reason \"<text>\"] | unkill --reason \"<text>\" | override <repo> <route branch> "
         "--verdict <V> --by <approver> --reason \"<text>\" | release-hold <repo> <route branch> --by <approver> "
         "--reason \"<text>\" | accept-main <repo> --reason \"<text>\" | stop-check "
         "| pilot-refresh [--dry-run] [--sha <full sha>] [--foreground]\n  With no command it runs the daemon "
         "loop: paused at start when work is queued; --start-running fires the queue at once.")

# [ORCH-TONI-GUARDS-1] (S7-CORE-33) The kill switch.
#  · `kill` writes ORCH_DIR/KILL, then ends the running fire's process groups.
#  · executor/hooks/kill_switch.sh, in every executor/settings/<repo>.json, denies every tool call of a fire while
#    KILL exists.
#  · The daemon fires nothing while KILL exists.
#  · `unkill --reason` removes KILL.
# Every kill and unkill is one line, printed and appended to logs/kill-switch.log.
KILL_FILE_NAME = "KILL"
KILL_LOG_NAME = "kill-switch.log"
KILL_GRACE_S = 5.0          # SIGTERM to each of the fire's process groups; SIGKILL to what is left after this
NO_REASON = "(no reason given)"


def kill_file() -> Path:
    """[ORCH-TONI-GUARDS-1] ORCH_DIR/KILL, resolved per call like control_file(). The hook's default state dir is
    $HOME/spectricom-orchestrator, the same dir as ORCH_DIR."""
    return ORCH_DIR / KILL_FILE_NAME


def read_kill() -> Optional[dict]:
    """None when there is no KILL. Otherwise its JSON ({} when it is empty, not JSON or not a file). The hook
    denies on existence alone."""
    p = kill_file()
    if not (p.exists() or p.is_symlink()):
        return None
    return _read_json(p) if p.is_file() else {}


# [TICK-STOP-MARKER-1] (Kanban 1259; L-713, ruled George 2026-12-07 09:51 ET, D-S7CORE75-05 E-2). S7-CORE-74: George's
# 12:40 "STOP selfwake" disabled the trigger, but the tick already in flight kept its lanes going and they enqueued 1243
# (12:52) and 1245 (13:03). An owner STOP now writes a marker; while one exists `enqueue` refuses and says so, `status`
# shows it, and `stop-check` (exit 1 while present) is the one read every tick and lane makes before it queues work.
#  · The fixed path is ORCH_DIR/STOP. A session marker ~/_eos/<session>/STOP (the authoring rules' per-session path,
#    S7-CORE-76) counts the same; both resolve from ORCH_DIR per call, so tests that patch ORCH_DIR stay isolated.
#  · Only the CLI's enqueue is refused: a brief already queued, a running fire and the daemon's own loop are KILL's
#    and pause's business, unchanged. Clearing a marker is the owner's step (remove the file); nothing here removes one.
STOP_FILE_NAME = "STOP"


def stop_markers() -> list:
    """Every STOP marker present, as paths: ORCH_DIR/STOP, then each ~/_eos/<session>/STOP (sorted)."""
    found = []
    fixed = ORCH_DIR / STOP_FILE_NAME
    if fixed.exists() or fixed.is_symlink():
        found.append(fixed)
    try:
        found += sorted(p for p in (ORCH_DIR.parent / "_eos").glob("*/" + STOP_FILE_NAME)
                        if p.exists() or p.is_symlink())
    except OSError:
        pass
    return found


def stop_refusal() -> Optional[str]:
    """None when no STOP marker exists; otherwise the refusal every enqueue gives, naming each marker."""
    markers = stop_markers()
    if not markers:
        return None
    return ("STOP marker present (" + ", ".join(str(p) for p in markers) + ") — an owner STOP is in force: "
            "nothing is enqueued while it exists; clearing it is the owner's step (remove the file)")


def control_file() -> Path:
    """Resolved per call, not at import: ORCH_DIR is patched in tests and the file must follow it."""
    return ORCH_DIR / "state" / CONTROL_FILE_NAME


def pause_notice_file() -> Path:
    """[ORCH-LANE-1] O2: state/queue-paused.json, resolved per call like control_file()."""
    return ORCH_DIR / "state" / PAUSE_NOTICE_NAME


# [DEMOTION-SELF-MERGE-DETECT-1] Kanban 937 · AP-GEMMA demotion trigger PDT-57-1 (D-S7CORE61-04, D-S7CORE62-08).
# Before each fire, for the repo the brief names: (1) every commit on its merge target's first-parent line after the
# recorded baseline lies in a range an orchestrator merge logged; (2) its live checkout has nothing uncommitted or
# untracked outside the briefs folder. A hit pauses the queue `safety-red:demotion-self-merge:<repo>:<ref>` — George
# lifts it, after Gemma takes the trigger's action (stop the agent, route its work through the queue, LESSONS +
# Inventory). A commit George rules legitimate is accepted with `accept-main <repo> --reason`, which moves the
# baseline to the target's tip; the next resume then fires. First sight of a repo records its tip as the baseline and
# judges nothing before it. Git that cannot answer is said and does not stop the queue (fail-open: the trigger is a
# detector, not the merge lane's lock). `ORCH_SELF_MERGE=off` ⇒ not checked (the test suite's default, conftest).
SELF_MERGE_VAR = "ORCH_SELF_MERGE"
SELF_MERGE_PREFIX = "safety-red:demotion-self-merge:"
SELF_MERGE_LOG_NAME = "self-merge.log"
SELF_MERGE_NAMED = 5


def self_merge_file(repo_name: str) -> Path:
    """[DEMOTION-SELF-MERGE-DETECT-1] state/self-merge-<repo>.json — {baseline, set_at, by}; resolved per call."""
    return ORCH_DIR / "state" / f"self-merge-{repo_name}.json"


def _self_merge_record(repo_name: str, baseline: str, by: str) -> None:
    rec = {"baseline": baseline, "set_at": datetime.now().isoformat(timespec="seconds"), "by": by}
    p = self_merge_file(repo_name)
    p.parent.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(p, rec)


def accept_main(repo_name: str, reason: str) -> tuple[int, str]:
    """[DEMOTION-SELF-MERGE-DETECT-1] George's ruling that what is on <repo>'s merge target now is legitimate: the
    baseline moves to its tip, one line appended to logs/self-merge.log. The pause itself is lifted by `resume`."""
    repo = repo_route(repo_name)
    if repo is None:
        return 2, f"no repo {repo_name!r} in {REPOS_CONFIG}"
    tip = _ca_git(repo.path, "rev-parse", repo.merge_target)
    if not tip:
        return 1, f"git cannot read {repo_name} {repo.merge_target} at {repo.path}"
    old = _read_json(self_merge_file(repo_name)).get("baseline")
    _self_merge_record(repo_name, tip, f"accept-main: {reason}")
    line = (f"{datetime.now().isoformat(timespec='seconds')} accept-main {repo_name} {repo.merge_target} "
            f"{(old or '-')[:8]} → {tip[:8]} — {reason}")
    try:
        (LOG_DIR / SELF_MERGE_LOG_NAME).parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / SELF_MERGE_LOG_NAME, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError as e:
        print(f"[QUEUE] could not append {LOG_DIR / SELF_MERGE_LOG_NAME}: {e}")
    return 0, line


# [ORCH-RESUME-GUARD-1] RA-3 (George 2026-11-28 10:13 ET "yes on ra 1-8": an orchestrator change that only adds a
# check); RM-OPS-34 v0-3 OA-11 step 1, VERIFY-RM-OPS-34-v0-3 N-2 / m-1. Until this, `resume` — bare, or with a --reason
# naming the pause exactly, the form every pause notice prints — lifted ANY pause, George's own stops included
# (_resume_expired: `ok = (named if named else ipr) == now`); only a free-text --reason was refused on safety-red: /
# executor-auth:. Now a pause only George lifts is refused to every `resume` form, before anything is written (the
# CLI) and again when the daemon reads the request; the refusal names the rule and the one command that lifts it:
# `owner-resume --by George --words "<his words>" --reason <the pause, exactly>`, which records who and his words in
# the daemon log and in queue-state.json `owner_resumes`. George's stops: two product reds in a row and a red
# re-check (SD-2, D-S7CORE55-28); a SAFETY-tier red (D-S7CORE55-50 / D-S7CORE54-74: safety-red:<brief>, the
# self-merge hold safety-red:demotion-self-merge:…, and a stop-on-failure:<brief> whose brief has 7 leading zeros);
# executor-auth: ("only George can fix it", ORCH-EXECUTOR-AUTH-PROBE-1 — so the resume after each re-login moves to
# owner-resume). Every other pause — operator, start:, max-consecutive:, stop-on-failure: of a non-SAFETY brief,
# red-on-main:, refused-unmovable:, executor-check:, a dead route's start: hold — is lifted by `resume` as before.
# [RECHECK-RED-RESUME-1] E-5, George 2026-12-10 21:54 ET "e1-6 : ALIGN" (D-S7CORE79-09; supersedes, for recheck-red:
# only, the "and a red re-check" clause above, which stays as written): a red automatic re-check is Gemma's to lift
# again with a plain `resume` after she confirms the red mechanical / flaky (D-S7CORE53-08) — the pre-1415 behaviour.
# recheck-red: leaves OWNER_STOP_PREFIXES; two-product-reds:, safety-red:, a SAFETY-tier stop-on-failure: and
# executor-auth: stay George-only via owner-resume. Its pause notice names `resume --reason recheck-red:…` again.
OWNER_STOP_RULE = "ORCH-RESUME-GUARD-1 (RA-3)"
OWNER_STOP_PREFIXES = (("two-product-reds:", "two product reds in a row (SD-2)"),
                       ("safety-red:", "a SAFETY-tier red (D-S7CORE55-50)"),
                       ("executor-auth:", "the executor's login (only George can fix it)"))
OWNER_SAFETY_STOP_PREFIX = "stop-on-failure:"   # … a George stop when the brief it names is SAFETY tier
OWNER_BY = "George"
OWNER_RESUMES_KEPT = 20
OWNER_WORDS_PLACEHOLDER = "<his words>"


def owner_stop(reason) -> Optional[str]:
    """[ORCH-RESUME-GUARD-1] what makes `reason` a pause only George lifts, or None when `resume` may lift it."""
    r = str(reason or "")
    for prefix, why in OWNER_STOP_PREFIXES:
        if r.startswith(prefix):
            return why
    if r.startswith(OWNER_SAFETY_STOP_PREFIX) and SAFETY_TIER.match(r[len(OWNER_SAFETY_STOP_PREFIX):]):
        return "a SAFETY-tier red (D-S7CORE55-50)"
    return None


def owner_resume_command(reason: str) -> str:
    """[ORCH-RESUME-GUARD-1] the one command that lifts a George-only pause: from the daemon's dir, naming the pause
    exactly. `--reason` is last, so the command's last word is the pause (as resume_command's)."""
    return (f"cd {shlex.quote(str(ORCH_DIR))} && python3 queue_daemon.py owner-resume --by {OWNER_BY} "
            f"--words \"{OWNER_WORDS_PLACEHOLDER}\" --reason {shlex.quote(reason)}")


def owner_stop_refusal(reason: str, form: str) -> str:
    """[ORCH-RESUME-GUARD-1] why `resume` (`form`: bare, --reason …) does not lift `reason`, and what does."""
    return (f"resume refused — {OWNER_STOP_RULE}: the pause {reason} is {owner_stop(reason)}, a stop only George "
            f"lifts; `resume` ({form}) does not lift it. George lifts it with: {owner_resume_command(reason)}")


def _resume_form(reason: Optional[str], reset: bool = False) -> str:
    return ("--reason " + str(reason) if reason else "bare") + (" --reset-consecutive" if reset else "")


def resume_command(reason: str) -> str:
    """[ORCH-LANE-1] O2: the command that lifts THIS pause, runnable as written: from the daemon's dir,
    naming the pause (`--reason`, so it cannot lift a later one — ORCH-CONTROL-SCOPE-1 C1), and resetting
    the count when the pause is the count's. [ORCH-RESUME-GUARD-1] a pause only George lifts names
    owner-resume instead (George puts his words in place of the placeholder)."""
    if owner_stop(reason):
        return owner_resume_command(reason)
    reset = " --reset-consecutive" if reason.startswith("max-consecutive:") else ""
    return f"cd {shlex.quote(str(ORCH_DIR))} && python3 queue_daemon.py resume{reset} --reason {shlex.quote(reason)}"


def pause_notice_text(n: dict) -> str:
    """[ORCH-LANE-1] O2: the notice as one Slack message."""
    return (f":double_vertical_bar: Spectricom queue PAUSED — {n.get('reason')} (since {n.get('at')}). "
            f"Next brief: {n.get('next_brief') or '(queue empty)'}. Nothing fires until: `{n.get('resume')}`"
            + (f" — {n['detail']}" if n.get("detail") else ""))   # [ORCH-EXECUTOR-AUTH-PROBE-1] G-C2


def notify_slack(text: str) -> str:
    """[ORCH-LANE-1] O2: `text` through slack_notify.send_slack when a webhook is configured — its
    slack-webhook.json beside the queue, where `slack_notify.py set-webhook` writes it. Never raises;
    returns what happened, in words, for the daemon log and the notice."""
    try:
        import slack_notify
    except Exception as e:
        return f"Slack not sent (slack_notify unavailable: {e})"
    if not (ORCH_DIR / slack_notify.WEBHOOK_FILE.name).is_file():
        return f"Slack not configured (no {slack_notify.WEBHOOK_FILE.name} in {ORCH_DIR}) — not sent"
    try:
        return "sent to Slack" if slack_notify.send_slack(text) else "Slack send failed"
    except Exception as e:
        return f"Slack send failed ({e})"


# [OWNER-STOP-ALERT-1] Kanban 1504 (backlog 1492; retro 12-04→12-11 §6 (a), E-3 as code, #6 (r), L-769: a two-product-
# reds stop sat 3 h 49 m on 12-10; RA-3: only adds a check). Every George-only pause — a pause owner_stop() names (two
# product reds, a SAFETY-tier red, executor-auth) — a refused resume of one, and the executor-auth watch's alert are
# pushed to George the moment they happen, each on its own, through owner_alert.push: one record in
# state/owner-alerts/ (Gemma's tick: `owner_alert.py pending`, exit 1 while one waits) and one desktop toast. The re-fire
# cap's refusal is pushed by prefire (refire_problems). notify_slack is unchanged (no webhook is configured on this
# laptop: it says so). Never raises; OWNER_ALERT=off stops it.
def owner_push(kind: str, text: str, key: Optional[str] = None, toast: Optional[Callable] = None) -> str:
    try:
        import owner_alert
        return owner_alert.push(kind, text, key=key, orch_dir=ORCH_DIR, **({"toast": toast} if toast else {}))
    except Exception as e:
        return f"owner alert failed ({e})"


def owner_alerts_pending() -> list:
    """[QUEUE-EMPTY-AFTER-RED-1] the owner alerts not yet acknowledged ([] when they cannot be read)."""
    try:
        import owner_alert
        return owner_alert.pending(ORCH_DIR)
    except Exception:
        return []


def owner_stop_alert_text(n: dict, why: str) -> str:
    """[OWNER-STOP-ALERT-1] a George-only pause as one alert: what stopped, why only he lifts it, the command."""
    return (f"Queue PAUSED {n.get('at')} — {n.get('reason')}: {why}, a stop only you lift. Next brief: "
            f"{n.get('next_brief') or '(queue empty)'}. Lift it with: {n.get('resume')}"
            + (f" — {n['detail']}" if n.get("detail") else ""))


def refused_resume_text(reason, at, form: str) -> str:
    """[OWNER-STOP-ALERT-1] a refused `resume` of a George-only pause, as one alert."""
    return (f"A resume ({form}) of the pause {reason} (since {at}) was refused — {owner_stop(reason)}, a stop only "
            f"you lift. It waits for you: {owner_resume_command(str(reason))}")


# [CAP-STALL-ALERT-1] S7-CORE-83 Lane B (RA-3: only adds a check). 2026-12-14 01:06:41 Gemma's rule #12 restart
# started a daemon that loaded consecutive_count 100 from queue-state.json; it paused start:queue-non-empty and the
# restart script's bare `resume` was refused ("max-consecutive:100 still reached") — the queue sat 01:06 -> 01:25 with
# two briefs queued and nobody told (~/_eos/s7core83/restart-daemon.out; session log 01:25). S7-CORE-19: 104 sat behind
# `max-consecutive:10` the same way (ORCH-LANE-1 above). A queue the count holds is a GEMMA step (rule #6: the
# max-consecutive reset is Gemma's), not George's: one record-only owner alert of kind "gemma-step" (state/owner-alerts/,
# Gemma's tick: `owner_alert.py pending`; no desktop toast), keyed on the pause, so one stall is one alert. Three
# moments push it: a start that pauses with the count at the cap (CAP-STALL-START-1), a bare `resume` refused at the
# cap (CAP-STALL-REFUSED-1), and a max-consecutive: pause at its notice (CAP-STALL-REFUSED-1). `status` line 1 names the
# cap while it holds a pause of another name (CAP-STALL-STATUS-1). Nothing here resets the count, resumes or fires.
# Not a "queue empty" alert: it is pushed only for a pause, never for an empty queue. ORCH_CAP_ALERT=off => no push
# (the lines and the status segment stay).
CAP_ALERT_VAR = "ORCH_CAP_ALERT"


def cap_reset_command() -> str:
    """[CAP-STALL-ALERT-1] the command that lifts a pause the count holds — Gemma's (rule #6)."""
    return f"cd {shlex.quote(str(ORCH_DIR))} && python3 queue_daemon.py resume --reset-consecutive"


def cap_stall_text(reason, at, count, cap, trigger: str) -> str:
    """[CAP-STALL-ALERT-1] one alert: the pause, the count against the cap, what happened, the command."""
    return (f"Queue held since {at or '-'} (pause {reason or '-'}): the consecutive count is {count}, at the cap "
            f"{cap}, so a bare resume is refused — {trigger}. Gemma's step (rule #6), not George's: "
            f"{cap_reset_command()}")


def cap_stall_push(reason, at, count, cap, trigger: str) -> str:
    """[CAP-STALL-ALERT-1] push the gemma-step alert once per pause (key: the pause and when it began); never raises."""
    if "".join(os.environ.get(CAP_ALERT_VAR, "").split()).lower() == "off":
        return f"cap alert off ({CAP_ALERT_VAR}=off) — not pushed"
    return owner_push("gemma-step", cap_stall_text(reason, at, count, cap, trigger), key=f"cap-stall:{reason}:{at}")


def cap_stall_line(st: dict) -> str:
    """[CAP-STALL-STATUS-1] the status segment while the count holds a pause whose name does not say so; '' otherwise."""
    try:
        count, cap = int(st.get("consecutive_count") or 0), int((st.get("config") or {}).get("max_consecutive"))
    except (TypeError, ValueError):
        return ""
    reason = str(st.get("paused_reason") or "")
    if st.get("daemon_status") != "paused" or count < cap or reason.startswith("max-consecutive:"):
        return ""
    return f"⚠ consecutive {count}/{cap}: a bare resume is refused — Gemma: {cap_reset_command()}"


def _write_json_atomic(path, data) -> None:
    """Write JSON so no reader ever sees it half-written: a temp file beside it (per process and thread),
    then os.replace. queue-state.json was written in place, and a reader that caught it mid-write read
    nothing (test_queue_pause TestResume, intermittently, at 8d962c5)."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, default=str))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)      # gone after a replace; a failed write leaves no litter


def _read_json(path) -> dict:
    """The JSON object at `path`, or {} when it is absent, unreadable, mid-write or not an object."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# [STATE-FILE-OWNER-1] S7-CORE-96 Lane OQ: on 2026-12-23 at 20:23:22 ET a test's daemon loop (the gate's `pytest -q tests/`,
# pid 1340527) wrote the live queue-state.json while the real daemon (680225) ran on. `status` said "paused", the nightly
# was marked deferred, and the lanes' test line let a test run start beside a gate. Four things now:
#  · a test run marks every state it writes (`test_run`; tests/conftest.py sets ORCH_TEST_RUN to its pid);
#  · the running daemon reads the file's owner once a loop and once a heartbeat, and writes its own state back (one line);
#  · it keeps a second copy, state/queue-state-own.json. A START refuses a state a test run wrote: the file is set aside as
#    queue-state.json.refused-<time>, the own copy is loaded; with no own copy the start is a pause (STATE_REFUSED_REASON);
#  · `status` says "unknown" when the state's pid is no living queue daemon.
TEST_RUN_VAR = "ORCH_TEST_RUN"
OWN_STATE_NAME = "queue-state-own.json"
STATE_REFUSED_REASON = "start:state-refused"
_TEST_LOG = re.compile(r"/pytest-of-[^/]+/|/pytest-\d+/")


def test_run_mark() -> Optional[str]:
    """[STATE-FILE-OWNER-1] the pytest pid this process belongs to, or None outside a test run."""
    return os.environ.get(TEST_RUN_VAR, "").strip() or (str(os.getpid()) if "pytest" in sys.modules else None)


test_run_mark.__test__ = False       # a name pytest would collect from a test file that imports it


def written_by_test(st: dict) -> Optional[str]:
    """[STATE-FILE-OWNER-1] why this state came from a test run, or None. A state older than the mark is known by its
    routes' logs, which lie in a pytest folder."""
    if st.get("test_run"):
        return f"marked by test run {st['test_run']}"
    for k in ("completed", "failed", "stopped", "held", "refused"):
        for e in st.get(k) if isinstance(st.get(k), list) else []:
            if isinstance(e, dict) and _TEST_LOG.search(str(e.get("log_file") or "")):
                return f"{e.get('file')} has its log in a test folder"
    return None


def own_state_file() -> Path:
    return ORCH_DIR / "state" / OWN_STATE_NAME


def refuse_test_state() -> tuple[Optional[str], bool]:
    """[STATE-FILE-OWNER-1] before a daemon start loads anything: (the line to print, was the queue's memory restored?).
    (None, True) when the state is not a test run's, and inside a test run, whose daemons load their own states."""
    st = _read_json(QUEUE_STATE)
    why = None if test_run_mark() else written_by_test(st)
    if not why:
        return None, True
    aside = QUEUE_STATE.with_name(f"{QUEUE_STATE.name}.refused-{datetime.now():%Y%m%d-%H%M%S}")
    os.replace(QUEUE_STATE, aside)
    own = _read_json(own_state_file())
    good = bool(own) and not written_by_test(own)
    if good:
        _write_json_atomic(QUEUE_STATE, own)
    return (f"{QUEUE_STATE.name} REFUSED — {why} (pid {st.get('pid')}, {st.get('updated_at')}); set aside as {aside.name}; "
            + (f"loaded the daemon's own copy of {own.get('updated_at')}" if good else
               "no copy of the daemon's own: it starts without its history and PAUSED")), good


def state_unknown(st: dict) -> Optional[str]:
    """[STATE-FILE-OWNER-1] why `st` does not say what the running daemon does, or None: its pid is no living queue daemon.
    No pid (an old or empty state), a stopped daemon and a test run's own daemon are read as before."""
    pid = st.get("pid")
    if pid is None or st.get("daemon_status") in (None, "stopped") or str(pid) in (str(os.getpid()), test_run_mark()):
        return None
    try:
        ok = _restart_daemon().living_daemon(pid)
    except Exception:                    # the owner cannot be asked: the old reading
        return None
    return None if ok else f"it was written by pid {pid}, which is not a living queue daemon"


def read_persisted_state() -> dict:
    """queue-state.json as the daemon last wrote it — what `status`, `pause` and `resume` read."""
    return _read_json(QUEUE_STATE)


def pause_notice_for(st: dict) -> Optional[dict]:
    """[ORCH-LANE-1] O2: the notice in state/queue-paused.json when it is the daemon's pause now — `st`
    (queue-state.json) says paused, for the same reason; None otherwise: a stale notice is not shown."""
    n = _read_json(pause_notice_file())
    return n if n and st.get("daemon_status") == "paused" and n.get("reason") == st.get("paused_reason") else None


def pause_notice_line(n: dict) -> str:
    """[ORCH-LANE-1] O2: what `status` adds to line 1 for a paused daemon."""
    return (f"⏸ next brief {n.get('next_brief') or '- (queue empty)'} · resume: {n.get('resume')} · "
            f"{n.get('slack') or 'Slack pending'}")


# [EXECUTOR-AUTH-WATCH-1] retro S7-CORE-78 fix 1, George 2026-12-10 15:55 ET "G1-5 Aligned" (G-1). On 12-09 Toni's login
# expired at 22:32 ET while a route ran; nothing said so until the next fire paused the queue at 23:10 and the 02:30
# nightly was skipped ("daemon paused") — 9 h 07 m lost. A watch thread beside the loop reads `claude auth status`
# (executor_auth.status_probe: read-only, no live call) every EXECUTOR_AUTH_WATCH_S seconds, routes running or not. At
# the FIRST failure it writes state/executor-auth-alert.json, prints one loud line and sends the alert through the
# daemon's one push path (notify_slack — it says when Slack is not configured); `status` shows the alert on line 1 and
# as `executor_auth_alert` in --json (Gemma's tick reads it). One alert per failure; a later pass clears it. It never
# pauses, resumes or fires anything — the per-fire probe (G-C2) still pauses the queue. EXECUTOR_AUTH_WATCH=off, or
# EXECUTOR_AUTH_PROBE=off, ⇒ no watch (said at start).
AUTH_WATCH_VAR = "EXECUTOR_AUTH_WATCH"
AUTH_WATCH_EVERY_VAR = "EXECUTOR_AUTH_WATCH_S"
AUTH_WATCH_EVERY_S = 300
AUTH_WATCH_FIRST_S = 30     # the first reading, after start; a loop that ends sooner (a test's main()) reads nothing
AUTH_ALERT_NAME = "executor-auth-alert.json"
NIGHTLY_ON_AUTH_PAUSE_VAR = "ORCH_NIGHTLY_ON_AUTH_PAUSE"   # =off ⇒ an executor-auth pause defers the nightly again
# [AUTH-WATCH-CONFIRM-1] S7-CORE-83 Lane B. On 2026-12-12 18:06, 12-13 18:27 and 12-13 21:00 one `claude auth status`
# reading did not answer in 30 s; the watch alerted and pushed "login FAILED" at once, and the next reading 5 min later
# CLEARED it (daemon log) — three false alarms on George's desktop. A reading with no verdict (kind "environment") is
# now read once more, AUTH_WATCH_CONFIRM_S later, before any alert: still no verdict ⇒ the alert exactly as before;
# a pass ⇒ no alert, one line, and the reading is counted (AUTH-WATCH-TRANSIENT-COUNT-1). A refused / expired login
# (kind "auth") is alerted at the first reading, as before. EXECUTOR_AUTH_WATCH_CONFIRM_S=0 ⇒ no re-read (the old
# behaviour). The per-fire probe (G-C2) is untouched: a fire still needs a passing probe.
AUTH_WATCH_CONFIRM_VAR = "EXECUTOR_AUTH_WATCH_CONFIRM_S"
AUTH_WATCH_CONFIRM_S = 120
# [AUTH-WATCH-TRANSIENT-COUNT-1] every reading the re-read answered is kept in state/executor-auth-transient.json (the
# last 24 h); the AUTH_TRANSIENT_ALERT_N-th inside 24 h is alerted and pushed (kind "environment"), once per 24 h, so a
# CLI that keeps stalling is never hidden by the re-read.
AUTH_TRANSIENT_NAME = "executor-auth-transient.json"
AUTH_TRANSIENT_ALERT_N = 3
AUTH_TRANSIENT_WINDOW_S = 24 * 3600


def auth_watch_off(env=None) -> bool:
    v = (os.environ if env is None else env).get(AUTH_WATCH_VAR, "")
    return "".join(v.split()).lower() == "off"


def auth_watch_every(env=None) -> int:
    """EXECUTOR_AUTH_WATCH_S when it is a whole number of seconds >= 30, else AUTH_WATCH_EVERY_S."""
    v = str((os.environ if env is None else env).get(AUTH_WATCH_EVERY_VAR, "")).strip()
    return int(v) if v.isdigit() and int(v) >= 30 else AUTH_WATCH_EVERY_S


def auth_watch_confirm(env=None) -> int:
    """[AUTH-WATCH-CONFIRM-1] EXECUTOR_AUTH_WATCH_CONFIRM_S when it is a whole number of seconds (0 = no re-read),
    else AUTH_WATCH_CONFIRM_S."""
    v = str((os.environ if env is None else env).get(AUTH_WATCH_CONFIRM_VAR, "")).strip()
    return int(v) if v.isdigit() else AUTH_WATCH_CONFIRM_S


def auth_transient_file() -> Path:
    """state/executor-auth-transient.json, resolved per call like auth_alert_file()."""
    return ORCH_DIR / "state" / AUTH_TRANSIENT_NAME


def auth_transient_note(at: datetime, detail: str) -> tuple[int, bool]:
    """[AUTH-WATCH-TRANSIENT-COUNT-1] keeps one reading the re-read answered: (how many inside the last 24 h, this one
    included; True when that is >= AUTH_TRANSIENT_ALERT_N and none was alerted inside the last 24 h). A missing or
    unreadable file reads as empty. Never raises."""
    def _in_window(v) -> bool:
        try:
            return 0 <= (at - datetime.fromisoformat(str(v))).total_seconds() < AUTH_TRANSIENT_WINDOW_S
        except (TypeError, ValueError):
            return False
    try:
        d = _read_json(auth_transient_file())
    except Exception:
        d = None
    d = d if isinstance(d, dict) else {}
    seen = [s for s in d.get("seen") or [] if isinstance(s, dict) and _in_window(s.get("at"))]
    seen.append({"at": at.isoformat(timespec="seconds"), "detail": str(detail)[:200]})
    alerted = d.get("alerted_at") if _in_window(d.get("alerted_at")) else None
    alert_now = len(seen) >= AUTH_TRANSIENT_ALERT_N and alerted is None
    rec = {"seen": seen, "alerted_at": at.isoformat(timespec="seconds") if alert_now else alerted}
    try:
        auth_transient_file().parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(auth_transient_file(), rec)
    except OSError as e:
        print(f"[QUEUE] could not write {auth_transient_file()}: {e}")
    return len(seen), alert_now


def auth_alert_file() -> Path:
    """state/executor-auth-alert.json, resolved per call like pause_notice_file()."""
    return ORCH_DIR / "state" / AUTH_ALERT_NAME


def auth_alert() -> Optional[dict]:
    """The standing alert, or None."""
    return _read_json(auth_alert_file()) or None


def auth_alert_line(a: dict) -> str:
    """What `status` adds to line 1 while an alert stands."""
    return (f"🚨 EXECUTOR-AUTH ALERT since {a.get('first_at')}: {a.get('detail')} — {a.get('fix')} "
            f"({a.get('notify') or 'push pending'})")


def auth_alert_text(a: dict) -> str:
    """The alert as one push message. [AUTH-ALERT-WORDING-1] Only a refused / expired login (kind "auth") reads
    "login FAILED"; a check with no verdict reads "login could NOT BE CHECKED" — its fix already says the login itself
    was not judged."""
    what = "login FAILED" if a.get("kind") == "auth" else "login could NOT BE CHECKED"
    return (f":rotating_light: Spectricom executor {what} at {a.get('first_at')} — {a.get('detail')}. "
            f"{a.get('fix')} The next brief will not fire until then; the nightly full gate still runs.")


def _auth_watch_read(probe: Optional[Callable]):
    try:
        return (probe or executor_auth.status_probe)()
    except Exception as e:
        return executor_auth.AuthProbe(False, "environment", f"the watch could not run the status check ({e})", None)


def auth_watch_tick(probe: Optional[Callable] = None, now: Optional[datetime] = None,
                    sleep: Optional[Callable] = None, confirm_s: Optional[int] = None) -> tuple[str, Optional[dict]]:
    """One watch reading: ("ok" | "cleared" | "standing" | "alerted", the alert). Never raises.
    [AUTH-WATCH-CONFIRM-1] a reading with no verdict that is not already the standing alert is read once more,
    `confirm_s` (default auth_watch_confirm()) seconds later, before it is alerted; 0 ⇒ no re-read."""
    v = _auth_watch_read(probe)
    when = now or datetime.now()
    at = when.isoformat(timespec="seconds")
    cur = auth_alert()
    wait = auth_watch_confirm() if confirm_s is None else confirm_s
    if not v.ok and v.kind != "auth" and wait > 0 and not (cur and cur.get("kind") == v.kind):
        first = v
        (time.sleep if sleep is None else sleep)(wait)
        v = _auth_watch_read(probe)
        if v.ok:
            n, flap = auth_transient_note(when, first.detail)
            print(f"[QUEUE] 🛡 executor-auth watch: no verdict at {at} ({first.detail}); the re-read {wait} s later "
                  f"answered — {v.detail}; {'alerted' if flap else 'not alerted'} ({n} such reading(s) in 24 h)")
            if flap:   # [AUTH-WATCH-TRANSIENT-COUNT-1]
                v = executor_auth.AuthProbe(
                    False, "environment", f"`claude auth status` had no verdict {n} times in 24 h (last at {at}: "
                    f"{first.detail}); each re-read answered", None)
    if v.ok:
        if cur:
            try:
                auth_alert_file().unlink(missing_ok=True)
            except OSError as e:
                print(f"[QUEUE] could not remove {auth_alert_file()}: {e}")
            print(f"[QUEUE] 🛡 executor-auth watch: CLEARED at {at} — {v.detail} (alert of {cur.get('first_at')})")
            return "cleared", None
        return "ok", None
    if cur and cur.get("kind") == v.kind:
        cur["last_seen"] = at
        try:
            _write_json_atomic(auth_alert_file(), cur)
        except OSError:
            pass
        return "standing", cur
    alert = {"kind": v.kind, "detail": v.detail, "fix": executor_auth.fix_for(v.kind), "first_at": at,
             "last_seen": at, "pid": os.getpid(), "notify": None}
    try:
        auth_alert_file().parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(auth_alert_file(), alert)
    except OSError as e:
        print(f"[QUEUE] could not write {auth_alert_file()}: {e}")
    print(f"[QUEUE] 🚨🚨 EXECUTOR-AUTH ALERT — first failure {at}: {v.detail} — {alert['fix']} "
          f"(the watch found it; the next fire would pause the queue)")
    alert["notify"] = notify_slack(auth_alert_text(alert))
    owner_push("executor-auth", auth_alert_text(alert), key=f"executor-auth-watch:{v.kind}:{at}")  # [OWNER-STOP-ALERT-1]
    try:
        _write_json_atomic(auth_alert_file(), alert)
    except OSError:
        pass
    print(f"[QUEUE] 📣 executor-auth alert {auth_alert_file()} — {alert['notify']}")
    return "alerted", alert


def start_auth_watch(daemon, every_s: Optional[int] = None, tick: Optional[Callable] = None,
                     stop: Optional[threading.Event] = None, first_s: float = AUTH_WATCH_FIRST_S
                     ) -> Optional[threading.Thread]:
    """The watch thread (daemon=True): the first reading `first_s` after start, then one every `every_s`, until
    `stop` is set (stop_auth_watch, when the loop ends) or the daemon's status is "stopped". None when it is off."""
    if executor_auth.probe_off() or auth_watch_off():
        print(f"[QUEUE] 🛡 executor-auth watch: OFF ({AUTH_WATCH_VAR}=off or {executor_auth.PROBE_VAR}=off)")
        return None
    every = every_s or auth_watch_every()
    stop = stop or threading.Event()
    daemon._auth_watch_stop = stop
    tick = tick or auth_watch_tick

    def _loop():
        wait = first_s
        while not stop.wait(wait) and daemon.status != "stopped":
            try:
                tick()
            except Exception as e:   # never takes the daemon down
                print(f"[QUEUE] 🛡 executor-auth watch: reading failed ({e})")
            wait = every

    t = threading.Thread(target=_loop, daemon=True, name="executor-auth-watch")
    t.start()
    print(f"[QUEUE] 🛡 executor-auth watch: every {every}s — `claude auth status` (no live call); the first failure "
          f"is alerted at once ({AUTH_ALERT_NAME} + push), a reading with no verdict after one re-read "
          f"{auth_watch_confirm()}s later, {AUTH_WATCH_VAR}=off stops it")
    return t


def stop_auth_watch(daemon) -> None:
    """Ends the watch start_auth_watch began for `daemon` (nothing when none)."""
    stop = getattr(daemon, "_auth_watch_stop", None)
    if stop is not None:
        stop.set()


# [DAEMON-CLOCK-STEP-WATCH-1] S7-CORE-85 Lane ORCH2. 2026-12-15 the WSL wall clock stepped BACK ~0.8 s mid-gate after
# the 02:20 reboot (Lane RED: Medplum and docker stamps 14:40:51.517Z → 14:40:50.709Z); Medplum signs tokens
# not-before "now" with no tolerance, so the catch-up full gate's SIT afterAll was refused and the gate went BLOCKED —
# and nothing on the pipeline said the clock had moved: a lane found it by hand from service logs. A thread beside the
# loop (as the executor-auth watch) reads wall − monotonic every CLOCK_WATCH_EVERY_S; the monotonic clock is never
# stepped, so a drop of CLOCK_STEP_BACK_S or more is the wall clock stepping back. Each step: one log line, one
# record in state/clock-steps.json (newest CLOCK_STEPS_KEEP), one record-only owner alert `clock-step` an hour
# ([CLOCK-ALERT-HOURLY-1] S7-CORE-94: 3,332 alerts waited on 2026-12-22, one every 31 s; Gemma reads it; no toast).
# `status` line 1 says the newest step of the last CLOCK_STEP_SHOW_H hours; `status --json` carries
# them as `clock_steps`. A forward jump (host sleep / resume) is not a step back and is not said. Reads, never
# changes a verdict, a pause or a route. ORCH_CLOCK_WATCH=off: no thread.
CLOCK_WATCH_VAR = "ORCH_CLOCK_WATCH"
CLOCK_WATCH_EVERY_S = 5
CLOCK_STEP_BACK_S = 0.25
CLOCK_STEPS_NAME = "clock-steps.json"
CLOCK_STEPS_KEEP = 50
CLOCK_STEP_SHOW_H = 24
CLOCK_STEP_KIND = "clock-step"                    # owner_alert.KINDS / RECORD_ONLY_KINDS


def clock_steps_file() -> Path:
    """state/clock-steps.json, resolved per call like auth_alert_file()."""
    return ORCH_DIR / "state" / CLOCK_STEPS_NAME


def clock_offset(wall: Callable = time.time, mono: Callable = time.monotonic) -> float:
    """wall − monotonic, seconds: constant while the wall clock only runs; it drops by exactly a step back."""
    return wall() - mono()


def clock_step(prev: float, cur: float, wall_now: float) -> Optional[dict]:
    """The step back between two offsets, or None (no drop of CLOCK_STEP_BACK_S or more)."""
    back = prev - cur
    if back < CLOCK_STEP_BACK_S:
        return None
    after = datetime.fromtimestamp(wall_now)
    return {"at": after.isoformat(timespec="milliseconds"), "back_s": round(back, 3), "pid": os.getpid()}


def clock_step_text(s: dict) -> str:
    return (f"the wall clock stepped BACK {s['back_s']:.2f} s at {s['at']} (the monotonic clock did not) — a token "
            f"signed in that window is 'not yet valid' to a service with no clock tolerance (Medplum nbf); a gate "
            f"red in that window is environment, not product (rule #3: read it before calling it)")


def record_clock_step(s: dict) -> str:
    """Log line + state/clock-steps.json (newest CLOCK_STEPS_KEEP) + one record-only owner alert; what it did."""
    text = clock_step_text(s)
    print(f"[QUEUE] ⏱ CLOCK STEP: {text}")
    try:
        steps = clock_steps()
        steps.append(s)
        clock_steps_file().parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(clock_steps_file(), steps[-CLOCK_STEPS_KEEP:])
    except OSError as e:
        print(f"[QUEUE] could not write {clock_steps_file()}: {e}")
    # [CLOCK-ALERT-HOURLY-1] the key is the clock hour, so a restarted daemon keeps to one alert too
    return owner_push(CLOCK_STEP_KIND, f"Clock step: {text}. One alert an hour; the newest steps are in state/{CLOCK_STEPS_NAME}",
                      key=f"{CLOCK_STEP_KIND}:{str(s['at'])[:13]}")


def clock_steps() -> list:
    """The recorded steps, oldest first ([] when none or unreadable)."""
    try:
        got = json.loads(clock_steps_file().read_text())
    except (OSError, ValueError):
        return []
    return [x for x in got if isinstance(x, dict) and x.get("at")] if isinstance(got, list) else []


def clock_step_line(steps: list, now: Optional[datetime] = None) -> str:
    """The status segment: the newest step of the last CLOCK_STEP_SHOW_H hours and how many there were; '' when none."""
    now = now or datetime.now()
    recent = []
    for s in steps:
        try:
            if now - datetime.fromisoformat(str(s["at"])) <= timedelta(hours=CLOCK_STEP_SHOW_H):
                recent.append(s)
        except (ValueError, TypeError):
            continue
    if not recent:
        return ""
    s = recent[-1]
    more = f" ({len(recent)} in {CLOCK_STEP_SHOW_H} h)" if len(recent) > 1 else ""
    return f"⏱ clock stepped back {float(s.get('back_s') or 0):.2f} s at {str(s['at'])[5:19].replace('T', ' ')}{more}"


# [GATE-OVERLOAD-STATUS-1] (S7-CORE-85 Lane ORCH3): the gates record each OVERLOADED unit-gate run (orchestrator.py
# GATE-OVERLOAD-CLASSIFY-1) and each re-gate's serial re-run (GATE-OVERLOAD-RERUN-1) in sit-archive/overload-runs.json.
# `status` line 1 says how many in the last OVERLOAD_SHOW_H hours and how the re-runs ended; `status --json` carries
# `overload_runs`. Read-only.
OVERLOAD_RUNS_FILE = "overload-runs.json"          # == orchestrator.OVERLOAD_RUNS_FILE (test-asserted)
OVERLOAD_SHOW_H = 24


def overload_runs_file() -> Path:
    """sit-archive/overload-runs.json, resolved per call like clock_steps_file()."""
    return ORCH_DIR / "sit-archive" / OVERLOAD_RUNS_FILE


def overload_runs() -> list:
    """The recorded runs, oldest first ([] when none or unreadable)."""
    try:
        got = json.loads(overload_runs_file().read_text())
    except (OSError, ValueError):
        return []
    return [x for x in got if isinstance(x, dict) and x.get("at")] if isinstance(got, list) else []


def overload_summary(runs: list, now: Optional[datetime] = None) -> dict:
    """{hours, overloaded, route, full_gate, reruns: {passed, failed, unmeasurable}, pending} over the last
    OVERLOAD_SHOW_H hours; `pending` = re-run requests not yet used, whenever recorded."""
    now = now or datetime.now()
    recent = []
    for r in runs:
        try:
            if now - datetime.fromisoformat(str(r["at"])) <= timedelta(hours=OVERLOAD_SHOW_H):
                recent.append(r)
        except (ValueError, TypeError):
            continue
    hot = [r for r in recent if r.get("kind") in ("route", "full-gate")]
    reruns = [r for r in recent if r.get("kind") == "rerun"]
    return {"hours": OVERLOAD_SHOW_H, "overloaded": len(hot),
            "route": sum(1 for r in hot if r.get("kind") == "route"),
            "full_gate": sum(1 for r in hot if r.get("kind") == "full-gate"),
            "reruns": {k: sum(1 for r in reruns if r.get("result") == k) for k in ("passed", "failed", "unmeasurable")},
            "pending": sum(1 for r in runs if (r.get("request") or {}).get("used") is False)}


def overload_line(summary: dict) -> str:
    """The status segment; '' when nothing was OVERLOADED or re-run in the window and no request waits."""
    rr = summary.get("reruns") or {}
    n_rr = sum(rr.values())
    if not summary.get("overloaded") and not n_rr and not summary.get("pending"):
        return ""
    s = f"🏋 overloaded gate runs: {summary.get('overloaded', 0)} in {summary.get('hours', OVERLOAD_SHOW_H)} h"
    if n_rr:
        s += f" (re-runs: {rr.get('passed', 0)} passed, {rr.get('failed', 0)} failed" + (
            f", {rr['unmeasurable']} unmeasurable" if rr.get("unmeasurable") else "") + ")"
    if summary.get("pending"):
        s += f" · {summary['pending']} re-run waiting for its re-check"
    return s


def start_clock_watch(daemon, every_s: Optional[float] = None, wall: Callable = time.time,
                      mono: Callable = time.monotonic, stop: Optional[threading.Event] = None
                      ) -> Optional[threading.Thread]:
    """The clock watch thread (daemon=True), until `stop` is set (stop_clock_watch) or the daemon's status is
    "stopped". None when ORCH_CLOCK_WATCH=off."""
    if os.environ.get(CLOCK_WATCH_VAR, "").strip().lower() == "off":
        print(f"[QUEUE] ⏱ clock watch: OFF ({CLOCK_WATCH_VAR}=off)")
        return None
    every = every_s or CLOCK_WATCH_EVERY_S
    stop = stop or threading.Event()
    daemon._clock_watch_stop = stop
    prev = [clock_offset(wall, mono)]

    def _loop():
        while not stop.wait(every) and daemon.status != "stopped":
            try:
                cur = clock_offset(wall, mono)
                s = clock_step(prev[0], cur, wall())
                prev[0] = cur
                if s is not None:
                    record_clock_step(s)
            except Exception as e:   # never takes the daemon down
                print(f"[QUEUE] ⏱ clock watch: reading failed ({e})")

    t = threading.Thread(target=_loop, daemon=True, name="clock-step-watch")
    t.start()
    print(f"[QUEUE] ⏱ clock watch: every {every}s — a wall-clock step back of {CLOCK_STEP_BACK_S}s or more is logged, "
          f"recorded in state/{CLOCK_STEPS_NAME} and alerted (record only); {CLOCK_WATCH_VAR}=off stops it")
    return t


def stop_clock_watch(daemon) -> None:
    """Ends the watch start_clock_watch began for `daemon` (nothing when none)."""
    stop = getattr(daemon, "_clock_watch_stop", None)
    if stop is not None:
        stop.set()


# [OUTAGE-PUSH-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-3; Kanban 2248; George 2026-12-22 09:22 ET "yes",
# D-S7CORE92-15). 2026-12-22 the laptop's WSL went away at 01:58 and came back 08:41: ms1 died in its SIT gate, the 02:30
# nightly was missed, two routes waited about 7 h, and the one alert was a record nobody read. A thread beside the loop
# writes state/daemon-heartbeat.json every HEARTBEAT_EVERY_S. A start whose last beat is more than OUTAGE_GAP_S old:
#  · pushes ONE alert (owner_alert kind `outage`: record + desktop toast, and notify_slack, the only path to a phone this
#    repo has; it says "not sent" while no webhook is configured) naming the gap, the routes that died and a missed nightly;
#  · keeps a pause George or a safety stop set before the gap, under its own name (a start would rename it
#    start:queue-non-empty, or drop it with an empty queue);
#  · resumes the queue only when resume_refusal() finds nothing against it: the daemon was running and not paused by
#    both its last beat and queue-state.json, the machine itself went away (another boot id: a daemon somebody stopped is
#    not an outage), and no KILL, STOP marker, unread pause request, red-on-main, dead route's dirty tree, red last route,
#    count at the cap, or route that already died in the outage before this one.
# No heartbeat file (the first start after the merge): nothing. A gap under 30 min starts as before; a route that died
# in it is pushed as `route-died`. OUTAGE_PUSH=off: no beat, no alert, no kept pause, no resume.
OUTAGE_VAR = "OUTAGE_PUSH"                       # == owner_alert.OUTAGE_VAR (test-asserted)
OUTAGE_GAP_S = 30 * 60
HEARTBEAT_EVERY_S = 60
HEARTBEAT_NAME = "daemon-heartbeat.json"
OUTAGE_LAST_NAME = "outage-last.json"
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")


def outage_off() -> bool:
    return os.environ.get(OUTAGE_VAR, "").strip().lower() == "off"


def heartbeat_file() -> Path:
    """state/daemon-heartbeat.json, resolved per call like clock_steps_file()."""
    return ORCH_DIR / "state" / HEARTBEAT_NAME


def outage_last_file() -> Path:
    return ORCH_DIR / "state" / OUTAGE_LAST_NAME


def boot_id() -> str:
    try:
        return BOOT_ID.read_text().strip()
    except OSError:
        return ""


def beat(daemon, now: Optional[datetime] = None) -> None:
    """One heartbeat of the running daemon; nothing before run_loop made this object the daemon."""
    if not daemon.is_daemon:
        return
    heartbeat_file().parent.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(heartbeat_file(), {
        "at": (now or datetime.now()).isoformat(timespec="seconds"), "pid": os.getpid(), "boot_id": boot_id(),
        "daemon_status": daemon.status, "paused_reason": daemon.paused_reason,
        "batch": (daemon.current_batch or {}).get("file")})
    note = getattr(daemon, "_note_awake", None)              # [NIGHTLY-MISSED-SAID-1]
    if note is not None:
        note(now or datetime.now())


def start_heartbeat(daemon, every_s: Optional[float] = None, stop: Optional[threading.Event] = None
                    ) -> Optional[threading.Thread]:
    """Reads the last daemon's beat for run_loop (`daemon.prior_beat`), then beats until the loop ends."""
    if outage_off():
        print(f"[QUEUE] 💓 heartbeat: OFF ({OUTAGE_VAR}=off) — an outage is not told and nothing resumes by itself")
        try:
            heartbeat_file().unlink(missing_ok=True)   # a beat left behind would read as one long outage later
        except OSError:
            pass
        return None
    daemon.prior_beat = _read_json(heartbeat_file())
    every, stop = every_s or HEARTBEAT_EVERY_S, stop or threading.Event()
    daemon._heartbeat_stop = stop

    def _loop():
        while daemon.status != "stopped":
            try:
                beat(daemon)
            except Exception as e:   # never takes the daemon down
                print(f"[QUEUE] 💓 heartbeat not written ({e})")
            step = getattr(daemon, "_own_state_step", None)      # [STATE-FILE-OWNER-1] also while a route or gate runs
            if step is not None:
                step()
            if stop.wait(every if daemon.is_daemon else min(every, 1)):
                return

    t = threading.Thread(target=_loop, daemon=True, name="daemon-heartbeat")
    t.start()
    return t


def stop_heartbeat(daemon) -> None:
    stop = getattr(daemon, "_heartbeat_stop", None)
    if stop is not None:
        stop.set()


def outage_since(prior_beat, now: datetime) -> Optional[datetime]:
    """When the last daemon was last seen, if that is more than OUTAGE_GAP_S ago; None otherwise or with no beat."""
    if outage_off() or not isinstance(prior_beat, dict):
        return None
    try:
        at = datetime.fromisoformat(str(prior_beat.get("at")))
        return at if (now - at).total_seconds() > OUTAGE_GAP_S else None
    except (ValueError, TypeError):
        return None


def outage_kept_pause(prior: dict, req: dict) -> Optional[str]:
    """The pause an outage may not lose: George's (`operator`, or a pause request no daemon read) or a safety stop."""
    reason = str(prior.get("paused_reason") or "")
    if prior.get("daemon_status") == "paused" and (reason == "operator" or owner_stop(reason)):
        return reason
    ack = prior.get("control_ack")
    if req.get("action") == "pause" and isinstance(req.get("id"), int) and req["id"] > (ack if isinstance(ack, int) else 0):
        return "operator"
    return None


# [EXECUTOR-DEFAULT-1] S7-CORE-16 · D-S7CORE15-01. A brief with no `#!queue model=… effort=…` header
# runs canon_assert's one default, or TONI_MODEL / TONI_EFFORT set at daemon start. queue-state.json
# persists the model/effort a daemon ran with, but a later daemon never APPLIES them: no command an
# operator runs sets them, so a persisted value only records what an earlier daemon ran with — the
# way claude-fable-5-1 outlived its default across restarts (LESSONS S7-CORE-14 L-8). The default
# wins; the difference is reported once at start.
EXECUTOR_KEYS = ("model", "effort")


def _executor_of(state: dict) -> dict:
    """The model/effort in a persisted state's `config` — {} when there are none."""
    cfg = state.get("config")
    return {k: cfg[k] for k in EXECUTOR_KEYS if k in cfg} if isinstance(cfg, dict) else {}


def executor_default_line(persisted: dict, config: dict, env) -> str:
    """[EXECUTOR-DEFAULT-1] the one `🛡 executor-default:` line a daemon start prints: what a brief
    with no header fires with, where that came from, and any persisted value it did not use."""
    default = {"model": DEFAULT_EXECUTOR_MODEL, "effort": DEFAULT_EXECUTOR_EFFORT}

    def _pair(values: dict, keys) -> str:   # `claude-x effort=y`, naming only `keys`
        return " ".join(values[k] if k == "model" else f"{k}={values[k]}" for k in keys)

    from_env = [f"{EXECUTOR_ENV[k]}={env[EXECUTOR_ENV[k]]}" for k in EXECUTOR_KEYS if env.get(EXECUTOR_ENV[k])]
    using = (f"using {_pair(config, EXECUTOR_KEYS)} ("
             + (f"{', '.join(from_env)} set at daemon start" if from_env else "the default") + ")")
    stale = [k for k in EXECUTOR_KEYS if k in persisted and persisted[k] != default[k]]
    if not stale:
        return f"🛡 executor-default: {using}"
    return (f"🛡 executor-default: persisted {_pair(persisted, stale)} ≠ default {_pair(default, stale)} "
            f"— {using}; the persisted value is not applied (no command sets it — it records what an "
            f"earlier daemon ran with, L-8)")


# [ORCH-LEAN-GATE-1] (D-S7CORE54-77; WASTE-REPORT 2026-11-16: xhigh cost 2.2 h a week, no measured outcome gain) a
# header's `effort=xhigh` is honoured only when the brief's `## Executor:` line names xhigh and gives its reason
# (`Why:`, D-S7CORE35-09: safety, clinical-logic or privacy routes); otherwise the route fires at high, said in one line.
XHIGH_REASON_RE = re.compile(r"^##\s*Executor:[^\n]*\bxhigh\b[^\n]*\bWhy:\s*\S", re.MULTILINE | re.IGNORECASE)


def header_effort(path, effort: str) -> tuple:
    """(the effort the route fires with, the line saying a downgrade, or None)."""
    if str(effort).strip().lower() != "xhigh":
        return effort, None
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if XHIGH_REASON_RE.search(text):
        return effort, None
    return "high", (f"[QUEUE] effort: {Path(path).name} asks effort=xhigh with no `## Executor: … xhigh … Why: …` "
                    f"line — fired at high (ORCH-LEAN-GATE-1, D-S7CORE35-09)")


# [ORCH-YORSIE-SAFETY-1] S7-CORE-17 · Yorsie PDLC plan Phase 0. A brief names its repo in its `#!queue repo=…`
# header or it is refused: moved to queue/failed/ with this reason, nothing fired, and the queue goes on.
# There is no daemon default — QUEUE_REPO and a persisted `config.repo` (the old "else clinical-mp") are
# not read; a start reports any it found.
NO_REPO_REFUSAL = "no repo= in #!queue header — refused, nothing fired"


def repo_rule_line(persisted_repo, env) -> str:
    """[ORCH-YORSIE-SAFETY-1] the one `🛡 repo:` line a daemon start prints: the rule, and any old
    default this daemon found and does not apply."""
    old = ([f"queue-state.json repo={persisted_repo}"] if persisted_repo else []) + (
        [f"QUEUE_REPO={env['QUEUE_REPO']}"] if env.get("QUEUE_REPO") else [])
    return ("🛡 repo: a brief names its repo in its `#!queue repo=…` header; one that names none is refused to "
            "failed/, nothing fired" + (f" — {', '.join(old)} not applied (no default repo)" if old else ""))


# [CONFIG-TRUTH-1] S7-CORE-16 · route 67 "Found and left". update_config answered {"ok": True} for every
# key in config and assigned only three, so `model` was "set" and nothing changed. The three a command
# can set, each with its parser; every other key is refused and the refusal says where it comes from.
# A value that does not parse is refused, never coerced — bool("false") is True.
def _parse_count(value) -> Optional[int]:
    """A non-negative integer, given as an int or its decimal string; None for anything else."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value >= 0 else None
    s = value.strip() if isinstance(value, str) else ""
    return int(s) if s.isascii() and s.isdigit() else None


def _parse_flag(value) -> Optional[bool]:
    """True/False, given as a bool or as `true`/`false` in any case; None for anything else."""
    if isinstance(value, bool):
        return value
    return {"true": True, "false": False}.get(value.strip().lower()) if isinstance(value, str) else None


SETTABLE_CONFIG = {"max_consecutive": (_parse_count, "a non-negative integer"),
                   "cooldown_seconds": (_parse_count, "a non-negative integer"),
                   "stop_on_failure": (_parse_flag, "true or false")}
UNSETTABLE_CONFIG = {
    k: (f"one default in the repo (canon_assert's DEFAULT_EXECUTOR_{k.upper()}, or {EXECUTOR_ENV[k]} at daemon "
        f"start); a brief's `#!queue {k}=…` header overrides it (EXECUTOR-DEFAULT-1)") for k in EXECUTOR_KEYS}
UNSETTABLE_CONFIG.update({
    "repo": ("a brief names its repo in its `#!queue repo=…` header; one that names none is refused to "
             "queue/failed/ and nothing fires — there is no default repo (ORCH-YORSIE-SAFETY-1)"),
    "timeout_seconds": ("queue_daemon.py derives each route's wall from its brief (ORCH-CAPACITY-1 C4): the route "
                        "timeout orchestrator.py resolves (180-minute cap) + the repo's gate budget "
                        "(admission.gate_budget_s in config/repos.yaml, else the sum of its gate timeouts) + "
                        "admission.ROUTE_WALL_SLACK_S; a persisted value is not applied"),
})


def parse_config(key, value) -> tuple:
    """(value, None) for a settable key and a value that parses; (None, error) for anything else."""
    if key not in SETTABLE_CONFIG:
        why = UNSETTABLE_CONFIG.get(key, f"not a config key (settable: {', '.join(SETTABLE_CONFIG)})")
        return None, f"{key} is not settable by command: {why}"
    parse, what = SETTABLE_CONFIG[key]
    parsed = parse(value)
    return (parsed, None) if parsed is not None else (None, f"{key}: {value!r} is not {what}; nothing changed")


def _pid_alive(pid) -> Optional[bool]:
    """True / False / None, where None is "exists but not ours to signal" and counts as ALIVE — the
    safe direction. orchestrator._pid_alive's rule, restated: importing orchestrator writes a log."""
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


def _marker_slug(repo_name) -> str:
    """A repo name as its lock file names it — orchestrator._marker_repo_slug's rule, restated for the
    same reason _pid_alive is: importing orchestrator writes a log."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(repo_name or "").strip()).strip("-.")
    return slug or "unknown"


# [DAEMON-STALE-CODE-1] (Kanban 2644; L-892, L-949; George 2026-12-25 20:31 ET Q98-44; S7-CORE-99 Lane OR101; RA-3: only words): a
# merge into this repo is in force for the daemon only after its next start; BRT1 was on main for 2 h 46 min while the old code
# closed a row wrongly. The daemon records at its start the commit it was started from; `status` names it beside main, and which of
# its own files differ. Files a route starts anew (orchestrator.py, prefire's own command, scripts/) are in force at once.
DAEMON_OWNED_KEYS += ("code",)
CODE_FILES = ("queue_daemon.py", "prefire.py", "canon_assert.py", "admission.py", "agentic_pin.py", "ask_lint.py", "executor_auth.py",
              "owner_alert.py", "rate_limiter.py", "repo_config.py", "slack_notify.py")


def _code_git(*args: str) -> Optional[str]:
    """git's answer, None when there is none. It feeds words only, so nothing that breaks in it may keep the daemon's loop from starting."""
    try:
        r = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), *args], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:                    # noqa: BLE001 — no git, no answer in time, no process at all: not recorded, `status` says so
        return None


def code_commit() -> Optional[str]:
    """The commit this process's files stand at: HEAD, with a '+' when one of CODE_FILES differs from it. None: no git."""
    sha = _code_git("rev-parse", "HEAD")
    if not sha:
        return None
    return sha + ("+" if _code_git("diff", "--name-only", "HEAD", "--", *CODE_FILES) else "")


def code_state(st: dict, git: Callable = _code_git) -> dict:
    """{"runs", "main", "stale": [the daemon's own files that differ], "words"}; `words` is '' when it runs what is on main."""
    runs, main_sha = st.get("code"), git("rev-parse", "refs/heads/main")
    out = {"runs": runs, "main": main_sha, "stale": [], "words": ""}
    if not isinstance(runs, str) or not runs or not main_sha:
        if st.get("daemon_status") and main_sha:
            out["words"] = "code: the daemon did not record what it runs (it was started before DAEMON-STALE-CODE-1), main is %s" % main_sha[:8]
        return out
    sha = runs.rstrip("+")
    if sha != main_sha:
        diff = git("diff", "--name-only", sha, main_sha, "--", *CODE_FILES)
        out["stale"] = sorted(diff.split()) if diff else []
        if diff is None:
            out["words"] = "code: the daemon runs %s, main is %s; what differs cannot be read" % (sha[:8], main_sha[:8])
        elif out["stale"]:
            out["words"] = "code: the daemon runs %s, main is %s; %s in force from its next start" % (sha[:8], main_sha[:8], ", ".join(out["stale"]))
    if runs.endswith("+"):
        out["words"] = (out["words"] + "; " if out["words"] else "code: ") + "it was started from files that were in no commit"
    return out


def status_line(st: dict) -> str:
    """P-PAUSE: the first line `status` prints — the three fields a human needs, from the file."""
    pid = st.get("pid")
    who = ("pid not recorded — a daemon started before QUEUE-PAUSE-OPAQUE" if pid is None
           else f"pid {pid} {'DEAD' if _pid_alive(pid) is False else 'alive'}")
    # [ORCH-CAPACITY-1] C1: a running daemon that admission is holding says why, on this line.
    waiting = f" | waiting: {st['waiting']}" if st.get("waiting") and st.get("daemon_status") == "running" else ""
    return (f"daemon_status={st.get('daemon_status') or '-'} paused_reason={st.get('paused_reason') or '-'} "
            f"paused_at={st.get('paused_at') or '-'} | {who} | updated_at={st.get('updated_at') or '-'}{waiting}")


# [QUEUE-WAIT-RECORD-1] S7-CORE-83 Lane B (prefire QUEUE-WAIT-1 says why): `enqueue` notes when each brief entered
# queue/ in state/queue-enqueued.json (names no longer queued are dropped), and `status` names the briefs queued
# past the floor. Never raises; a failure is one line and the enqueue stands.
def record_enqueued(name: str, now: Optional[datetime] = None) -> Optional[str]:
    """[QUEUE-WAIT-RECORD-1] None when recorded; else why not (the enqueue is unaffected)."""
    try:
        f = prefire.queue_enqueued_file(QUEUE_DIR)
        live = {p.name for p in QUEUE_DIR.glob("*.md")} if QUEUE_DIR.is_dir() else set()
        rec = {k: v for k, v in prefire.queue_enqueued(QUEUE_DIR).items() if k in live}
        rec[name] = (now or datetime.now()).isoformat(timespec="seconds")
        f.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(f, rec)
        return None
    except Exception as e:
        return f"enqueue time not recorded ({e})"


def queue_wait_line(waits: list) -> str:
    """[QUEUE-WAIT-RECORD-1] the status segment for briefs queued past the floor; '' when none."""
    if not waits:
        return ""
    return (f"⏳ queued >= {prefire.queue_wait_min()} min: "
            + ", ".join(f"{w['file']} {w['waited_min']} min" for w in waits))


# [QUEUE-DRY-LINE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-3; George 2026-12-16 09:42 ET "agree with the rest of
# the recs"): the queue ran dry for hours and nobody saw it until George asked (12-14 ~4.1 h of 11 h; 12-15 18:44 →
# 02:30 ~7¾ h). The daemon records `idle_since` (queue-state.json) when nothing is queued and nothing fires, and clears
# it when a brief is queued or fires; at QUEUE_DRY_SLIP_MIN minutes dry it runs the Kanban census once
# (scripts/kanban_census.py --quiet --cache, bounded) and keeps its answer as `dry_census`. A spell of a minute or more
# is appended to state/queue-dry-spells.json when it ends (newest QUEUE_DRY_KEEP). `status` line 1 LEADS with
# "🏜 queue dry N min" (· next authorable: <row>, — author now at ≥ 30 min) while the daemon's record says dry and the
# queue still is; scripts/opx5.py counts spells > 30 min with authorable work as Gemma slips. ORCH_QUEUE_DRY=off: none
# of it. No new process: the daemon's own loop and one bounded census call.
QUEUE_DRY_VAR = "ORCH_QUEUE_DRY"
QUEUE_DRY_SPELLS_NAME = "queue-dry-spells.json"
QUEUE_DRY_KEEP = 200
QUEUE_DRY_SLIP_MIN = 30
QUEUE_DRY_CENSUS_TIMEOUT_S = 120
# [QUEUE-DRY-AUTHOR-ALERT-1] S7-CORE-88 Lane OR2 (weekly retro 12-11 → 12-18 fix 2, ~10.6 idle h; L-791, L-800, L-808,
# L-846): the status line said "author now" and nobody read it. When the census at QUEUE_DRY_SLIP_MIN finds authorable
# work while the same spell is still open, one owner alert (kind queue-dry, record only — Gemma's step, never a toast
# for George), keyed on the spell, names the next row; `owner_alert.py pending` exits 1 and `owner_alert.py wait`
# returns on it. ORCH_QUEUE_DRY_ALERT=off: no alert (the line and the record stay).
QUEUE_DRY_ALERT_VAR = "ORCH_QUEUE_DRY_ALERT"
QUEUE_DRY_ALERT_KIND = "queue-dry"


def queue_dry_alert_on() -> bool:
    return os.environ.get(QUEUE_DRY_ALERT_VAR, "").strip().lower() != "off"


def queue_dry_alert_text(since: str, now: datetime, census: dict) -> str:
    """[QUEUE-DRY-AUTHOR-ALERT-1] one line: how long dry, how much is authorable, the next row, what to do."""
    try:
        mins = max(0, int((now - datetime.fromisoformat(since)).total_seconds() // 60))
    except (TypeError, ValueError):
        mins = "?"
    return (f"Queue dry since {str(since)[11:16]} ({mins} min) with {census.get('authorable')} authorable on the "
            f"Kanban; next {census.get('next') or '?'} — author and enqueue now (rule #11; "
            f"`python3 scripts/kanban_census.py`)")


# [QUEUE-EMPTY-AFTER-RED-1] S7-CORE-102 (Kanban 2850; DR-2026-12-27-5; George 2026-12-30 10:47 ET "all recs", D-S7CORE101-10).
# A build that ended red was said only on the daemon's own output: the queue then lay empty while the next cleared brief sat in
# a lane. Now a red is one line in state/main-session-alerts.log at once, and one record-only owner alert (build-red) unless
# another alert tells of the same red already (safety-parked, a build out of time, a stop only George lifts). While the queue
# then stays empty and a lane holds a cleared brief or a mend, "QUEUE EMPTY n min after <route> red" is written there every
# EMPTY_AFTER_RED_MIN minutes until something is queued or built; its owner alert (queue-empty) is one at a time: a new
# one only after the last was acknowledged. Read only: nothing is queued, resumed or fired. ORCH_EMPTY_AFTER_RED=off: none of it.
EMPTY_AFTER_RED_VAR = "ORCH_EMPTY_AFTER_RED"
EMPTY_AFTER_RED_MIN = 10
MAIN_ALERTS_NAME = "main-session-alerts.log"
MAIN_ALERTS_KEEP = 500                               # lines
BUILD_RED_KIND, QUEUE_EMPTY_KIND = "build-red", "queue-empty"
CLEARED_MAX_AGE_D = 7


def empty_after_red_on() -> bool:
    return os.environ.get(EMPTY_AFTER_RED_VAR, "").strip().lower() != "off"


def tell_main_session(text: str, now: Optional[datetime] = None) -> None:
    """One line at the end of state/main-session-alerts.log, the newest MAIN_ALERTS_KEEP kept. Never raises."""
    line = f"{(now or datetime.now()).isoformat(timespec='seconds')} {' '.join(str(text).split())}"
    print(f"[QUEUE] 📣 {line}")
    f = ORCH_DIR / "state" / MAIN_ALERTS_NAME
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as h:
            h.write(line + "\n")
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) > MAIN_ALERTS_KEEP + 100:
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text("\n".join(lines[-MAIN_ALERTS_KEEP:]) + "\n", encoding="utf-8")
            os.replace(tmp, f)
    except OSError as e:
        print(f"[QUEUE] could not write {f}: {e}")


def _lane_cleared(lane: Path) -> Optional[str]:
    """The brief of a lane that was cleared and is nowhere in queue/: its GOSHA names the patch as it is, no NOFULL holds it."""
    go = lane / "GOSHA"
    if (lane / "NOFULL").exists() or datetime.now().timestamp() - go.stat().st_mtime > CLEARED_MAX_AGE_D * 86400:
        return None
    spec = json.loads((lane / "route.json").read_text(encoding="utf-8"))
    sha = hashlib.sha256(Path(os.path.expanduser(spec["patch"])).read_bytes()).hexdigest()
    ok = go.read_text(encoding="utf-8").split()[:1] == [sha] and not _brief_in_queue(str(spec["brief"]))
    return re.sub(r"\.md$", "", str(spec["brief"])) if ok else None


def ready_in_lanes(red_at: Optional[datetime]) -> list:
    """What could fill the queue: ['lane-X: <stem> is cleared', 'lane-Y: READY-Z.md, written after the red']. Reads only."""
    out = []
    try:
        lanes = sorted(p for p in (ORCH_DIR.parent / "_eos").glob("*/lane-*") if p.is_dir())
    except OSError:
        return []
    for lane in lanes:
        try:
            stem = _lane_cleared(lane)
            if stem:
                out.append(f"{lane.name}: {stem} is cleared")
        except (OSError, ValueError, KeyError, TypeError):      # no GOSHA, no spec, no patch: nothing cleared there
            pass
        try:
            out += [f"{lane.name}: {f.name}, written after the red" for f in sorted(lane.glob("READY-*.md"))
                    if red_at is not None and f.stat().st_mtime > red_at.timestamp()]
        except OSError:
            continue
    return out


def queue_dry_on() -> bool:
    return os.environ.get(QUEUE_DRY_VAR, "").strip().lower() != "off"


def queue_dry_spells_file() -> Path:
    return ORCH_DIR / "state" / QUEUE_DRY_SPELLS_NAME


def queue_dry_spells() -> list:
    """[QUEUE-DRY-LINE-1] the recorded spells, oldest first ([] when none or unreadable)."""
    try:
        got = json.loads(queue_dry_spells_file().read_text())
    except (OSError, ValueError):
        return []
    return [x for x in got if isinstance(x, dict) and x.get("start")] if isinstance(got, list) else []


def queue_is_dry(st: dict) -> bool:
    """[QUEUE-DRY-LINE-1] nothing queued in queue/*.md and nothing firing (current or side batch)."""
    if not isinstance(st, dict) or st.get("current_batch") or st.get("side_batch"):
        return False
    return not (QUEUE_DIR.is_dir() and any(f.is_file() for f in QUEUE_DIR.glob("*.md")))


def dry_census_parse(out: str) -> dict:
    """[QUEUE-DRY-LINE-1] kanban_census --quiet's counts and next line → {authorable, next}; authorable None when the
    counts are not there."""
    nums = {k: int(v) for k, v in re.findall(r"^(enqueue|author): (\d+)$", out or "", re.M)}
    nxt = re.search(r"^next: (row \d+ `[^`]+`)", out or "", re.M)
    return {"authorable": (nums["enqueue"] + nums["author"]) if {"enqueue", "author"} <= set(nums) else None,
            "next": nxt.group(1) if nxt else None}


def dry_census_run() -> dict:
    """[QUEUE-DRY-LINE-1] one bounded census read; {at, authorable, next[, why]}. Never raises."""
    at = datetime.now().isoformat(timespec="seconds")
    try:
        p = subprocess.run([sys.executable, str(ORCH_DIR / "scripts" / "kanban_census.py"), "--quiet", "--cache"],
                           cwd=str(ORCH_DIR), capture_output=True, text=True, timeout=QUEUE_DRY_CENSUS_TIMEOUT_S)
        got = dry_census_parse(p.stdout or "")
        if got["authorable"] is None:
            got["why"] = f"census exit {p.returncode}: {((p.stdout or '') + (p.stderr or '')).strip()[-160:]}"
        return {"at": at, **got}
    except (OSError, subprocess.SubprocessError) as e:
        return {"at": at, "authorable": None, "next": None, "why": f"census not run ({e})"}


def queue_dry_minutes(st: dict, now: Optional[datetime] = None) -> Optional[int]:
    """[QUEUE-DRY-LINE-1] whole minutes dry per the daemon's record, or None: no record, the queue not dry now, or the
    recording daemon dead."""
    since = st.get("idle_since") if isinstance(st, dict) else None
    if not since or not queue_dry_on() or not queue_is_dry(st) or _pid_alive(st.get("pid")) is False:
        return None
    try:
        return max(0, int(((now or datetime.now()) - datetime.fromisoformat(str(since))).total_seconds() // 60))
    except (TypeError, ValueError):
        return None


def queue_dry_line(st: dict, now: Optional[datetime] = None) -> str:
    """[QUEUE-DRY-LINE-1] the segment that leads status line 1; '' when not dry for a minute."""
    m = queue_dry_minutes(st, now)
    if m is None or m < 1:
        return ""
    seg = f"🏜 queue dry {m} min"
    c = st.get("dry_census") if isinstance(st.get("dry_census"), dict) else {}
    if c.get("authorable"):
        seg += f" · next authorable: {c.get('next') or '?'} ({c['authorable']} on the Kanban)"
    elif c and c.get("authorable") is None:
        seg += " · next authorable: not measured"
    if m >= QUEUE_DRY_SLIP_MIN:
        seg += f" — ≥ {QUEUE_DRY_SLIP_MIN} min: author and enqueue now (rule #11)"
    return seg


# [LANE-STRANDED-LINE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-1; George 2026-12-16 09:42 ET "agree with the rest
# of the recs"): Lane L3's SAFETY route FL4 stopped at `finish_route.py --dry` 12-15 18:3x and was never enqueued; the
# queue sat empty ~7¾ h with nothing saying a route was waiting. scripts/finish_route.py appends each stage it passes to
# ~/_eos/<session>/finish-stages.jsonl (and one line to the session log). The nightly full gate's pre-step (and
# `queue_daemon.py stranded`) reads every ~/_eos/*/finish-stages.jsonl changed in the last STRANDED_MAX_AGE_H hours,
# takes each (lane, brief)'s last stage, and lists those short of `enqueued`, older than STRANDED_AFTER_H hours and whose
# brief is nowhere in queue/ (queued, done, failed, held) into state/stranded-lanes.json; `status` line 1 then leads
# with "⚠ stranded: <lane> <stem> at <stage> since <t>". Nothing is enqueued: Gemma fires it. ORCH_STRANDED=off: none.
STRANDED_VAR = "ORCH_STRANDED"
STRANDED_AFTER_H = 2
STRANDED_MAX_AGE_H = 72
FINISH_STAGES_NAME = "finish-stages.jsonl"          # == finish_route.STAGES_NAME (test-asserted)
FINISH_STAGE_DONE = "enqueued"
STRANDED_NAME = "stranded-lanes.json"


def stranded_on() -> bool:
    return os.environ.get(STRANDED_VAR, "").strip().lower() != "off"


def stranded_file() -> Path:
    return ORCH_DIR / "state" / STRANDED_NAME


def _brief_in_queue(name: str) -> bool:
    """[LANE-STRANDED-LINE-1] the brief file is anywhere under queue/ (queued, done, failed, held/**)."""
    if not name or not QUEUE_DIR.is_dir():
        return False
    return (QUEUE_DIR / name).exists() or any(QUEUE_DIR.glob(f"**/{name}"))


# [FINISH-RED-WAKE-1] S7-CORE-88 Lane OR2 (dream DR-2026-12-18-3, L-680; retro 12-11 → 12-18 §4 4.7 h): PSV2T's chained
# finish went red at step 1 21:43 and was seen at the 22:08 tick; PSV4T's at 00:31, seen 00:41 — the queue sat dry
# 45 + 20 min. A last stage `red at step N` / `dry red at step N` / `blocked at step N` with no later stage for
# FINISH_RED_AFTER_MIN minutes is stranded (other stages keep STRANDED_AFTER_H). The daemon scans every
# FINISH_RED_SCAN_EVERY_S (first scan one period after it starts), writes state/stranded-lanes.json (status line 1
# leads with it) and pushes one record-only owner alert (kind finish-red) per red, keyed on its stage line.
# Nothing is re-run or enqueued: Gemma fixes or re-cuts it. ORCH_FINISH_RED_WAKE=off: none of it (reds wait 2 h).
FINISH_RED_WAKE_VAR = "ORCH_FINISH_RED_WAKE"
FINISH_RED_AFTER_MIN = 15
FINISH_RED_SCAN_EVERY_S = 300
FINISH_RED_KIND = "finish-red"
FINISH_RED_STAGE = re.compile(r"^(?:dry )?(?:red|blocked) at step ")
_FINISH_RED_CLOCK = time.monotonic       # bound at import: tests swap queue_daemon.time for a stub with sleep only


def finish_red_wake_on() -> bool:
    return os.environ.get(FINISH_RED_WAKE_VAR, "").strip().lower() != "off"


def finish_red_key(e: dict) -> str:
    return f"{FINISH_RED_KIND}:{e.get('session')}:{e.get('lane')}:{e.get('brief')}:{e.get('at')}"


def finish_red_text(e: dict, now: datetime) -> str:
    """[FINISH-RED-WAKE-1] one line: which lane's finish stopped where, how long ago, what to do."""
    try:
        mins = max(0, int((now - datetime.fromisoformat(str(e.get("at")))).total_seconds() // 60))
    except (TypeError, ValueError):
        mins = "?"
    return (f"Finish stopped {mins} min ago with no later stage: {stranded_text(e)} (session {e.get('session')}) — "
            f"read its finish log, fix or re-cut, and re-run scripts/finish_route.py (rule #11)")


def stranded_scan(now: Optional[datetime] = None) -> list:
    """[LANE-STRANDED-LINE-1] [{session, lane, brief, stage, at}] — read-only."""
    now = now or datetime.now()
    out = []
    try:
        files = sorted((ORCH_DIR.parent / "_eos").glob("*/" + FINISH_STAGES_NAME))
    except OSError:
        return []
    for f in files:
        try:
            if now.timestamp() - f.stat().st_mtime > STRANDED_MAX_AGE_H * 3600:
                continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        last = {}
        for line in lines:
            try:
                e = json.loads(line)
                last[(str(e["lane"]), str(e["brief"]))] = e
            except (ValueError, KeyError, TypeError):
                continue
        for (lane, brief), e in sorted(last.items()):
            if e.get("stage") == FINISH_STAGE_DONE:
                continue
            try:
                age_h = (now - datetime.fromisoformat(str(e.get("at")))).total_seconds() / 3600
            except (TypeError, ValueError):
                continue
            after_h = (FINISH_RED_AFTER_MIN / 60 if finish_red_wake_on()          # [FINISH-RED-WAKE-1]
                       and FINISH_RED_STAGE.match(str(e.get("stage") or "")) else STRANDED_AFTER_H)
            if age_h < after_h or age_h > STRANDED_MAX_AGE_H or _brief_in_queue(brief):
                continue
            out.append({"session": f.parent.name, "lane": lane, "brief": brief, "stage": e.get("stage"),
                        "at": e.get("at")})
    return out


def write_stranded(now: Optional[datetime] = None) -> list:
    """[LANE-STRANDED-LINE-1] scan, record state/stranded-lanes.json {at, stranded}; the list. Never raises."""
    found = stranded_scan(now)
    try:
        stranded_file().parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(stranded_file(), {"at": (now or datetime.now()).isoformat(timespec="seconds"),
                                             "stranded": found})
    except OSError as e:
        print(f"[QUEUE] could not write {stranded_file()}: {e}")
    return found


def stranded_record() -> list:
    """[LANE-STRANDED-LINE-1] the last scan's entries whose brief is still nowhere in queue/ ([] when none)."""
    if not stranded_on():
        return []
    try:
        got = json.loads(stranded_file().read_text()).get("stranded") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [e for e in got if isinstance(e, dict) and not _brief_in_queue(str(e.get("brief") or ""))]


def stranded_text(e: dict) -> str:
    stem = re.sub(r"\.md$", "", str(e.get("brief") or "?"))
    return f"{e.get('lane')} {stem} at {e.get('stage')} since {str(e.get('at') or '?')[5:16].replace('T', ' ')}"


def stranded_line(entries: list) -> str:
    """[LANE-STRANDED-LINE-1] the segment that leads status line 1; '' when none."""
    if not entries:
        return ""
    more = f" (+{len(entries) - 1} more: `queue_daemon.py stranded`)" if len(entries) > 1 else ""
    return f"⚠ stranded: {stranded_text(entries[0])}{more} — finish and enqueue it (finish_route.py)"


# [QUEUE-DEPTH-2] retro S7-CORE-78 fix 4 / What did not work 4 (George 2026-12-10 15:55 ET "G1-5 Aligned", G-1;
# first slice): authoring lanes were spawned when the queue was EMPTY, so the next bundle landed after the queue had
# drained (12-09: 252 min over 10 gaps of > 10 min, 08:57 → 23:10). The signal the spawner reads instead: the queue's
# depth — briefs queued in queue/*.md that are not the one firing (queue/held/**, failed/, done/ not counted) — and
# whether it is below the floor (2; ORCH_QUEUE_DEPTH_MIN=<n> moves it). `queue_daemon.py depth` prints one line and
# exits 1 when low (0 otherwise); `status --json` carries `queue_depth`. Read-only: nothing is moved, fired or paused;
# status line 1 is unchanged. Spawning the lane on exit 1 is Gemma's tick (the follow-on half of the row).
QUEUE_DEPTH_ENV = "ORCH_QUEUE_DEPTH_MIN"
QUEUE_DEPTH_MIN = 2


def queue_depth_min() -> int:
    """[QUEUE-DEPTH-2] the floor: ORCH_QUEUE_DEPTH_MIN when it is a whole number ≥ 0, else 2."""
    raw = os.environ.get(QUEUE_DEPTH_ENV, "").strip()
    return int(raw) if raw.isdigit() else QUEUE_DEPTH_MIN


def queue_depth(st: dict) -> dict:
    """[QUEUE-DEPTH-2] {queued, briefs, firing, min, low} from queue/*.md and the persisted current_batch."""
    cb = st.get("current_batch") if isinstance(st, dict) else None
    cur = cb.get("file") if isinstance(cb, dict) else None
    files = sorted(f.name for f in QUEUE_DIR.glob("*.md") if f.is_file()) if QUEUE_DIR.is_dir() else []
    waiting = [f for f in files if f != cur]
    floor = queue_depth_min()
    return {"queued": len(waiting), "briefs": waiting, "firing": cur if cur in files else None,
            "min": floor, "low": len(waiting) < floor}


def queue_depth_line(dp: dict) -> str:
    """[QUEUE-DEPTH-2] the one line `depth` prints."""
    head = f"queue depth {dp['queued']} (queued, not firing" + (f"; firing {dp['firing']}" if dp["firing"] else "") + ")"
    if dp["low"]:
        return f"📉 {head} < {dp['min']} — author the next bundle now (QUEUE-DEPTH-2)"
    return f"✅ {head} ≥ {dp['min']}"


# [ORCH-DEPENDS-ON-1] D4 · F-289: a brief whose unmet dependency the queue can no longer merge — in failed/, held/,
# done/ unmerged, or nowhere — is parked here with a `<stem>.reason` line beside it: not failed/, not a pause.
def depends_on_held_dir() -> Path:
    """queue/held/depends-on/, resolved per call: QUEUE_DIR is patched in tests and the tray must follow it."""
    return QUEUE_DIR / "held" / "depends-on"


def depends_held() -> list:
    """D4: the briefs parked in queue/held/depends-on/, each with its reason line — read off the disk, so `status`
    from any process shows what the daemon held."""
    tray = depends_on_held_dir()
    out = []
    for brief in sorted(tray.glob("*.md")) if tray.is_dir() else []:
        try:
            reason = (tray / f"{brief.stem}.reason").read_text(encoding="utf-8").strip()
        except OSError:
            reason = None
        out.append({"file": brief.name, "reason": reason})
    return out


def depends_on_line(waiting, held) -> str:
    """D4: what `status` adds to line 1 while a queued brief waits on a dependency, or one is held by it."""
    parts = []
    if isinstance(waiting, dict) and waiting:
        parts.append("waiting: " + ", ".join(f"{b} ← {', '.join(s)}" for b, s in waiting.items()))
    if held:
        parts.append("held in queue/held/depends-on/: " + ", ".join(h["file"] for h in held))
    return "⏳ depends-on " + " · ".join(parts) if parts else ""


# [ORCH-QUEUE-PARK-RED-1] SD-2 (George 2026-11-16 17:41 "Agree"; supersedes, for work that neither depends on a red nor
# shares its files, the "a product red stays paused for George" clause of D-S7CORE53-08 and stop-on-failure,
# D-S7CORE34-06). The route's own verdict — state.json's record of it, as `orchestrator.py run` wrote it — decides:
#   FAIL(product), SAFETY    → a SAFETY-tier brief (7 leading zeros, D-S7CORE54-74) is NOT parked: the queue stops, as
#                              today — the conservative reading of SD-2 until George widens it (verifier M-1).
#                              George widened it 2026-12-18 08:19 ET (QS-1, SAFETY-RED-PARK-1 below): a SAFETY red
#                              its own record shows route-caused parks; every other SAFETY red still stops.
#   FAIL(product), a killed  → an error naming `exit -<n>` (a leg killed, e.g. 626b's `build: exit -1` under load,
#     leg                      2026-11-16) is a machine fault the gate mislabelled: "other", the queue stops (m-6).
#   FAIL(product)            → the brief is PARKED in queue/held/parked/ with `<stem>.reason`; the queue keeps firing
#                              queued briefs that neither `## Depends-on:` it (A11 already holds those) nor share an
#                              ALLOWED path with it (same repo). A second FAIL(product) in a row pauses everything.
#   BLOCKED(environment)     → ONE automatic gates-only re-check of that route, alone and next: `<stem>-recheck.md`, the
#                              brief with a `## Re-gate of: <route branch> <tip>` line (ORCH-REGATE-GATE-ONLY-1). A red
#                              re-check, a meta-fire repo (it cannot re-gate) or a tip that cannot be read pauses.
#   … already-red-on-main    → pauses everything (main is red; ORCH-LEAN-GATE-1 T-12's signal).
#   a prefire refusal        → [ORCH-QUEUE-LOOSEN-1] (1) nothing ran: the brief is SET ASIDE in queue/held/prefire/ with
#                              `<stem>.reason`; the queue keeps firing (D-S7CORE58, George 2026-11-20 15:33 "yes all").
#   out of time              → [ORCH-TIMEOUT-PARKS] no gate started, nothing merged, all of it read: PARKED like a product
#                              red, SAFETY tier too; the second in a row pauses everything.
#   anything else            → pauses everything, as before (no record, tampered, incomplete, conflict).
# ORCH_PARK_RED=off ⇒ every red pauses, as before; stop_on_failure=false ⇒ no red pauses, as before.
PARK_ENV = "ORCH_PARK_RED"
RECHECK_SUFFIX = "-recheck"
ROUTE_STATE_NAME = "state.json"          # orchestrator.py's STATE_FILE, ORCH_DIR / "state.json"
OUTCOME_PRODUCT = "FAIL(product)"
OUTCOME_ENV = "BLOCKED(environment)"
ALREADY_RED_SIGNAL = "already-red-on-main"   # orchestrator.ALREADY_RED_SIGNAL (pinned equal by the test)
RED_PRODUCT, RED_ENV, RED_ON_MAIN, RED_OTHER = "product", "environment", "red-on-main", "other"
RED_PREFIRE = "prefire"                  # [ORCH-QUEUE-LOOSEN-1] (1) refused by HOOK-1 before anything was cut
PREFIRE_REFUSED = "pre-fire assertions failed"   # orchestrator.run_batch's error for a HOOK-1 refusal (pinned by the test)
SAFETY_TIER = re.compile(r"0{7}(?!0)")     # a SAFETY-tier brief: exactly 7 leading zeros (D-S7CORE54-74)
KILLED_LEG = re.compile(r"\bexit -\d+")    # a leg killed (signal, timeout), not an assertion that failed


def park_off() -> bool:
    return os.environ.get(PARK_ENV, "").strip().lower() == "off"


# ── [SAFETY-RED-PARK-1] QS-1 (George 2026-12-18 08:19 ET "Yes"; S7-CORE-87 Lane QS1) ───────────────────────────────
# RWQ1 (0000000rwq1-clinician-wait-release-bundle-1) went red at its unit gate 2026-12-18 06:02 on a regression the
# route caused (newly failing against merge-base a6ee6cf, green there) and the daemon paused everything
# `safety-red:…` until George's owner-resume at 08:18 (2 h 16 min idle): "WHY WOULD U STOP THE ENTIRE QUEUE BUILD
# JUST FOR ONE ISSUE WITH ONE BRIEF!". A SAFETY-tier FAIL(product) is now PARKED like any product red (queue/held/
# parked/ with `<stem>.reason`, nothing merged, the route branch kept, independent work keeps firing) when, and only
# when, the route's own recorded verdict shows the red is the route's (safety_red_judgement):
#   · the unit gate's `regression` verdict "REGRESSED against merge-base <sha>", naming what newly fails
#     ("newly-failing file(s): …" or "still failing alone: …"), and
#   · green on main: the baseline was measured / cached AT that merge base, or (a known-reds baseline) the gate's
#     already-red check ran there and says "red there too: none", and
#   · no newly-failing file is a safety scan (SAFETY_SCAN_GLOBS, plus a repo's `safety_scan_globs` in repos.yaml).
# Everything else keeps the full stop, unchanged: red on main (already-red-on-main → red-on-main:), a failed safety scan,
# a SIT / build / lint FAIL(product) (its record shows no merge-base comparison), a verdict that cannot be read (no
# record, tampered, an error not in the shape above → safety-red:), a killed leg, executor-auth, a red re-check, and two
# product reds in a row (a parked SAFETY red counts as one). A parked SAFETY route counts toward H-2 (prefire
# failed_attempts reads queue/held/parked/). Never silent: its reason starts "SAFETY-tier route PARKED (QS-1)", `status`
# line 1 leads with "⚠ SAFETY route parked (QS-1): …", `status --json` carries `safety_parked`, qstat.sh prints
# "⚠ SAFETY PARKED …", and one record-only owner alert (kind safety-parked) waits for Gemma's tick (re-cut, RA-5).
# Kill switch (George's): ORCH_SAFETY_PARK=off in the daemon's environment, or the file state/safety-park.off (read at
# every red, no restart) ⇒ every SAFETY-tier FAIL(product) stops the queue `safety-red:<brief>`, as before.
SAFETY_PARK_ENV = "ORCH_SAFETY_PARK"
SAFETY_PARK_OFF_FILE = "safety-park.off"
SAFETY_PARK_RULING = 'QS-1, George 2026-12-18 08:19 ET "Yes"'
SAFETY_PARK_KIND = "safety-parked"            # owner_alert kind: record only (a Gemma step — the re-cut, RA-5)
SAFETY_PARKED_PREFIX = "SAFETY-tier route PARKED (QS-1)"
SAFETY_SCAN_GLOBS = ("*safety*", "*crisis*", "src/lib/crisis/**", "*item9*", "*item-9*", "*red-flag*",
                     "*critical-result*", "*HardStop*", "src/lib/cds/__tests__/interrupt-floor-guard.test.ts",
                     "src/components/encounter/rooming/__tests__/before-this-visit.test.tsx",
                     "src/components/encounter/rooming/__tests__/rooming-tied-responses.test.tsx")
MERGE_BASE_SOURCES = ("measured", "cache")    # the unit baseline measured / cached at the merge base itself
_QS1_REGRESSION = "unit: regression ("
_QS1_REGRESSED_AT = re.compile(r"\bREGRESSED against merge-base ([0-9a-f]{7,40})\b")
_QS1_NEWLY = re.compile(r"newly-failing file\(s\): ([^;()]+)")
_QS1_STILL = re.compile(r"still failing alone: (.+?)(?:; flaky in isolation| \(baseline |$)")
_QS1_SOURCE = re.compile(r"\(baseline ([\w-]+)\)\)?\s*$")
_QS1_ALREADY = re.compile(r"already-red check: merge-base [0-9a-f]{7,40} run of \d+ file\(s\) in [\d.]+s — red there "
                          r"too: ([^;]+);")


def safety_park_off() -> Optional[str]:
    """[SAFETY-RED-PARK-1] why the QS-1 park is off (George's kill switch), or None when it is on."""
    if os.environ.get(SAFETY_PARK_ENV, "").strip().lower() == "off":
        return f"{SAFETY_PARK_ENV}=off"
    off = ORCH_DIR / "state" / SAFETY_PARK_OFF_FILE
    if off.exists():
        return f"{off} exists"
    return None


def safety_scan_globs(repo: Optional[str] = None) -> tuple:
    """SAFETY_SCAN_GLOBS plus the repo's own `safety_scan_globs` (config/repos.yaml), when it lists any."""
    extra = _repo_config(repo).get("safety_scan_globs") if repo else None
    return SAFETY_SCAN_GLOBS + tuple(str(g) for g in extra or () if str(g).strip())


def _qs1_names(text: str) -> list:
    """The test files a regression clause names: `a, b` (files) or `a > t1; b > t2` (tests → their files)."""
    out = []
    for part in re.split(r"[;,]\s*", text.strip()):
        name = re.split(r"\s+>\s+|::", part.strip(), maxsplit=1)[0].strip().strip("`")
        if name and name not in out:
            out.append(name)
    return out


_QS1_SIT_GATE = " — sit: exit "
_QS1_SIT_CHECK = "live-test merge-base check: "        # orchestrator.py SIT_BASE_CHECK_SAID, pinned by a round trip test
_QS1_SIT_ALONE = re.compile(r"; confirmed failing alone: ([^;]+?)(?:;| — product verdict stands)")
_QS1_SIT_BASE = re.compile(r"; live-test merge-base check: merge-base ([0-9a-f]{7,40}) run of \d+ file\(s\), each alone, "
                           r"in [\d.]+s — red there too: ([^;]+); green there: ([^;]+?)(?:;| — product verdict stands)")


def _sit_red_judgement(error: str, repo: Optional[str] = None) -> tuple:
    """[SAFETY-SIT-RED-PARK-1] (George's go: see the row) the same question for a red live test: (True, why) only when the
    gate ran every file it confirmed failing alone once more at the merge base and each was green there."""
    alone, base = _QS1_SIT_ALONE.search(error), _QS1_SIT_BASE.search(error)
    if not alone or not base:
        return False, "the live-test red was not measured against the merge base — route-caused not shown"
    if "implausible clock" in error:
        return False, "the live-test red was measured on a clock that jumped"
    names, (sha, red, green) = _qs1_names(alone.group(1)), base.groups()
    if red.strip() != "none":
        return False, f"red at merge-base {sha} too ({red.strip()}) — main is red, not only the route"
    if set(names) != set(_qs1_names(green)):
        return False, f"not every failing live test ran at merge-base {sha} — green on main not shown"
    scans = [n for n in names if any(prefire.path_matches(n, g) for g in safety_scan_globs(repo))]
    if scans:
        return False, f"a safety scan failed: {', '.join(scans)}"
    return True, (f"route-caused: {', '.join(names)} failing alone on the branch and green alone at merge-base {sha}; no "
                  f"safety scan among them")


def safety_red_judgement(record: Optional[dict], repo: Optional[str] = None) -> tuple:
    """[SAFETY-RED-PARK-1] (True, why) when a SAFETY-tier FAIL(product)'s own record shows the red is the route's —
    a unit regression newly failing against the merge base, green on main there, no safety scan among the files —
    so the brief parks; else (False, why not) and the queue stops as before. Pure; reads only the record."""
    if not record or record.get("tampered"):
        return False, "no readable verdict was recorded"
    error = " ".join(str(record.get("error") or "").split())
    if record.get("status") != "failed" or record.get("gate_outcome") != OUTCOME_PRODUCT:
        return False, "the verdict is not FAIL(product)"
    if KILLED_LEG.search(error):
        return False, "a leg was killed (exit -<n>) — a machine fault, not a verdict"
    if ALREADY_RED_SIGNAL in error:
        return False, "the red is already on main"
    if _QS1_SIT_GATE in error and _QS1_SIT_CHECK in error:     # [SAFETY-SIT-RED-PARK-1]
        return _sit_red_judgement(error, repo)
    if _QS1_REGRESSION not in error:
        gate = error.split(" — ", 1)[1].split(":", 1)[0] if " — " in error else "?"
        return False, (f"the {gate} gate's FAIL(product) is not a unit regression measured against the merge base — "
                       f"route-caused not shown")
    at = _QS1_REGRESSED_AT.search(error)
    if not at:
        return False, "the unit verdict names no merge base it regressed against — unreadable"
    names = []
    for rx in (_QS1_NEWLY, _QS1_STILL):
        m = rx.search(error)
        if m:
            names += [n for n in _qs1_names(m.group(1)) if n not in names]
    if not names:
        return False, "the unit verdict names no newly-failing file or test — unreadable"
    src = _QS1_SOURCE.search(error)
    source = src.group(1) if src else None
    already = _QS1_ALREADY.search(error)
    if already:
        red_there = already.group(1).strip()
        if red_there != "none":
            return False, f"red at merge-base {at.group(1)} too ({red_there}) — main is red, not only the route"
        green = f"its already-red check at merge-base {at.group(1)}: red there too: none"
    elif source in MERGE_BASE_SOURCES:
        green = f"baseline {source} at merge-base {at.group(1)}"
    else:
        return False, (f"baseline {source or 'unnamed'} with no already-red check at merge-base {at.group(1)} — green "
                       f"on main not shown")
    scans = [n for n in names if any(prefire.path_matches(n, g) for g in safety_scan_globs(repo))]
    if scans:
        return False, f"a safety scan failed: {', '.join(scans)}"
    return True, (f"route-caused: {', '.join(names)} newly failing against merge-base {at.group(1)}, green there "
                  f"({green}); no safety scan among them")


def safety_parked_files(parked: list) -> list:
    """The SAFETY-tier briefs in the parked tray (parked_briefs())."""
    return [p["file"] for p in parked or () if SAFETY_TIER.match(str(p.get("file") or ""))]


def safety_parked_line(files: list) -> str:
    """[SAFETY-RED-PARK-1] status line 1's lead segment while a SAFETY route sits parked; '' when none.
    [ORCH-TIMEOUT-PARKS] one that ran out of time (its reason in the tray says so) is said first, and not as a red."""
    late = [f for f in timeout_parked_files(parked_briefs()) if f in files]
    if late:
        return " | ".join(s for s in (timeout_parked_line(late), safety_parked_line([f for f in files if f not in late])) if s)
    if not files:
        return ""
    return (f"⚠ SAFETY route parked (QS-1): {', '.join(files)} — route-caused red, nothing merged, the queue keeps "
            f"firing; the re-cut is Gemma's (RA-5), a third attempt George's (H-2)")


# ── [ORCH-TIMEOUT-PARKS] D-S7CORE96-05, DR-2026-12-24-3 (George 2026-12-24 08:51 ET "yes"; S7-CORE-96 Lane TP) ───────────
# 2026-12-23 22:35:07: 0000000lc1-longevity-door-checks-bundle-1 was ended at its 75 min route timeout. No gate had run and
# nothing was merged, and the whole queue stood still until George's resume at 08:36 the next morning: "why did u stop?".
# A build that ran out of time is now PARKED (queue/held/parked/, as a product red: what depends on it or shares its ALLOWED
# paths waits, the rest fires), a SAFETY-tier one too, when and only when every one of these is read, none assumed
# (timeout_judgement):
#   · the route's own record is that of a timeout: INCOMPLETE(timeout), or failed with exit -1 and no error when the executor
#     had left nothing; and the route's process ended by itself (not at the daemon's wall);
#   · no gate started: no gate verdict in the record, and no gate line in the route's log after the executor's start;
#   · nothing merged: the merge target's tip and its remote copies are what they were just before the fire (merge_state), the
#     log has no merge line, the checkout is not in the middle of a merge;
#   · what it made is kept: the route branch is there with its commit, or the route's worktree is, or it had made nothing; the
#     live checkout is off the route branch and holds nothing of the build.
# Two guards that only stop more: a second build in a row that ran out of time, with no finished route between, pauses the
# queue as before (then the machine is the likely cause; Gemma's, told to George); and so does a process of the ended build
# that is alive LEFTOVER_GRACE_S after it: it could write into the next build's checkout. orchestrator.py's fire_toni has by
# then ended every process group of its executor; this one waits, looks again and ends nothing.
# Everything else stops the queue as before: a gate that had started, a merge or a merge state that cannot be read, any other
# INCOMPLETE or failed record. Nothing is fired again by itself. It is no attempt (D-S7CORE96-22: only a patch that was judged
# is one): prefire.failed_attempts passes over it.
# None of it may raise into the daemon's loop or hold a fire: every reading runs in a thread with a limit (_read_within), and
# any exception, a git that is missing or one that hangs is a fact not read, one line in the log, the queue of before. Before
# a fire it costs BEFORE_FIRE_READ_S at most.
# Off: TIMEOUT_PARKS=off in the daemon's environment; for SAFETY-tier briefs also George's QS-1 switch (safety_park_off).
TIMEOUT_PARK_ENV = "TIMEOUT_PARKS"
TIMEOUT_RULING = 'D-S7CORE96-05, George 2026-12-24 08:51 ET "yes"'
TIMEOUT_VERDICT = "INCOMPLETE(timeout)"       # orchestrator.INCOMPLETE_TIMEOUT_VERDICT (pinned equal by the test)
TIMEOUT_PARKED_PREFIX = prefire.TIMEOUT_PARKED
RED_TIMEOUT = "timeout"
SAFETY_TIMEOUT_KIND = "safety-timeout"        # owner_alert kind: record and desktop toast
TIMEOUT_KIND = "build-timeout"                # owner_alert kind: record only (a Gemma step)
LEFTOVER_GRACE_S = 300
BEFORE_FIRE_READ_S = 10                       # merge_state, all of it: the longest it can hold a fire
AFTER_ROUTE_READ_S = 60                       # each group of facts after a route that ran out of time
GIT_CALL_S = 10                               # one git call; its process is ended then
_EXECUTOR_START = "Firing Toni: "
_EXECUTOR_TIMEOUT_RE = re.compile(r"Toni TIMEOUT after (\d+)m")
_GATE_STARTED_RE = re.compile(r"pre-merge gate", re.IGNORECASE)      # run_pre_merge_gates' first line and its verdict lines
_GATE_PHASES = ("build", "SIT", "unit", "merge")                     # the ROUTE_PHASES a gate or a merge opens


class FactUnread(Exception):
    """[ORCH-TIMEOUT-PARKS] a fact the park needs could not be read, or is not so: the queue stops as before."""


def timeout_parks_off() -> bool:
    return os.environ.get(TIMEOUT_PARK_ENV, "").strip().lower() == "off"


def _read_within(seconds: float, read: Callable, *args) -> tuple:
    """[ORCH-TIMEOUT-PARKS] (what `read` gives, None), or (None, why it could not be read): any exception, or no answer within
    `seconds` (its thread is left behind). Never raises."""
    got: list = []

    def run():
        try:
            got.append((read(*args), None))
        except FactUnread as e:
            got.append((None, str(e)))
        except BaseException as e:
            got.append((None, f"it could not be read ({type(e).__name__}: {e})"))
    try:
        t = threading.Thread(target=run, name="queue-timeout-facts", daemon=True)
        t.start()
        t.join(seconds)
    except Exception as e:                      # no thread to be had
        return None, f"it could not be read ({type(e).__name__}: {e})"
    return got[0] if got else (None, f"no answer within {seconds} s")


def _route_git(repo: QueueRepo, *args: str, ok=(0,)) -> str:
    """git's stdout in `repo`'s checkout; FactUnread for any exit not in `ok` (never an empty answer for a failed read)."""
    try:
        r = subprocess.run(["git", "-C", str(repo.path), *args], capture_output=True, text=True, timeout=GIT_CALL_S)
    except Exception as e:
        raise FactUnread(f"git {args[0]} could not run ({type(e).__name__})")
    if r.returncode not in ok:
        raise FactUnread(f"git {args[0]} answered exit {r.returncode}")
    return r.stdout.strip()


def _merge_state(repo_name: str, batch_name: str) -> dict:
    repo = repo_route(repo_name)
    if repo is None:
        raise FactUnread(f"no repo {repo_name!r} in {REPOS_CONFIG}")
    tip = _route_git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{repo.merge_target}^{{commit}}")
    if not tip:
        raise FactUnread(f"git names no commit for {repo.merge_target}")
    pushed = {}
    for name in (repo.merge_target, repo.branch_for(batch_name)):
        for ref in _route_git(repo, "rev-parse", "--symbolic-full-name", f"--remotes=*/{name}").split():
            pushed[ref] = _route_git(repo, "rev-parse", "--verify", "-q", ref)
    return {"tip": tip, "pushed": pushed}


def merge_state(repo_name: str, batch_name: str) -> Optional[dict]:
    """[ORCH-TIMEOUT-PARKS] what a merge or a push of this route would change: the merge target's tip, and the remote
    copies of the target and of the route branch ({ref: sha}). Read just before the fire and again after it. None, said in
    one line, when it cannot be read within BEFORE_FIRE_READ_S. Never raises."""
    state, why = _read_within(BEFORE_FIRE_READ_S, _merge_state, repo_name, batch_name)
    if why:
        print(f"[QUEUE] the merge state of {repo_name} could not be read: {why} — if {batch_name} runs out of time, the queue "
              f"stops as before (ORCH-TIMEOUT-PARKS)")
    return state


def route_leftovers(claim) -> list:
    """[ORCH-TIMEOUT-PARKS] the pids of living processes started under this fire's admission claim (route_command puts it in
    the route's environment and every child inherits it). The executor's CLI starts each command in a session of its own, so
    ending the executor's group can leave one behind."""
    want, out = f"{admission.CLAIM_ENV}={claim}".encode(), []
    for d in os.listdir("/proc"):
        if d.isdigit() and int(d) != os.getpid():
            try:
                if want in Path(f"/proc/{d}/environ").read_bytes().split(b"\0"):
                    out.append(int(d))
            except OSError:                     # ended meanwhile, or another user's
                continue
    return sorted(out)


def _timeout_log_facts(log_path, final: tuple) -> str:
    """The route's log from the executor's start on: it ran out of time (the minutes are returned), no gate started, nothing
    merged, and its last FINAL STATUS is `final` (status, start of the gate field); else FactUnread."""
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise FactUnread(f"the route log cannot be read ({type(e).__name__})")
    if _EXECUTOR_START not in text:
        raise FactUnread("the route log does not show the executor's start")
    after = text.split(_EXECUTOR_START, 1)[1]
    late = _EXECUTOR_TIMEOUT_RE.search(after)
    if not late:
        raise FactUnread("the route log does not say the executor ran out of time")
    for line in after.splitlines():
        if _GATE_STARTED_RE.search(line) or any(rx.search(line) for name, rx in ROUTE_PHASES if name in _GATE_PHASES):
            raise FactUnread(f"a gate had started ({line.strip()[:120]})")
    if _MERGED_RE.search(after):
        raise FactUnread("the route log has a merge line")
    finals = _FINAL_STATUS_RE.findall(after)
    if not finals or finals[-1][0] != final[0] or not finals[-1][1].strip().startswith(final[1]):
        raise FactUnread(f"the route log's last FINAL STATUS is not `{final[0]} | gate: {final[1]}`")
    return late.group(1)


def _timeout_git_facts(repo_name: str, batch_name: str, before: Optional[dict], record: dict) -> str:
    """Nothing merged and the work kept (or none made), read from git; the words for it, else FactUnread."""
    repo, after = repo_route(repo_name), merge_state(repo_name, batch_name)
    if repo is None or not before or not after:
        raise FactUnread(f"the merge state {'before the fire' if not before else 'after the route'} is unknown")
    target, branch = repo.merge_target, repo.branch_for(batch_name)
    if before["tip"] != after["tip"]:
        raise FactUnread(f"{target} moved while the route ran ({before['tip'][:7]} to {after['tip'][:7]})")
    if before["pushed"] != after["pushed"]:
        raise FactUnread(f"a remote copy of {target} or {branch} changed while the route ran")
    gone = record.get("no_changes") is True            # orchestrator.py deletes the branch of a run that changed nothing
    tip = _route_git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}", ok=(0, 1) if gone else (0,))
    commits = _route_git(repo, "rev-list", "--count", f"{after['tip']}..{tip}") if tip else "0"
    worktree = record.get("worktree") and Path(record["worktree"]).is_dir()
    nothing = gone or record.get("status") == "failed"  # the record: the executor left no work
    if nothing and commits != "0":
        raise FactUnread(f"the record says nothing was made, but {branch} holds {commits} commit(s)")
    if not nothing and commits == "0" and not worktree:
        raise FactUnread(f"{branch} holds no commit of its own and there is no worktree of the route")
    if _route_git(repo, "rev-parse", "--verify", "-q", "MERGE_HEAD", ok=(0, 1)):
        raise FactUnread(f"{repo.path} is in the middle of a merge")
    if _route_git(repo, "branch", "--show-current") == branch:
        raise FactUnread(f"{repo.path} is still on {branch}")
    if repo.path.resolve() != ORCH_DIR.resolve():         # the daemon's own checkout holds its runtime files (_self_merge_step)
        left = live_checkout_writes(repo, _repo_config(repo_name).get("briefs_subdir", "briefs"))
        if left is None:
            raise FactUnread(f"the state of {repo.path} cannot be read")
        if left:
            raise FactUnread(f"{repo.path} holds uncommitted work ({', '.join(h.ref for h in left[:3])})")
    return (f"{target} is at {after['tip'][:7]} as before the fire, "
            + ("it had made nothing" if nothing else f"{branch} {tip[:7]} is kept"))


def _within(read: Callable, *args):
    """What `read` gives within AFTER_ROUTE_READ_S; else FactUnread."""
    got, why = _read_within(AFTER_ROUTE_READ_S, read, *args)
    if why:
        raise FactUnread(why)
    return got


def timeout_judgement(batch_name: str, started_at: str, repo_name: str, exit_code: int, log_path,
                      before: Optional[dict], claim) -> Optional[tuple]:
    """[ORCH-TIMEOUT-PARKS] _timeout_judged; whatever breaks in it is (False, why): the queue stops as before. Never raises."""
    if timeout_parks_off():
        return None
    try:
        return _timeout_judged(batch_name, started_at, repo_name, exit_code, log_path, before, claim)
    except FactUnread as e:
        return False, str(e)
    except Exception as e:
        return False, f"a fact could not be read ({type(e).__name__}: {e})"


def _timeout_judged(batch_name: str, started_at: str, repo_name: str, exit_code: int, log_path,
                    before: Optional[dict], claim) -> Optional[tuple]:
    """None when the route's record is not that of a timeout. (True, why) when it ran out of time, no gate started, nothing
    merged and what it made is kept, each fact read; else FactUnread."""
    record = route_record(batch_name, started_at)
    if not record or record.get("tampered") or record.get("exit_code") != -1:
        return None
    error = str(record.get("error") or "")
    if record.get("status") == "incomplete" and error.startswith(TIMEOUT_VERDICT):
        final = ("incomplete", f"not run ({TIMEOUT_VERDICT}")
    elif record.get("status") == "failed" and not error:       # the executor had left nothing on the tree
        final = ("failed", "not run")
    else:
        return None
    if exit_code != 1:
        raise FactUnread(f"the route did not end by itself (exit {exit_code})")
    if any(record.get(k) is not None for k in ("gate_outcome", "gate_collection", "unit_collection")):
        raise FactUnread("the record has a gate verdict")
    minutes = _within(_timeout_log_facts, log_path, final)
    if claim is None:
        raise FactUnread("whether a process of the build still runs is unknown")
    end = ROUTE_CLOCK() + LEFTOVER_GRACE_S
    while left := _within(route_leftovers, claim):
        if ROUTE_CLOCK() >= end:
            raise FactUnread(f"a process of the build still runs {LEFTOVER_GRACE_S} s after it (pid "
                             f"{', '.join(map(str, left[:5]))})")
        threading.Event().wait(1)
    # only now: until its last process has ended the build can still merge, push or write in the live checkout
    kept = _within(_timeout_git_facts, repo_name, batch_name, before, record)
    return True, f"it ran out of time after {minutes} min, no gate ran, nothing merged ({kept})"


def previous_timeout(passed: list, failed: list) -> Optional[str]:
    """[ORCH-TIMEOUT-PARKS] the build that ran out of time (parked or not) just before this one, which is not in the lists
    yet, with no finished route after it; the same brief fired again counts like any other. A finished route has a verdict of its own: passed, stopped, held, or a product red. Read off
    the persisted lists, so a daemon restart in between does not hide the first."""
    both = [(e, True) for e in passed] + [(e, e.get("red") == RED_PRODUCT) for e in failed]
    for e, finished in sorted(both, key=lambda x: str(x[0].get("finished_at") or ""), reverse=True):
        if finished:
            return None
        if "timeout_park" in e or e.get("exit_code") == -1:      # -1: the daemon's route wall
            return e.get("file")
    return None


def timeout_parked_files(parked: list) -> list:
    """The briefs in the parked tray that ran out of time (their reason says so)."""
    return [p["file"] for p in parked or () if prefire.TIMEOUT_REASON.match(str(p.get("reason") or ""))]


def timeout_parked_line(files: list) -> str:
    """[ORCH-TIMEOUT-PARKS] status line 1's lead segment for the SAFETY builds that ran out of time (safety_parked_line)."""
    return (f"⚠ SAFETY build out of time, set aside: {', '.join(files)} — nothing merged, the queue goes on; firing it again is "
            f"a person's act")


def timeout_parked_text(name: str, why: str) -> str:
    """[ORCH-TIMEOUT-PARKS] the one line for the alert and the log."""
    return (f"{'SAFETY build' if SAFETY_TIER.match(name) else 'Build'} {Path(name).stem}: {why}. It is set aside and the "
            f"queue goes on.")


# ── [RED-MAIN-LANE-1] (retro S7-CORE-77 P3; LESSONS L-752; George 2026-12-09 19:18 ET "Yes to P1–P5") ─────────────────
# A red already on main pauses everything — including the P0 that fixes it: 1287's FAIL 17:57 named SF23 red at the
# merge base, 1310 (tests only) was enqueued 19:46 and waited behind the pause until 21:58. While the daemon is paused
# `red-on-main:<brief>`, a queued brief that (1) has a `## Red-on-main fix: <file>[, <file>…]` line naming a file the
# red verdict names, (2) lists only test files in ALLOWED FILES (its handback under briefs/ aside), (3) declares a P0/P1
# `## Micro-fire trigger:` and (4) is on the red's repo fires ALONE through the pause. Whatever it ends in, the queue is
# paused again with the same reason (or the one its own red gave): resuming stays a person's act. ORCH_RED_LANE=off ⇒
# nothing passes the pause, as before.
RED_LANE_ENV = "ORCH_RED_LANE"
RED_ON_MAIN_PREFIX = "red-on-main:"
_RED_FIX_LINE = re.compile(r"^##\s*Red-on-main fix:\s*(?P<text>.*?)\s*$", re.MULTILINE)


def red_lane_off() -> bool:
    return os.environ.get(RED_LANE_ENV, "").strip().lower() == "off"


def red_fix_paths(brief: Path) -> list:
    """The files a brief's `## Red-on-main fix:` line names (header window, markdown stripped), in order."""
    try:
        text = brief.read_text(encoding="utf-8", errors="replace")[:prefire._HEADER_CHARS]
    except OSError:
        return []
    m = _RED_FIX_LINE.search(text)
    if not m:
        return []
    words = re.split(r"[\s,;]+", re.sub(r"[*`]", "", m.group("text")))
    return [w.rstrip(".:") for w in words if "/" in w or "." in w.strip(".")]


def red_lane_problems(brief: Path, red: Optional[dict]) -> list:
    """[] when `brief` may fire through the red-on-main pause `red` ({brief, repo, error}); else why not, one line
    each."""
    if not red:
        return ["no red-on-main verdict is recorded"]
    named = red_fix_paths(brief)
    if not named:
        return ["no `## Red-on-main fix: <red test file>` line"]
    out = []
    error = str(red.get("error") or "")
    if not any(p in error for p in named):
        out.append(f"it names {', '.join(named)}; the red verdict names none of them ({error[:160]})")
    not_tests = [p for p in named if not prefire.is_test_path(p)]
    if not_tests:
        out.append(f"its fix line names non-test file(s) {', '.join(not_tests)}")
    allowed = prefire.allowed_paths(brief)
    if allowed is None:
        out.append("it has no ALLOWED FILES list")
    else:
        extra = [p for p in allowed if not prefire.is_test_path(p) and not p.startswith("briefs/")]
        if extra:
            out.append(f"ALLOWED FILES name non-test path(s) {', '.join(extra[:4])} — a red-main lane route is tests only")
    if prefire.parse_microfire_trigger(brief) is None:
        out.append("no `## Micro-fire trigger:` naming a P0 / P1 trigger")
    repo = _parse_batch_header(brief).get("repo")
    if repo != red.get("repo"):
        out.append(f"repo {repo}, the red is on {red.get('repo')}")
    return out


# [RED-MAIN-FIX-LINE-SAID-1] (Kanban 2655 (3); S7-CORE-99 Lane OR101; RA-3: only words): while main is red, a tests-only brief for a
# P0 or P1 on that repo that has no `## Red-on-main fix:` line waited in silence, though it may be the very repair. The log and
# status line 1 name it with the line it lacks; it fires no more than before.
def red_main_unsaid(briefs: list, reason: Optional[str], red: Optional[dict]) -> list:
    """The queued briefs that could pass the red-on-main pause but for the missing fix line."""
    if red_lane_off() or not str(reason or "").startswith(RED_ON_MAIN_PREFIX) or not isinstance(red, dict):
        return []
    out = []
    for b in briefs:
        try:
            allowed = prefire.allowed_paths(b) or []
            tests = [p for p in allowed if prefire.is_test_path(p)]
            if (tests and all(prefire.is_test_path(p) or p.startswith("briefs/") for p in allowed) and not red_fix_paths(b)
                    and prefire.parse_microfire_trigger(b) is not None and _parse_batch_header(b).get("repo") == red.get("repo")):
                out.append(b.name)
        except (OSError, ValueError):
            continue
    return out


# ── [RED-ON-MAIN-LIFTS-1] (PL-1; George 2027-01-01 10:24 ET "Tf5 pl1 : yes"; S7-CORE-102 Lane WV113) ────────────────────
# On 2026-12-31 at 09:11 the red of 0000000dm2 (order-doors-listed-1) paused the queue; its repair was merged at 09:44, the
# pause was lifted by hand on 2027-01-01 at 09:33, and the full test of that night was put off. Now, while the daemon is paused
# `red-on-main:<brief>`, a main that has moved on from the commit that was red is asked once: does the test the pause
# names run there, alone, and pass? Then the pause lifts itself, with one line in the log and one push to George. It stays
# when no test is named, the test is red or was not run there, main does not hold the red commit, no finished full test
# is on record, or the last full test found another new red: a unit test among them is asked on the new main too; a live
# one counts as mended when a build merged since ran that very file green in its own gate, on record by name and commit
# (sit-archive/orchestrator-sit-log.json `green`), and keeps the pause until the next full test else. Only this pause: two-product-reds, safety-red,
# stop-on-failure, executor-auth, an operator's pause and the consecutive cap are as they were.
# The nightly full test runs through a red-on-main pause. ORCH_RED_MAIN_LIFTS=off ⇒ neither.
RED_MAIN_LIFTS_VAR = "ORCH_RED_MAIN_LIFTS"
RED_MAIN_LIFTED_KIND = "red-main-lifted"
NAMED_TESTS_WALL_S = 1800
_RED_MAIN_SAYS = re.compile(r"already-red-on-main \((?P<files>[^()]+?) fail\(s\) at merge-base (?P<sha>[0-9a-f]{7,40}) too\b")


def red_main_lifts_off() -> bool:
    return os.environ.get(RED_MAIN_LIFTS_VAR, "").strip().lower() == "off"


def red_main_named(red: Optional[dict]) -> tuple:
    """(the test files the red verdict names, the commit they were red on), from the gate's own words; ([], "") else."""
    m = _RED_MAIN_SAYS.search(str((red or {}).get("error") or ""))
    files = [f.strip() for f in m.group("files").split(",")] if m else []
    return (files, m.group("sha")) if files and all(prefire.is_test_path(f) for f in files) else ([], "")


def red_main_others(state: dict, named: list) -> tuple:
    """The new reds of the last full test that the pause does not name: (live ones, unit ones, why it cannot be told)."""
    if not state.get("finished_at") or state.get("outcome") not in ("PASS", "NEW FAILURES"):
        return [], [], "no finished full test is on record"
    sit, unit = (sorted({str(f) for f in ((state.get(leg) or {}).get("new") or [])} - set(named)) for leg in ("sit", "unit"))
    return sit, unit, ""


def red_main_mended(entries, live: list, tested: str, tip: str, holds: Callable) -> dict:
    """{live red: the commit on which a build's own gate ran that file green}, from the gate's log: a commit that holds the
    one the full test ran on, is not that one, and is held by the main of now. holds(a, b): does commit b hold commit a?"""
    out = {}
    for e in reversed(entries if isinstance(entries, list) else []):
        green = e.get("green") if isinstance(e, dict) and e.get("passed") is True else None
        if not isinstance(green, dict) or not green.get("sha") or not isinstance(green.get("files"), list):
            continue
        new = [f for f in live if f not in out and f in green["files"]]
        if new and tested and green["sha"] != tested and holds(tested, green["sha"]) and holds(green["sha"], tip):
            out.update({f: green["sha"] for f in new})
    return out


def red_main_unsaid_line(names: list) -> str:
    return ("⚠ main is red and %s (tests only, P0 / P1) waits for want of its line `## Red-on-main fix: <the red test file>`"
            % ", ".join(names)) if names else ""


# ── [KANBAN-AUTO-CLOSE-1] (retro S7-CORE-77 P5; LESSONS L-758; George 2026-12-09 19:18 ET "Yes to P1–P5") ─────────────
# A route that passed and merged has its Kanban row(s) closed by the daemon itself, right after the route returns: every
# row its `## Kanban:` line names (a bundle names several) whose State is READY becomes "merged `<sha8>` (auto-close …;
# route <stem>; …) · was READY" — lower case (kanban_row refuses upper-case MERGED in State; prefire A1 reads it as not
# READY) — through scripts/kanban_write.py (Kanban locks, copy-forward, lint). Only exit 0 with the route's log saying
# merged and canon_assert.route_merged naming the commit; a STOPPED / PARTIAL / held / red route is never closed. A
# refusal (lock busy, row not READY) is one line; the queue goes on. ORCH_KANBAN_AUTO_CLOSE=off ⇒ nothing is written.
KANBAN_CLOSE_ENV = "ORCH_KANBAN_AUTO_CLOSE"
KANBAN_CLOSE_BY = "queue daemon"   # lower case: prefire A1 names a non-READY State by its first capitalised word
KANBAN_CLOSE_LOCK_WAIT_S = 120
_KANBAN_LINE = re.compile(r"^##\s*Kanban:(?P<text>.*)$", re.MULTILINE)
_KANBAN_ROW_NUM = re.compile(r"\brows?\s+(\d{3,5})\b")


def kanban_rows_of(brief: Path) -> list:
    """Every row number the brief's `## Kanban:` line names ("row 1353 … row 1354 …"), in order, once each."""
    try:
        m = _KANBAN_LINE.search(brief.read_text(encoding="utf-8", errors="replace")[:prefire._HEADER_CHARS])
    except OSError:
        return []
    return prefire.kanban_line_rows(m.group("text")) if m else []     # [KANBAN-LINE-ROW-LIST-1] prefire's one reader


# [KANBAN-AUTO-CLOSE-UNREAD-1] (S7-CORE-83 Lane B 2026-12-13; RA-3: only adds words): the 📋 close line also names every
# 3–5 digit number on the `## Kanban:` line that no row reading took, so a row a line names in a shape the reader misses
# is seen at the merge, not at the next census (DRY-FLOOR-2's 1595 / 1596 were silent). Words only — it closes nothing
# more. ORCH_KANBAN_UNREAD=off drops the words.
KANBAN_UNREAD_ENV = "ORCH_KANBAN_UNREAD"
KANBAN_UNREAD_RULE = "KANBAN-AUTO-CLOSE-UNREAD-1"


def kanban_unread_of(brief: Path) -> list:
    """The numbers on the brief's `## Kanban:` line that kanban_rows_of does not read; [] when none / off / no line."""
    if os.environ.get(KANBAN_UNREAD_ENV, "").strip().lower() == "off":
        return []
    try:
        m = _KANBAN_LINE.search(brief.read_text(encoding="utf-8", errors="replace")[:prefire._HEADER_CHARS])
    except OSError:
        return []
    return prefire.kanban_line_unread(m.group("text")) if m else []


def _unread_words(brief: Path) -> str:
    unread = kanban_unread_of(brief)
    return (f" ⚠ the '## Kanban:' line also names {', '.join(unread)}, which no row reading takes — if any is a row, "
            f"close it by hand (scripts/kanban_write.py close) ({KANBAN_UNREAD_RULE})") if unread else ""


def kanban_writer():
    """scripts/kanban_write.py, imported from ORCH_DIR's scripts (tests patch ORCH_DIR), else this file's."""
    scripts = str(ORCH_DIR / "scripts") if (ORCH_DIR / "scripts" / "kanban_write.py").is_file() else \
        str(Path(__file__).resolve().parent / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import kanban_write
    return kanban_write


def auto_close(brief: Path, batch_name: str, repo_name: str, log_file) -> str:
    """One line: what the daemon did about the merged route's Kanban row(s). Never raises."""
    try:
        if os.environ.get(KANBAN_CLOSE_ENV, "").strip().lower() == "off":
            return f"auto-close off ({KANBAN_CLOSE_ENV}=off)"
        outcome = route_outcome(log_file)
        if outcome != "merged":
            return f"not closed — the route's log says {outcome}"
        r = repo_route(repo_name)
        landed = canon_assert.route_merged(r, batch_name) if r else None
        if not landed:
            return "not closed — canon_assert.route_merged finds no merge of the route"
        rows = kanban_rows_of(brief)
        if not rows:
            return "not closed — the brief's '## Kanban:' line names no row" + _unread_words(brief)
        _, words = kanban_writer().close_rows(rows, landed[0], Path(batch_name).stem, KANBAN_CLOSE_BY,
                                              config=REPOS_CONFIG, lock_wait_s=KANBAN_CLOSE_LOCK_WAIT_S)
        return words + _unread_words(brief)
    except Exception as e:   # never the loop's end
        return f"not closed — {type(e).__name__}: {e}"


# ── [BUG-AUTO-CLOSE-1] (backlog 1497; retro 12-04→12-11 §13 GUARDS-CLOSE, rule #15, L-787; George 2026-12-11 "agree with
# recom"; RA-3: only adds a check) ────────────────────────────────────────────────────────────────────────────────────
# Right after the Kanban auto-close, a route that passed and merged has the Bug Registry rows its brief names on a
# `## Bug rows:` line closed → FIXED at the merge commit, by scripts/bug_registry_write.py (one additive close-out block in
# a copy-forward bump, under the Kanban locks). The same proofs as the Kanban close: exit 0, the route's log says
# merged, canon_assert.route_merged names the commit. A brief that names no Bug row is left exactly as before (no line,
# no state key). A refusal is one line; the queue goes on. ORCH_BUG_AUTO_CLOSE=off ⇒ nothing is written.
BUG_CLOSE_ENV = "ORCH_BUG_AUTO_CLOSE"


def bug_writer():
    """scripts/bug_registry_write.py, from the same scripts folder kanban_writer imports from."""
    kanban_writer()
    import bug_registry_write
    return bug_registry_write


def bug_auto_close(brief: Path, batch_name: str, repo_name: str, log_file) -> Optional[str]:
    """None when the brief names no Bug Registry row; else one line: what the daemon did about them. Never raises."""
    try:
        bugs = bug_writer().bug_ids(brief)
        if not bugs:
            return None
        if os.environ.get(BUG_CLOSE_ENV, "").strip().lower() == "off":
            return f"bug auto-close off ({BUG_CLOSE_ENV}=off)"
        outcome = route_outcome(log_file)
        if outcome != "merged":
            return f"not closed — the route's log says {outcome}"
        r = repo_route(repo_name)
        landed = canon_assert.route_merged(r, batch_name) if r else None
        if not landed:
            return "not closed — canon_assert.route_merged finds no merge of the route"
        _, words = bug_writer().close_bugs(bugs, landed[0], Path(batch_name).stem, KANBAN_CLOSE_BY,
                                           rows=kanban_rows_of(brief), config=REPOS_CONFIG,
                                           lock_wait_s=KANBAN_CLOSE_LOCK_WAIT_S)
        return words
    except Exception as e:   # never the loop's end
        return f"not closed — {type(e).__name__}: {e}"


# ── [AUTO-PUSH-AFTER-MERGE-1] (H-1; George 2026-12-10 23:49 ET "h1,4 ok") ───────────────────────────────────────────
# A route that passed and merged is pushed by the daemon itself, right after its Kanban auto-close: for a repo whose
# config/repos.yaml entry says `auto_push: true` (clinical-mp, orchestrator), `git push <remote>
# refs/heads/<target>:refs/heads/<target>` (never a force push; the repo's own credential path; GIT_TERMINAL_PROMPT=0;
# AUTO_PUSH_TIMEOUT_S), then `git ls-remote <remote> refs/heads/<target>` must equal the local target. One JSON line per
# push to logs/push-events.ndjson (repo, sha, ok, reason) for Gemma's tick. Only exit 0 with the route's log saying
# merged and canon_assert.route_merged naming the commit. A failed push is one line: it never stops or pauses the queue.
# ORCH_AUTO_PUSH=off ⇒ nothing is pushed. (Rule #6 rule A: push is Gemma's; 12-03 main sat unpushed 12:29 → 19:08.)
AUTO_PUSH_ENV = "ORCH_AUTO_PUSH"
AUTO_PUSH_KEY = "auto_push"
AUTO_PUSH_TIMEOUT_S = 120
PUSH_EVENTS_NAME = "push-events.ndjson"


def push_events_file() -> Path:
    """logs/push-events.ndjson, resolved per call (LOG_DIR is patched in tests)."""
    return LOG_DIR / PUSH_EVENTS_NAME


def _push_event(record: dict) -> None:
    try:
        f = push_events_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as out:
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[QUEUE] could not write {PUSH_EVENTS_NAME}: {e}")


def _git_out(path: Path, args: list, timeout: float) -> tuple:
    """(returncode, stdout, stderr's last line) of `git -C path …`, never a prompt; a timeout is rc 124."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        p = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, timeout=timeout, env=env)
        err = (p.stderr or "").strip().splitlines()
        return p.returncode, (p.stdout or "").strip(), (err[-1] if err else "")
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout:.0f}s"


def auto_push(batch_name: str, repo_name: str, log_file) -> str:
    """One line: what the daemon did about pushing the merged route's target branch. Never raises."""
    record = {"at": datetime.now().isoformat(timespec="seconds"), "route": batch_name, "repo": repo_name}
    try:
        if os.environ.get(AUTO_PUSH_ENV, "").strip().lower() == "off":
            return f"auto-push off ({AUTO_PUSH_ENV}=off)"
        if _repo_config(repo_name).get(AUTO_PUSH_KEY) is not True:
            return f"not pushed — repo {repo_name} has no `{AUTO_PUSH_KEY}: true` in config/repos.yaml"
        outcome = route_outcome(log_file)
        if outcome != "merged":
            return f"not pushed — the route's log says {outcome}"
        r = repo_route(repo_name)
        if not r or not canon_assert.route_merged(r, batch_name):
            return "not pushed — canon_assert.route_merged finds no merge of the route"
        remote = str(_repo_config(repo_name).get("remote") or "origin")
        ref = f"refs/heads/{r.merge_target}"
        rc, local, err = _git_out(r.path, ["rev-parse", ref], 30)
        record.update(sha=local, remote=remote, ref=ref)
        if rc != 0 or not local:
            record.update(ok=False, reason=f"local {ref} unreadable: {err}")
        else:
            rc, _, err = _git_out(r.path, ["push", remote, f"{ref}:{ref}"], AUTO_PUSH_TIMEOUT_S)
            if rc != 0:
                record.update(ok=False, reason=f"push exit {rc}: {err}")
            else:
                rc, out, err = _git_out(r.path, ["ls-remote", remote, ref], 60)
                theirs = out.split()[0] if out else ""
                ok = rc == 0 and theirs == local
                record.update(ok=ok, remote_sha=theirs,
                              reason="ls-remote equals local" if ok else f"ls-remote {theirs or 'none'} (exit {rc}) ≠ local")
    except Exception as e:   # never the loop's end
        record.update(ok=False, reason=f"{type(e).__name__}: {e}")
    _push_event(record)
    short = (record.get("sha") or "?")[:8]
    if record.get("ok"):
        return f"pushed {record['repo']} {record.get('ref')} {short} to {record.get('remote')} (ls-remote equals local)"
    return f"push FAILED {record['repo']} {short}: {record.get('reason')} — the queue goes on; Gemma pushes by hand"


# ── [AGENTIC-PIN-AFTER-MERGE-1] (SCA-PIPE-AFTERMERGE-REDEPLOY-MISSED-1; RA-3 — adds a check) ─────────────────────────
# After a route of the agentic repo (ORCH_AGENTIC_REPO, default clinical-mp) passed and merged, the daemon asks
# agentic_pin.check whether the agentic daemon's pinned tree is behind a commit that touches the code it loads, and says
# so in one line with Gemma's after-merge command. One JSON line per check to logs/agentic-pin-events.ndjson. It never
# redeploys, restarts, pauses or refuses: the redeploy stays Gemma's step (D-S7CORE36-04). ORCH_AGENTIC_PIN_CHECK=off ⇒
# no check, no line, no event.
AGENTIC_PIN_EVENTS_NAME = "agentic-pin-events.ndjson"


def agentic_pin_events_file() -> Path:
    """logs/agentic-pin-events.ndjson, resolved per call (LOG_DIR is patched in tests)."""
    return LOG_DIR / AGENTIC_PIN_EVENTS_NAME


def _agentic_launcher() -> Path:
    return Path(os.path.expanduser(os.environ.get(agentic_pin.ENV_LAUNCHER) or agentic_pin.DEFAULT_LAUNCHER))


def agentic_pin_after_merge(batch_name: str, repo_name: str, log_file) -> Optional[str]:
    """One line, or None when this merge is not one to check (off, another repo, nothing merged). Never raises."""
    try:
        if os.environ.get(agentic_pin.ENV_OFF, "").strip().lower() == "off":
            return None
        if repo_name != (os.environ.get(agentic_pin.ENV_REPO) or agentic_pin.DEFAULT_REPO):
            return None
        if route_outcome(log_file) != "merged":
            return None
        r = repo_route(repo_name)
        if not r:
            return None
        rec = agentic_pin.check(Path(r.path), _agentic_launcher(), r.merge_target)
    except Exception as e:   # never the loop's end
        rec = {"state": "not-checked", "reason": f"{type(e).__name__}: {e}"}
    rec.update(at=datetime.now().isoformat(timespec="seconds"), route=batch_name, repo=repo_name)
    try:
        f = agentic_pin_events_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as out:
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[QUEUE] could not write {AGENTIC_PIN_EVENTS_NAME}: {e}")
    return agentic_pin.summary(rec)


def agentic_pin_last() -> Optional[dict]:
    """[AGENTIC-PIN-STATUS-1] the last check's record, with `stale: true` when the launcher's pin changed since (a
    redeploy happened — the record no longer describes the running tree). None when no check was made."""
    try:
        lines = agentic_pin_events_file().read_text(encoding="utf-8").splitlines()
        rec = json.loads(next(l for l in reversed(lines) if l.strip()))
    except (OSError, StopIteration, ValueError):
        return None
    now = agentic_pin.pinned_sha(_agentic_launcher())
    pin = str(rec.get("pin") or "")
    rec["stale"] = bool(now and pin and not pin.startswith(now) and not now.startswith(pin))
    return rec


def agentic_pin_line(rec: Optional[dict]) -> str:
    """The status line-1 segment: only for a last check that said behind and still describes the running pin."""
    if not rec or rec.get("state") != "behind" or rec.get("stale"):
        return ""
    return (f"🤖 agentic daemon BEHIND: pinned {str(rec.get('pin'))[:8]}, {rec.get('behind_n')} commit(s) touch its "
            f"code — {agentic_pin.DEPLOY_CMD} {str(rec.get('target_sha') or '')[:8]}")


def parked_dir() -> Path:
    """queue/held/parked/, resolved per call (QUEUE_DIR is patched in tests)."""
    return QUEUE_DIR / "held" / "parked"


def prefire_held_dir() -> Path:
    """[ORCH-QUEUE-LOOSEN-1] (1) queue/held/prefire/: briefs HOOK-1 refused at fire, resolved per call."""
    return QUEUE_DIR / "held" / "prefire"


def parked_briefs() -> list:
    """The briefs parked after a product red, each with its reason line — read off the disk."""
    tray = parked_dir()
    out = []
    for brief in sorted(tray.glob("*.md")) if tray.is_dir() else []:
        try:
            reason = (tray / f"{brief.stem}.reason").read_text(encoding="utf-8").strip()
        except OSError:
            reason = None
        out.append({"file": brief.name, "reason": reason})
    return out


# [ORCH-QSTAT-PARTIAL-1] (Kanban 512): what a finished route did, read from its own log — the last `🏁 FINAL STATUS:`
# line, its gate text, the handback STATUS line and whether a merge line is there — never from the exit code alone. 341f1
# merged PARTIAL (gate PASS) and read "STOPPED, nothing merged"; 341f3 (gate BLOCKED(environment)) read "FAILED".
ROUTE_LOG_TAIL_BYTES = 262144
_FINAL_STATUS_RE = re.compile(r"🏁 FINAL STATUS: (\w+)(?: \| gate: ([^|\n]*))?")
_HANDBACK_STATUS_RE = re.compile(r"^\s*handback STATUS: (.+?)(?: —.*)?$", re.M)
_MERGED_RE = re.compile(r"🔀 Merged \S+ → \S+ \(|Self-mod auto-merge: brought \d+ commits")


def route_outcome(log_file) -> str:
    """One of: merged · merged (partial) · merged (handback <status>) · stopped, nothing merged (handback <status>) ·
    blocked (environment) · blocked (<gate>) · failed · incomplete, nothing merged · held for a human merge ·
    passed (nothing merged) · tampered · unknown (<why>). Reads the log's last ROUTE_LOG_TAIL_BYTES; changes nothing."""
    if not log_file:
        return "unknown (no log file recorded)"
    try:
        with open(log_file, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - ROUTE_LOG_TAIL_BYTES))
            text = f.read().decode("utf-8", errors="replace")
    except OSError as e:
        return f"unknown (log unreadable: {type(e).__name__})"
    finals = _FINAL_STATUS_RE.findall(text)
    if not finals:
        return "unknown (no FINAL STATUS line)"
    status, gate = finals[-1][0], (finals[-1][1] or "").strip()
    merged = bool(_MERGED_RE.search(text))
    handbacks = _HANDBACK_STATUS_RE.findall(text)
    handback = handbacks[-1].strip() if handbacks else ""
    if status == "passed":
        return "merged" if merged else "passed (nothing merged)"
    if status == "stopped":
        if merged:
            return "merged (partial)" if handback.upper().startswith("PARTIAL") else f"merged (handback {handback or 'STOP'})"
        return f"stopped, nothing merged (handback {handback or 'STOP'})"
    if status == "blocked":
        return "blocked (environment)" if not gate or "environment" in gate else f"blocked ({gate[:80]})"
    if status == "held":
        return "held for a human merge"
    if status == "incomplete":
        return "incomplete, nothing merged"
    return status


def with_outcomes(entries: list) -> list:
    """`entries` (completed / failed / stopped / held records) each with its `outcome` (route_outcome of its log)."""
    return [{**e, "outcome": route_outcome(e.get("log_file"))} for e in entries]


def route_record(batch_name: str, started_at: str) -> Optional[dict]:
    """The newest result orchestrator.py recorded for `batch_name` that started at or after `started_at` (the daemon's
    fire time), from ORCH_DIR/state.json — completed, stopped or failed. None when there is none or it cannot be read."""
    data = _read_json(ORCH_DIR / ROUTE_STATE_NAME)
    since = str(started_at or "")[:19]
    best = None
    for key in ("completed", "stopped", "held", "failed"):
        for r in data.get(key) or []:
            if (isinstance(r, dict) and r.get("batch_file") == batch_name and str(r.get("started") or "")[:19] >= since
                    and (best is None or str(r.get("started")) > str(best.get("started")))):
                best = r
    return best


def red_kind(record: Optional[dict]) -> str:
    """What a red route's recorded verdict is, for the queue: product, environment, red-on-main, or other."""
    if not record or record.get("tampered"):
        return RED_OTHER
    status, gate, error = record.get("status"), record.get("gate_outcome"), str(record.get("error") or "")
    if status == "failed" and gate == OUTCOME_PRODUCT:
        return RED_OTHER if KILLED_LEG.search(error) else RED_PRODUCT    # m-6: a killed leg stops, never parks
    if status == "failed" and not gate and error.startswith(PREFIRE_REFUSED):
        return RED_PREFIRE                                               # ORCH-QUEUE-LOOSEN-1 (1): nothing was cut
    if status == "blocked" and gate == OUTCOME_ENV:
        return RED_ON_MAIN if ALREADY_RED_SIGNAL in error else RED_ENV
    return RED_OTHER


def shared_allowed_paths(a: Path, b: Path) -> Optional[list]:
    """The ALLOWED paths two briefs share (each side's path or glob naming the other's). None when either has no
    ALLOWED FILES list — independence cannot be shown, so the caller treats it as shared."""
    pa, pb = prefire.allowed_paths(a), prefire.allowed_paths(b)
    if not pa or not pb:
        return None
    return sorted({x for x in pa for y in pb
                   if x == y or prefire.path_matches(x, y) or prefire.path_matches(y, x)})


def recheck_text(brief_text: str, branch: str, tip: str, original: str) -> str:
    """The re-check brief: the original, with `## Re-gate of: <branch> <tip>` and a one-line note after line 1."""
    first, nl, rest = brief_text.partition("\n")
    return (f"{first}\n## Re-gate of: {branch} {tip}\n"
            f"<!-- ORCH-QUEUE-PARK-RED-1 (b): the queue daemon's one automatic gates-only re-check of {original} after "
            f"BLOCKED(environment), {datetime.now().isoformat(timespec='seconds')}; no executor runs "
            f"(ORCH-REGATE-GATE-ONLY-1). -->\n{rest}")


# Verdict overrides are appended, with approver and reason, never overwritten (G-3; 626b's verdict was rewritten by
# hand with `git notes add -f` on 2026-11-16). `queue_daemon.py override` appends one line to the route tip's note;
# orchestrator._regate_check reads the newest such line before the gate's own.
OVERRIDE_PREFIX = "PRE-MERGE GATE OVERRIDE:"
OVERRIDE_VERDICTS = (OUTCOME_ENV, OUTCOME_PRODUCT)
OVERRIDE_APPROVERS = {"george": "George", "gemma": "Gemma"}   # who may re-label a verdict (verifier m-7)
OVERRIDE_USAGE = ('override <repo> <route branch> --verdict "BLOCKED(environment)"|"FAIL(product)" --by George|Gemma '
                  '--reason "<why, 3+ words>"')


def override_line(verdict: str, by: str, reason: str, at: Optional[str] = None) -> tuple:
    """(the note line, None) or (None, why it is refused)."""
    if verdict not in OVERRIDE_VERDICTS:
        return None, f"verdict must be one of {', '.join(OVERRIDE_VERDICTS)}, not {verdict!r}"
    approver = OVERRIDE_APPROVERS.get(str(by or "").strip().lower())
    if approver is None:
        return None, f"--by must name a known approver ({' or '.join(OVERRIDE_APPROVERS.values())}), not {by!r}"
    if len(re.findall(r"[A-Za-z0-9]\S*", str(reason or ""))) < 3:
        return None, "--reason needs at least 3 words"
    at = at or datetime.now().isoformat(timespec="seconds")
    one = lambda s: " ".join(str(s).split())
    return f"{OVERRIDE_PREFIX} {verdict} — by {approver}: {one(reason)} ({at})", None


def _ledger(kind: str, **fields) -> None:
    """[ORCH-LEDGER-CHAIN-1] (623): one control record; a record that cannot be written is said, never fatal."""
    try:
        rec = ledger_chain.append(kind, d=ledger_chain.ledger_dir(LOG_DIR), **fields)
    except Exception as e:
        rec, why = None, str(e)
    else:
        why = f"{ledger_chain.ledger_path(ledger_chain.ledger_dir(LOG_DIR))} not writable"
    if rec is None:
        print(f"⚠️ ledger: {kind} record not appended ({why})")


def append_override(repo: str, branch: str, verdict: str, by: str, reason: str) -> tuple:
    """(0, the line appended) or (1, why refused). `git notes append` on the branch tip, which must already carry the
    gate's own PRE-MERGE GATE note: an override is added to a recorded verdict, never written in its place."""
    line, why = override_line(verdict, by, reason)
    if why:
        return 1, why
    r = repo_route(repo)
    if r is None:
        return 1, f"repo {repo!r} is not in {REPOS_CONFIG}"
    git = lambda *a: subprocess.run(["git", "-C", str(r.path), *a], capture_output=True, text=True)
    tip = git("rev-parse", "--verify", "-q", f"refs/heads/{branch}").stdout.strip()
    if not tip:
        return 1, f"no branch {branch} in {r.path}"
    note = git("notes", "show", tip).stdout
    if not any(l.startswith("PRE-MERGE GATE: ") for l in note.splitlines()):
        return 1, f"{branch}@{tip[:7]} carries no recorded gate verdict to override"
    res = git("notes", "append", "-m", line, tip)
    if res.returncode != 0:
        return 1, f"git notes append failed: {res.stderr.strip()[:200]}"
    _ledger("override", repo=repo, branch=branch, tip=tip, verdict=verdict, by=by, reason=" ".join(str(reason).split()))
    return 0, f"{branch}@{tip[:7]}: {line}"


# [ORCH-MERGE-HOLD-1] (route 757; 621 slice 2) A green route whose diff touches a path config/merge-hold.json lists ends
# HELD (EXIT_HELD): its brief waits in queue/held/merge-hold/ with `<stem>.reason`, the branch kept, a `MERGE HOLD:` line
# on its tip's note; the queue fires the next brief (no pause). `release-hold` — George or Gemma, with a reason — appends
# `MERGE HOLD RELEASE:` to that note and queues `<stem>-release.md`, a gates-only re-gate of exactly that tip
# (ORCH-REGATE-GATE-ONLY-1), fired next; green again, it lands through the normal landing. Nothing here merges.
MERGE_HOLD_PREFIX = "MERGE HOLD:"                 # orchestrator.MERGE_HOLD_PREFIX (pinned equal by the test)
MERGE_HOLD_RELEASE_PREFIX = "MERGE HOLD RELEASE:"  # orchestrator.MERGE_HOLD_RELEASE_PREFIX (pinned equal)
RELEASE_SUFFIX = "-release"
RELEASE_USAGE = 'release-hold <repo> <route branch> --by George|Gemma --reason "<why, 3+ words>"'


def merge_hold_dir() -> Path:
    """queue/held/merge-hold/, resolved per call (QUEUE_DIR is patched in tests)."""
    return QUEUE_DIR / "held" / "merge-hold"


def held_briefs() -> list:
    """The briefs held for a human merge, each with its reason line — read off the disk."""
    tray = merge_hold_dir()
    out = []
    for brief in sorted(tray.glob("*.md")) if tray.is_dir() else []:
        try:
            reason = (tray / f"{brief.stem}.reason").read_text(encoding="utf-8").strip()
        except OSError:
            reason = None
        out.append({"file": brief.name, "reason": reason})
    return out


def release_line(by: str, reason: str, at: Optional[str] = None) -> tuple:
    """(the note line, None) or (None, why it is refused) — the approver and reason rules of `override`."""
    approver = OVERRIDE_APPROVERS.get(str(by or "").strip().lower())
    if approver is None:
        return None, f"--by must name a known approver ({' or '.join(OVERRIDE_APPROVERS.values())}), not {by!r}"
    if len(re.findall(r"[A-Za-z0-9]\S*", str(reason or ""))) < 3:
        return None, "--reason needs at least 3 words"
    at = at or datetime.now().isoformat(timespec="seconds")
    return f"{MERGE_HOLD_RELEASE_PREFIX} by {approver}: {' '.join(str(reason).split())} ({at})", None


def release_hold(repo: str, branch: str, by: str, reason: str) -> tuple:
    """(0, what was done) or (1, why refused). The branch tip must carry a `MERGE HOLD:` line and its brief must be in
    queue/held/merge-hold/. Appends the release line (never overwrites), then writes `<stem>-release.md` — the brief with
    `## Re-gate of: <branch> <tip>` — into queue/ and moves the held brief to queue/done/. Nothing is merged here."""
    line, why = release_line(by, reason)
    if why:
        return 1, why
    r = repo_route(repo)
    if r is None:
        return 1, f"repo {repo!r} is not in {REPOS_CONFIG}"
    held = next((b for b in sorted(merge_hold_dir().glob("*.md")) if r.branch_for(b.name) == branch), None) \
        if merge_hold_dir().is_dir() else None
    if held is None:
        return 1, f"no brief in {merge_hold_dir()} whose route branch is {branch}"
    git = lambda *a: subprocess.run(["git", "-C", str(r.path), *a], capture_output=True, text=True)
    tip = git("rev-parse", "--verify", "-q", f"refs/heads/{branch}").stdout.strip()
    if not tip:
        return 1, f"no branch {branch} in {r.path}"
    if not any(l.startswith(MERGE_HOLD_PREFIX) for l in git("notes", "show", tip).stdout.splitlines()):
        return 1, f"{branch}@{tip[:7]} carries no `{MERGE_HOLD_PREFIX}` line — not a held route"
    dst = QUEUE_DIR / f"{held.stem}{RELEASE_SUFFIX}.md"
    if any((d / dst.name).exists() for d in (QUEUE_DIR, QUEUE_FAILED, QUEUE_DONE)):
        return 1, f"{dst.name} exists already — one release per held tip"
    res = git("notes", "append", "-m", line, tip)
    if res.returncode != 0:
        return 1, f"git notes append failed: {res.stderr.strip()[:200]}"
    _ledger("release-hold", repo=repo, branch=branch, tip=tip, by=by, reason=" ".join(str(reason).split()),
            batch=held.name)   # [ORCH-LEDGER-CHAIN-1]: the release line is on the note now, whatever follows
    text = recheck_text(held.read_text(encoding="utf-8"), branch, tip, held.name).replace(
        "the queue daemon's one automatic gates-only re-check", "the merge-hold release (ORCH-MERGE-HOLD-1) — a gates-only re-gate", 1)
    try:
        dst.write_text(text, encoding="utf-8")
    except OSError as e:
        return 1, f"the release line was appended, but {dst} could not be written: {e}"
    _safe_move(held, QUEUE_DONE / held.name)
    try:
        (merge_hold_dir() / f"{held.stem}.reason").unlink()
    except OSError:
        pass
    return 0, f"{branch}@{tip[:7]}: {line}; queued {dst.name} (## Re-gate of: {branch} {tip[:7]})"


def _release_args(args: list) -> Optional[tuple]:
    """`<repo> <branch> --by B --reason R` → (repo, branch, B, R), or None when malformed."""
    if len(args) < 2 or args[0].startswith("--") or args[1].startswith("--"):
        return None
    repo, branch, rest, opts = args[0], args[1], args[2:], {}
    while rest:
        if len(rest) < 2 or rest[0] not in ("--by", "--reason") or rest[0] in opts:
            return None
        opts[rest[0]], rest = rest[1], rest[2:]
    if set(opts) != {"--by", "--reason"}:
        return None
    return repo, branch, opts["--by"], opts["--reason"]


def request_control(action: str, reset_consecutive: bool = False, wait_s: float = CONTROL_ACK_WAIT_S,
                    poll_s: float = 0.5, reason: Optional[str] = None, owner: Optional[dict] = None) -> tuple:
    """[QUEUE-PAUSE-OPAQUE] P-RESUME, the CLI half of `pause` / `resume [--reset-consecutive]`: write
    one request with the next monotonic id, then wait up to `wait_s` for the daemon's ack.

    [ORCH-CONTROL-SCOPE-1] C1: the request carries the state it was issued against — issued_status,
    issued_paused_reason, issued_current_batch, as queue-state.json says now — and `reason`, a pause
    named explicitly (`resume --reason <r>`). The daemon applies a resume only to that pause.

    (exit code, message): 0 — acknowledged and the daemon is where it was asked to be, or a stated
    no-op (resume when not paused, pause when paused; nothing is written); 1 — not acknowledged in
    `wait_s`, or acknowledged without getting there (a bare resume against max-consecutive); 2 — no
    running daemon to ask (pid dead, or none recorded — a daemon that predates this cannot read it); 3 —
    [ORCH-RESUME-GUARD-1] refused before anything is written: a `resume` of a pause only George lifts, or an
    `owner-resume` (`owner` = {"by", "words"}) that does not name the George-only pause standing now."""
    st = read_persisted_state()
    status, pid = st.get("daemon_status"), st.get("pid")
    if pid is None:
        return 2, (f"daemon not confirmed running: queue-state.json has pid not recorded — a daemon started "
                   f"before QUEUE-PAUSE-OPAQUE does not read {control_file()}; restart it — nothing to {action}")
    if _pid_alive(pid) is False or status == "stopped":
        return 2, f"daemon not running (pid {pid} dead, daemon_status={status}) — nothing to {action}"
    if action == "resume" and status != "paused" and not reset_consecutive:
        return 0, f"daemon is {status}, not paused — nothing to resume"
    if action == "resume" and status == "paused" and owner_stop(st.get("paused_reason")):   # [ORCH-RESUME-GUARD-1]
        # [OWNER-STOP-ALERT-1] the refused resume goes to George at once, alone (one alert per pause)
        owner_push("refused-resume", refused_resume_text(st.get("paused_reason"), st.get("paused_at"),
                                                         _resume_form(reason, reset_consecutive)),
                   key=f"refused-resume:{st.get('paused_reason')}:{st.get('paused_at')}")
        return 3, "⛔ " + owner_stop_refusal(st.get("paused_reason"), _resume_form(reason, reset_consecutive)) + \
            " — nothing written"
    if action == "owner-resume":                                                           # [ORCH-RESUME-GUARD-1]
        now = st.get("paused_reason") if status == "paused" else None
        if now is None:
            return 3, f"⛔ owner-resume refused — daemon is {status}, not paused; nothing written"
        if not owner_stop(now):
            return 3, (f"⛔ owner-resume refused — {OWNER_STOP_RULE}: the pause {now} is not a George-only stop; "
                       f"lift it with: {resume_command(now)} — nothing written")
        if reason != now:
            return 3, (f"⛔ owner-resume refused — --reason {reason} does not name the pause standing now ({now}) "
                       f"exactly; nothing written")
    if action == "pause" and status == "paused":
        return 0, f"daemon already paused ({st.get('paused_reason')}) — nothing to pause"
    last = [v for v in (_read_json(control_file()).get("id"), st.get("control_ack"))
            if isinstance(v, int) and not isinstance(v, bool)]
    rid = max(last, default=0) + 1
    f = control_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"id": rid, "action": action, "reset_consecutive": reset_consecutive,
                               "reason": reason, "issued_status": status,
                               "issued_paused_reason": st.get("paused_reason"),
                               "issued_current_batch": (st.get("current_batch") or {}).get("file"),
                               "requested_at": datetime.now().isoformat(), "requested_by_pid": os.getpid(),
                               **({"by": owner.get("by"), "words": owner.get("words")} if owner else {})},
                              indent=2))
    os.replace(tmp, f)
    tick, waited = threading.Event(), 0.0
    while waited <= wait_s:
        st = read_persisted_state()
        ack = st.get("control_ack")
        if isinstance(ack, int) and ack >= rid:
            there = (st.get("daemon_status") == "paused") == (action == "pause")
            return (0 if there else 1), (f"acknowledged request {rid}: {st.get('control_result') or action}"
                                         f" — {status_line(st)}")
        tick.wait(poll_s)      # never the module's `time`: tests replace it
        waited += poll_s
    running = (st.get("current_batch") or {}).get("file")
    during = (f" — a route is running ({running}); the daemon applies the request when it returns, before "
              f"the next fire" if running else "")
    return 1, f"request {rid} ({action}) written to {f}; no acknowledgement from pid {pid} within {wait_s:g}s{during}"


def _safe_move(src, dst) -> bool:
    """Move a queue file; a source that is already gone is a NO-OP, not an exception.

    QUEUE-RETIRE-1 / T2. File retirement now belongs to the process that merged
    (orchestrator.retire_batch_file), so by the time the scheduler reaches its own move the
    brief is normally already in queue/done/. That is the expected state, not an error. These
    moves remain as the path for everything the merge never reached — a failed route, a
    cancel, a timeout, a repo whose merge never happened.

    STATE BOOKKEEPING STAYS THE SCHEDULER'S: the completed/failed entry is recorded by the
    caller either way. Only the file move became someone else's job.
    """
    src, dst = Path(src), Path(dst)
    try:
        if not src.exists():
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return True
    except Exception as e:
        print(f"[QUEUE] could not move {src.name} → {dst.parent.name}/: {e}")
        return False


def _parse_batch_header(path) -> dict:
    """The batch's `#!queue` header, through the one parser (canon_assert.queue_header), plus
    the scheduler's own warning for the case that is news to it: a batch file it cannot read."""
    hdr = queue_header(path)
    if not hdr and not os.access(str(path), os.R_OK):
        print(f"[QUEUE] could not read header of {Path(path).name}")
    return hdr


def _repo_config(name: str) -> dict:
    """The repo's entry in config/repos.yaml, or {} — the one reader of that file here."""
    try:
        repos = (yaml.safe_load(REPOS_CONFIG.read_text(encoding="utf-8")) or {}).get("repos") or {}
    except Exception as e:
        print(f"[QUEUE] could not read {REPOS_CONFIG}: {e}")
        return {}
    return repos.get(name) or {}


def repo_route(name: str) -> Optional[QueueRepo]:
    """Resolve a repo name to the (path, merge_target, branch_prefix) the trunk invariant needs.

    Read from config/repos.yaml — the one place that knows — so a repo added there needs no
    change here. An unknown name resolves to None and is skipped rather than guessed at.
    """
    r = _repo_config(name)
    if not r.get("project_dir"):
        return None
    return QueueRepo(name=name, path=Path(r["project_dir"]),
                     merge_target=r.get("merge_target", "main"),
                     branch_prefix=r.get("branch_prefix", "orch"))


def _log_subdir(repo_name: str) -> str:
    """The repo's log subdirectory — orchestrator.py's rule, `r.get("log_subdir", name)`."""
    return _repo_config(repo_name).get("log_subdir", repo_name)


# [ORCH-CAPACITY-1] C4: the daemon's clock — bound here, not read off `time` at call time (tests replace the
# module's `time`); the fake clock of tests/test_capacity.py replaces this. A route is polled this often.
ROUTE_CLOCK = time.monotonic
ROUTE_POLL_S = 30
# C4: where a route is, read off its own log — orchestrator.py's lines, the newest that matches wins.
ROUTE_PHASES = (
    ("Toni", re.compile(r"Firing Toni: ")),
    ("after Toni (commit, gate setup)", re.compile(r"Toni finished: |Toni TIMEOUT|Toni error")),
    ("build", re.compile(r"Running build gate")),
    ("SIT", re.compile(r"Running SIT post-merge|SIT batch|SIT gate")),
    ("unit", re.compile(r"Unit baseline gate \[|Unit baseline:|Unit gate")),
    ("merge", re.compile(r"Pre-merge gate.*: PASS|🔀 Merged")),
)


# [ORCH-GATE-COST-1] D4 · S7-CORE-30 (D-S7CORE29-02): the full SIT + unit suites, nightly. A repo whose repos.yaml
# entry says `full_gate_nightly: "HH:MM"` gets `orchestrator.py full-gate --repo <it> --trigger nightly` once per
# local day, at or after that time, as a scheduler step BETWEEN routes — only while the daemon is running (not
# paused) and idle (admission would admit a route now: no live route in any repo, memory above its floor). The
# run holds that repo's fire lock (orchestrator.py takes it), so no route starts over it. A window missed while
# paused or busy runs at the next idle moment the same day, or is logged SKIPPED when the day has ended.
FULL_GATE_NIGHTLY_KEY = "full_gate_nightly"
FULL_GATE_PREFIX = "full-gate-"          # orchestrator.py's FULL_GATE_PREFIX: its logs and state/full-gate-<repo>.json
FULL_GATE_CLOCK = datetime.now           # the scheduler's local clock — bound here so tests can replace it
FULL_GATE_WALL_S = 6 * 3600              # the daemon's backstop on one run; orchestrator.py's per-leg budgets end it first
_HHMM_RE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
_said_bad_schedule = set()
# [NIGHTLY-MISSED-FLAG-1] S7-CORE-85: 2026-12-15 a WSL reboot at 02:20 killed the daemon; no daemon
# was alive at 02:30, so nothing deferred the window and nothing said it was missed (a dead daemon sets no deferred_day,
# so the SKIPPED line never comes). At the first scheduler step after a start, a repo whose latest window passed with no
# run, deferral or SKIPPED on record is said MISSED once, with one record-only owner alert. Today's window then runs at
# the next idle moment as before (the catch-up full gate); an earlier day's (a daemon down across midnight) is covered
# by today's window, which is then still ahead and runs a full gate over the same main.
NIGHTLY_MISSED_VAR = "ORCH_NIGHTLY_MISSED"   # =off ⇒ no MISSED line and no alert (as before)


def missed_window(rec, hh: int, mm: int, now: datetime) -> Optional[str]:
    """[NIGHTLY-MISSED-FLAG-1] The day (YYYY-MM-DD) of the latest hh:mm window at or before `now` that no daemon saw:
    no run (ran_day), deferral or SKIPPED recorded for it and no full gate finished after it. A repo with no
    history (never ran: no ran_day and no last) says nothing. None otherwise."""
    if not isinstance(rec, dict) or not (rec.get("ran_day") or rec.get("last")):
        return None
    win = datetime.combine(now.date(), dtime(hh, mm))
    if now < win:
        win -= timedelta(days=1)
    day = win.date().isoformat()
    if str(rec.get("ran_day") or "") >= day:
        return None
    if day in (rec.get("deferred_day"), rec.get("skipped_day")):
        return None
    last = rec.get("last") if isinstance(rec.get("last"), dict) else {}
    if str(last.get("at") or "") >= win.isoformat():
        return None
    return day


# [NIGHTLY-MISSED-SAID-1] S7-CORE-102 (Kanban 2849; DR-2026-12-30-1; George 2026-12-30 10:47 ET "all recs", D-S7CORE101-10).
# From 12-27 to 12-30 the laptop was off or asleep: three nights had no full test and nothing said it, because the check
# above ran once for each daemon start and this daemon had only slept; the late test then began 83 s before the clock
# stepped back 12.8 s. Now:
#  · the daemon knows that it slept: two heartbeats more than OUTAGE_GAP_S apart. After a sleep, as after a start, a window
#    that passed without a run is said; the alert leads with how many nights had no test, the last PASS, its commit and age;
#  · a late test waits for a clock at rest on two facts only: a step of the clock (state/clock-steps.json), or a wake or a
#    boot of the MACHINE, in the last NIGHTLY_QUIET_MIN minutes (the step of 12-30 came 83 s after the test had begun, two
#    minutes after the wake). NIGHTLY_QUIET_MIN minutes at most, then it runs; no build of that repo goes in front of it
#    meanwhile. A daemon that was only started anew, a test that is late behind a build, a test on its time: no wait;
#  · orchestrator.py writes `due_at` and `began_late_min` into the result file; `status` line 1 says how old the last one is.
# ORCH_NIGHTLY_MISSED=off: no line, no alert and no wait. OUTAGE_PUSH=off beats no heart, so a sleep is not seen.
NIGHTLY_LATE_S = 60                  # a test that begins later than this after its time is late
NIGHTLY_QUIET_MIN = 10
WOKE_GAP_S = 5 * 60                  # two signs of life (one a minute) further apart than this: the machine stood still
WOKE_SUSPENDED_S = 5                 # so much more suspended time than at the last sign of life: it was suspended


def suspended_s() -> Optional[float]:
    """How long this machine has been suspended since it booted (boottime − monotonic), or None."""
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)
    except (AttributeError, OSError):
        return None


def machine_booted_at() -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(time.time() - time.clock_gettime(time.CLOCK_BOOTTIME))
    except (AttributeError, OSError, OverflowError, ValueError):
        return None


def nightly_missed_off() -> bool:
    return os.environ.get(NIGHTLY_MISSED_VAR, "").strip().lower() == "off"


def nights_missed(rec, day: str) -> int:
    """How many nights, `day` (missed_window's answer) the last of them, had no full test; at least 1."""
    last = rec.get("last") if isinstance(rec.get("last"), dict) else {}
    ran = max(str(rec.get("ran_day") or "")[:10], str(last.get("at") or "")[:10])
    try:
        return max(1, (datetime.fromisoformat(day) - datetime.fromisoformat(ran)).days)
    except (TypeError, ValueError):
        return 1


def age_words(at, now: datetime) -> str:
    """'3 d 7 h', '5 h 12 min' or '12 min'; 'age unknown' for a time that cannot be read or lies ahead."""
    try:
        mins = int((now - datetime.fromisoformat(str(at)).replace(tzinfo=None)).total_seconds() // 60)
    except (TypeError, ValueError):
        return "age unknown"
    if mins < 0:
        return "age unknown"
    d, h, m = mins // 1440, mins % 1440 // 60, mins % 60
    return f"{d} d {h} h" if d else f"{h} h {m} min" if h else f"{m} min"


def last_full_pass(repo: str) -> Optional[dict]:
    """{sha, at} of the newest full test of `repo` that ended PASS, from its result file and the history in it."""
    d = _read_json(ORCH_DIR / "state" / f"{FULL_GATE_PREFIX}{_marker_slug(repo)}.json")
    rows = [{"sha": d.get("sha"), "at": d.get("finished_at"), "outcome": d.get("outcome")}]
    rows += [h for h in reversed(d.get("history") or []) if isinstance(h, dict)]
    return next(({"sha": r.get("sha"), "at": r.get("at")} for r in rows if r.get("outcome") == "PASS"), None)


def nightly_missed_words(repo: str, rec, day: str, now: datetime) -> str:
    n, ok = nights_missed(rec, day), last_full_pass(repo)
    return (f"nightly test missed {n} night{'' if n == 1 else 's'}, last PASS "
            + (f"{str(ok['sha'] or '?')[:8]}, {age_words(ok['at'], now)} old" if ok else "none on record"))


def last_full_test_line(summary: dict, now: Optional[datetime] = None) -> str:
    """The status segment: how old each repo's last full test is; '' when none has a time."""
    now = now or datetime.now()
    said = [f"{name} {age_words(s['at'], now)} ago" for name, s in sorted((summary or {}).items()) if s.get("at")]
    return "🌙 last full test: " + ", ".join(said) if said else ""


def full_gate_schedule() -> dict:
    """{repo: (hour, minute, "HH:MM")} for each repos.yaml entry with a valid full_gate_nightly. A value that is
    not a quoted "HH:MM" is said once and not scheduled (unquoted, YAML reads 02:30 as the integer 150)."""
    try:
        repos = (yaml.safe_load(REPOS_CONFIG.read_text(encoding="utf-8")) or {}).get("repos") or {}
    except Exception:
        return {}
    out = {}
    for name, r in repos.items():
        if not isinstance(r, dict) or r.get(FULL_GATE_NIGHTLY_KEY) is None:
            continue
        raw = r[FULL_GATE_NIGHTLY_KEY]
        m = _HHMM_RE.fullmatch(raw.strip()) if isinstance(raw, str) else None
        if m:
            out[name] = (int(m.group(1)), int(m.group(2)), m.group(0))
        elif (name, repr(raw)) not in _said_bad_schedule:
            _said_bad_schedule.add((name, repr(raw)))
            print(f"[QUEUE] 🌙 full-gate {name}: {FULL_GATE_NIGHTLY_KEY}={raw!r} is not a quoted \"HH:MM\" — not scheduled")
    return out


def full_gate_summary() -> dict:
    """{repo: {"outcome", "at", "sha", "trigger", "log", "nightly"}} — each state/full-gate-<repo>.json the last
    full-gate wrote (nightly or on demand), and each scheduled repo (outcome None: never run)."""
    out = {}
    state_dir = ORCH_DIR / "state"
    for f in sorted(state_dir.glob(f"{FULL_GATE_PREFIX}*.json")) if state_dir.is_dir() else []:
        d = _read_json(f)
        if d:
            out[d.get("repo") or f.stem[len(FULL_GATE_PREFIX):]] = {
                k: d.get(src) for k, src in (("outcome", "outcome"), ("at", "finished_at"), ("sha", "sha"),
                                             ("trigger", "trigger"), ("log", "log"))}
    for name, (_, _, hhmm) in full_gate_schedule().items():
        out.setdefault(name, {"outcome": None})["nightly"] = hhmm
    return out


def full_gate_line(st: dict, summary: Optional[dict] = None) -> str:
    """What `status` adds to line 1: `full-gate clinical-mp: PASS 2026-10-17T02:41 a1b2c3d (nightly 02:30)` per
    repo, or `never run`, and a run the daemon has in hand. "" when no repo has a schedule or a result."""
    summary = full_gate_summary() if summary is None else summary
    running = st.get("full_gate_running") if isinstance(st.get("full_gate_running"), dict) else {}
    parts = []
    for name, s in sorted(summary.items()):
        when = f" (nightly {s['nightly']})" if s.get("nightly") else ""
        now = (f" — running now since {str(running.get('started_at') or '?')[:16]}"
               if running.get("repo") == name else "")
        if s.get("outcome"):
            parts.append(f"full-gate {name}: {s['outcome']} {str(s.get('at') or '?')[:16]} "
                         f"{str(s.get('sha') or '?')[:7]}{when}{now}")
        else:
            parts.append(f"full-gate {name}: never run{when}{now}")
    return " | ".join(parts)


# [PILOT-REFRESH-SCHEDULE-1] George 2026-12-07 14:37 ET on O-1: "o1 is too much, may be we can do this every other
# day or on demand". The synthetic pilot (:3006 / :8116 / its daemon) is refreshed by scripts/pilot_refresh.py
# (PILOT-REFRESH-1: new tree, switch with a health check, the scripted T1 journey PILOT-T1-JOURNEY-1, rollback on any
# FAIL). The daemon runs it as a scheduler step BETWEEN routes, like the nightly full gate: once a day at most, only
# after that day's nightly full gate PASSED (never on a red or BLOCKED nightly), every `every_days` (2) days, never
# while a route gates, a full gate runs, a tester FREEZE marker or an owner STOP marker exists, and only while the
# daemon runs (not paused) and admission would admit a route. On demand: `queue_daemon.py pilot-refresh`. A refresh
# started on demand holds the queue: no route fires while state/pilot-refresh-running.json names a live pid.
# Kill switch: config/pilot-refresh.json {"scheduled": false} (the on-demand command still works).
PILOT_REFRESH_CLOCK = datetime.now        # bound here so tests can replace it
PILOT_REFRESH_WALL_S = 2 * 3600           # the daemon's backstop on one scheduled refresh (build + T1 ≈ 40 min)
PILOT_REFRESH_NOT_BEFORE = dtime(3, 45)   # its npm ci + vite build is a heavy leg: never inside 02:30–03:45 ET
PILOT_REFRESH_USAGE = "pilot-refresh [--dry-run] [--sha <full sha>] [--foreground]"


def pilot_refresh_module():
    """scripts/pilot_refresh.py, imported with its ORCH_DIR bound to this module's (tests patch ORCH_DIR)."""
    scripts = str(ORCH_DIR / "scripts") if (ORCH_DIR / "scripts" / "pilot_refresh.py").is_file() else \
        str(Path(__file__).resolve().parent / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import pilot_refresh
    pilot_refresh.ORCH_DIR = ORCH_DIR
    return pilot_refresh


def pilot_refresh_busy() -> Optional[str]:
    """None, or the words saying a pilot refresh is running now (its marker names a live pid)."""
    run = _read_json(ORCH_DIR / "state" / "pilot-refresh-running.json")
    pid = run.get("pid")
    if pid and _pid_alive(pid) is not False:
        return (f"a pilot refresh is running (pid {pid}, {run.get('trigger', '?')}, since "
                f"{str(run.get('started_at') or '?')[:16]}, phase {run.get('phase', '?')}) — no route fires over it")
    return None


def pilot_refresh_cli(args: list) -> int:
    """`queue_daemon.py pilot-refresh [--dry-run] [--sha S] [--foreground]` — on demand. --dry-run: the plan, read-only.
    Otherwise the guards first (STOP, FREEZE, a route gating, a full gate, a refresh running): any ⇒ exit 3, nothing
    started. Then the refresh starts DETACHED (its own session; log in logs/pilot-refresh/) and this exits 0 with its pid
    — or, with --foreground, runs here and exits with its code."""
    opts, rest = {"dry": False, "fg": False, "sha": None}, list(args)
    while rest:
        a = rest.pop(0)
        if a == "--dry-run" and not opts["dry"]:
            opts["dry"] = True
        elif a == "--foreground" and not opts["fg"]:
            opts["fg"] = True
        elif a == "--sha" and opts["sha"] is None and rest and re.fullmatch(r"[0-9a-f]{40}", rest[0]):
            opts["sha"] = rest.pop(0)
        else:
            print("Usage: python3 queue_daemon.py " + PILOT_REFRESH_USAGE, file=sys.stderr)
            return 2
    pr = pilot_refresh_module()
    sha_args = ["--sha", opts["sha"]] if opts["sha"] else []
    if opts["dry"]:
        return pr.main(["plan", *sha_args])
    cfg, host = pr.config(), pr.Host()
    bl = pr.blockers(cfg, host)
    if bl:
        for b in bl:
            print(f"⛔ pilot-refresh not started — {b}")
        return 3
    if opts["fg"]:
        return pr.main(["run", *sha_args])
    log_dir = LOG_DIR / "pilot-refresh"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"refresh-{datetime.now():%Y%m%d-%H%M%S}.log"
    with open(log_path, "a", encoding="utf-8") as lf:
        # its log lines go to log_path through PILOT_REFRESH_LOG (and the path is recorded with its result);
        # a traceback goes there through stderr
        proc = subprocess.Popen([sys.executable, "-u", str(ORCH_DIR / "scripts" / "pilot_refresh.py"), "run", *sha_args],
                                cwd=str(ORCH_DIR), stdout=subprocess.DEVNULL, stderr=lf, start_new_session=True,
                                env={**os.environ, "PILOT_REFRESH_LOG": str(log_path)})
    print(f"▶ pilot refresh started on demand — pid {proc.pid}; log {log_path}; "
          f"watch: ./qstat.sh or python3 scripts/pilot_refresh.py status")
    return 0


def route_phase(log_path) -> str:
    """[ORCH-CAPACITY-1] C4: the phase (Toni / build / SIT / unit / …) a route's log last entered."""
    phase = "before Toni (pre-fire, branch, worktree)"
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                phase = next((name for name, rx in ROUTE_PHASES if rx.search(line)), phase)
    except OSError:
        return "unknown (the route log is unreadable)"
    return phase


SIDE_CLAIM_TAG = "side"      # [PARALLEL-ORCH-ROUTE-1] the side lane's admission claim: state/admitted-<pid>-side.json


def route_command(brief, repo: str, model: str, effort: str, claim, auth_checked: Optional[str]) -> str:
    """The shell command a daemon fire runs (run_loop's, moved here unchanged; the side lane runs the same)."""
    return (
        f"cd {ORCH_DIR} && unset ANTHROPIC_API_KEY && "
        + (f"{executor_auth.CHECKED_VAR}={shlex.quote(auth_checked)} " if auth_checked else "")
        + f"{admission.CLAIM_ENV}={shlex.quote(str(claim))} "
        f"python3 -u orchestrator.py run {brief} --approve "
        f"--repo {repo} --model {model} --effort {effort}"
    )


def route_log_path(repo_name: str, batch_name: str, when: datetime) -> Path:
    """ORCH-STDOUT-1: where a daemon-fired route's full stdout+stderr goes —
    logs/<log_subdir>/orch-<stem>-<ts>.log, beside fire_toni's toni-<stem>-<ts>.log (same
    directory, stem and timestamp shape; `orch-` says whose output it is).

    The parent is created here. If that fails the path is still returned: the open in
    _run_route then fails as a spawn error (-2), and the post-route oracle reports the
    recorded path as log-missing rather than the daemon thread dying on it.
    """
    path = LOG_DIR / _log_subdir(repo_name) / f"orch-{Path(batch_name).stem}-{when:%Y%m%d-%H%M%S}.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"[QUEUE] could not create {path.parent}: {e}")
    return path


# ── [ORCH-TONI-GUARDS-1] kill / unkill ──────────────────────────────────────────────────────────────────────────
def _proc_table() -> dict:
    """{pid: (ppid, pgid, state)} for every process /proc shows. A process that ends mid-read is left out."""
    table = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            f = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
            table[int(d)] = (int(f[1]), int(f[2]), f[0])
        except (OSError, IndexError, ValueError):
            continue
    return table


def fire_process_groups(table: Optional[dict] = None) -> list:
    """Each live fire, and every process group in the tree under it.
    A fire is a child of a live route's orchestrator process (the pid in a running*.json marker, at the root or in
    state/) that leads its own process group, as fire_toni's Popen(preexec_fn=os.setsid) makes it.
    Every group in the tree is included because the CLI starts each Bash command in a session of its own: killing
    the fire's group alone would leave a running command behind.
    Never included: the orchestrator's group (the daemon's) or this process's.
    Returns [{"batch", "repo", "orch_pid", "leader", "groups", "pids"}]."""
    table = _proc_table() if table is None else table
    children: dict = {}
    for pid, (ppid, _pgid, _state) in table.items():
        children.setdefault(ppid, []).append(pid)
    state_dir = ORCH_DIR / "state"
    markers = sorted(ORCH_DIR.glob("running*.json")) + (sorted(state_dir.glob("running*.json"))
                                                         if state_dir.is_dir() else [])
    fires, seen, own = [], set(), os.getpgrp()
    for m in markers:
        data = _read_json(m)
        opid = data.get("pid")
        if not isinstance(opid, int) or isinstance(opid, bool) or opid not in table or table[opid][2] == "Z":
            continue
        for leader in sorted(children.get(opid, [])):
            if leader in seen or table[leader][1] != leader:
                continue
            tree, todo = [], [leader]
            while todo:
                p = todo.pop()
                tree.append(p)
                todo.extend(children.get(p, []))
            seen.update(tree)
            groups = sorted({table[p][1] for p in tree} - {own, table[opid][1]})
            fires.append({"batch": data.get("batch_id") or Path(str(data.get("batch_file") or "?")).stem,
                          "repo": data.get("repo") or "?", "orch_pid": opid, "leader": leader,
                          "groups": groups, "pids": sorted(tree)})
    return fires


def _live_groups(groups) -> list:
    """The groups in `groups` with a member that is not a zombie."""
    live = {pgid for _ppid, pgid, state in _proc_table().values() if state != "Z"}
    return [g for g in groups if g in live]


def _signal_groups(groups, sig) -> None:
    for g in groups:
        try:
            os.killpg(g, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _kill_say(line: str) -> None:
    """One kill-switch line: printed, and appended to logs/kill-switch.log with a timestamp."""
    print(line)
    log = ORCH_DIR / "logs" / KILL_LOG_NAME
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {line}\n")
    except OSError as e:
        print(f"🛡 kill switch: could not append to {log}: {e}")


def kill(reason: str, grace_s: Optional[float] = None) -> int:
    """`queue_daemon.py kill [--reason "<text>"]`. Writes KILL first, so the hook denies the next tool call at once.
    A KILL already there is kept with its first reason. Then the running fire's process groups get SIGTERM, and
    SIGKILL for whatever is still alive after the grace. Exit 1 only when KILL could not be written."""
    grace = KILL_GRACE_S if grace_s is None else grace_s
    p, prior, rc = kill_file(), read_kill(), 0
    if prior is None:
        try:
            _write_json_atomic(p, {"reason": reason, "at": datetime.now().isoformat(timespec="seconds"),
                                   "by": f"queue_daemon.py kill (pid {os.getpid()})"})
            state = f"KILL written ({p})"
        except OSError as e:
            state, rc = f"KILL NOT written ({p}: {e}), so the hook does not see it", 1
    else:
        state = f"KILL already present ({p}: {prior.get('reason') or NO_REASON}, since {prior.get('at') or '?'}), kept"
    fires = fire_process_groups()
    groups = sorted({g for f in fires for g in f["groups"]})
    if not fires:
        what = "no live fire (no running*.json pid has a fire under it)"
    else:
        _signal_groups(groups, signal.SIGTERM)
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline and _live_groups(groups):
            time.sleep(0.1)
        left = _live_groups(groups)
        _signal_groups(left, signal.SIGKILL)
        what = "; ".join(f"fire {f['batch']} (repo {f['repo']}, orchestrator pid {f['orch_pid']}): pgid {f['leader']}"
                         + (f" + Bash command group(s) {', '.join(str(g) for g in f['groups'] if g != f['leader'])}"
                            if len(f["groups"]) > 1 else "") for f in fires)
        what += (f" — SIGTERM; SIGKILL after {grace:g}s to {len(left)} group(s) still alive: "
                 f"{', '.join(map(str, left))}" if left else f" — SIGTERM; all gone within {grace:g}s")
    _kill_say(f"🛡 KILL — {reason}: {state}; {what}. Nothing fires until "
              f"`python3 queue_daemon.py unkill --reason \"<text>\"`")
    _ledger("kill", reason=reason, written=prior is None and rc == 0, kept_prior=prior is not None,
            fires=[f["batch"] for f in fires], groups=groups)   # [ORCH-LEDGER-CHAIN-1]
    return rc


def unkill(reason: str) -> int:
    """`queue_daemon.py unkill --reason "<text>"`: removes KILL and logs it with the reason it had. Exit 1 when KILL
    is still there afterwards."""
    p, prior = kill_file(), read_kill()
    if prior is None:
        _kill_say(f"🛡 UNKILL — {reason}: no KILL at {p}, nothing to lift")
        return 0
    try:
        if p.is_dir() and not p.is_symlink():
            p.rmdir()
        else:
            p.unlink()
    except OSError as e:
        _kill_say(f"🛡 UNKILL FAILED — {reason}: {p} not removed ({e}); every fire's tool calls stay denied")
        return 1
    _kill_say(f"🛡 UNKILL — {reason}: {p} removed (it said: {prior.get('reason') or NO_REASON}, since "
              f"{prior.get('at') or '?'}). The daemon fires again at its next poll; a stop-on-failure pause still "
              f"needs `resume`")
    _ledger("unkill", reason=reason, lifted_reason=prior.get("reason"), lifted_at=prior.get("at"))   # [ORCH-LEDGER-CHAIN-1]
    return 0


def _kill_args(cmd: str, args: list) -> Optional[str]:
    """The reason given to `kill` / `unkill`: `--reason <text>`, not blank. For unkill it is required; kill without
    it gets NO_REASON. None ⇒ usage, exit 2, nothing written."""
    if not args and cmd == "kill":
        return NO_REASON
    if len(args) == 2 and args[0] == "--reason" and args[1].strip():
        return args[1].strip()
    return None


# ── [TEST-TURN-BETWEEN-1] one test turn between two builds (D-S7CORE97-14, George 2026-12-24 19:32 ET "e2 yes") ──────────
# When a route has just ended and a SAFETY bundle holds the test slot, or is next in its line, the next queued route waits for that
# ONE turn, then the queue goes on. scripts/slot_turn.py reads the slot and judges; its limits: one turn per ended route, 30 min
# from the route's end, a dead, stuck or silent turn gives way at once, a P0 brief is never held (a P1 is). It is no pause: the
# status stays `running` with `waiting: … waits for the test turn of <bundle>, since HH:MM`; a pause, a stop and KILL win at every
# poll. Any doubt ⇒ no wait. Off: ORCH_TEST_TURN=off (a restart), or the file state/test-turn.off (read at every look).
TEST_TURN_ENV = "ORCH_TEST_TURN"
TEST_TURN_OFF_FILE = "test-turn.off"
TEST_TURN_READ_S = 10             # the slot is read in a thread; no answer in this time ⇒ no wait
TEST_TURN_CLOCK = datetime.now    # bound here so tests can move it


def turn_wait_off() -> bool:
    return os.environ.get(TEST_TURN_ENV, "").strip().lower() == "off" or (ORCH_DIR / "state" / TEST_TURN_OFF_FILE).exists()


def slot_lock_path() -> Path:
    """The lock of the lanes' one test slot, from this module's own folder (a test's folder has a slot of its own, or none)."""
    return ORCH_DIR.parent / "_eos" / "s7core59" / "heavy.lock"


def slot_turn_module():
    scripts = str(Path(__file__).resolve().parent / "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)
    import slot_turn
    return slot_turn


class QueueDaemon:
    """Background queue processor for Toni batches."""

    def __init__(self):
        self.status = "idle"
        self.current_batch = None
        self.current_process = None
        self.completed = []
        self.failed = []
        self.stopped = []              # [ORCH-HANDBACK-STOP-STATUS-1] G-6: exit EXIT_STOPPED routes
        self.held = []                 # [ORCH-MERGE-HOLD-1] exit EXIT_HELD routes
        self.consecutive_count = 0
        self.started_at = None
        self.code = None                 # [DAEMON-STALE-CODE-1] set at the start of the loop; persisted
        self.config = {
            # S7-CORE-11: raised from 10. The cap is a runaway guard, not a budget —
            # it counts across daemon restarts from the persisted state, so a queue
            # loaded with a week's increments silently stalls part-way. It did, at
            # 10, with two briefs left and nothing wrong.
            "max_consecutive": 25,
            "cooldown_seconds": 30,
            "stop_on_failure": True,
            # S7-CORE-11: the daemon predates --repo, --model and --effort, and its
            # 45-minute kill predates routes that legitimately run 40-60 min.
            # [ORCH-YORSIE-SAFETY-1] no "repo" here: a brief names its own or is refused.
            # [EXECUTOR-DEFAULT-1] canon_assert's one default, or TONI_MODEL / TONI_EFFORT at start.
            **dict(zip(EXECUTOR_KEYS, executor_default(os.environ))),
            # [ORCH-CAPACITY-1] C4: no "timeout_seconds". The fixed 11400 s killed route 122 in its unit gate,
            # inside orchestrator.py's own 162 min + gates; each route's wall is derived (admission.route_wall).
        }
        # [QUEUE-PAUSE-OPAQUE] P-PAUSE: why and since when, None while not paused; the last control
        # request applied; whether THIS object is the running daemon (run_loop sets it) — a CLI
        # object's save never overwrites DAEMON_OWNED_KEYS.
        self.paused_reason = None
        self.paused_at = None
        self.control_ack = 0
        self.control_result = None
        self.is_daemon = False
        self._held_markers = set()   # P-STALE: markers already reported HOLD, said once each
        self.persisted_executor = {}   # [EXECUTOR-DEFAULT-1] read from queue-state.json, never applied
        self.persisted_repo = None     # [ORCH-YORSIE-SAFETY-1] the old default's persisted value, never applied
        self.refused = []              # [ORCH-YORSIE-SAFETY-1] briefs refused unfired — not routes
        self.start_running = False     # [ORCH-CONTROL-SCOPE-1] C2: `--start-running` — fire a queued start at once
        self._pending_notice = None    # [ORCH-LANE-1] O2: a pause notice written, not yet sent
        self.waiting = None            # [ORCH-CAPACITY-1] C1: why admission holds the next brief, None when not
        self._waiting_said = None      # C1: the reason last logged — one line per change of reason
        self._kill_said = None         # [ORCH-TONI-GUARDS-1] the KILL last logged — one line per KILL
        self.persisted_timeout = None  # C4: a persisted timeout_seconds, reported at start, never applied
        self.depends_waiting = {}      # [ORCH-DEPENDS-ON-1] D4: {queued brief: the queued stems it waits on}
        self._depends_unmovable = set()   # D4: held briefs that would not leave queue/ — passed over, said once
        # [ORCH-GATE-COST-1] D4: per repo {"ran_day", "deferred_day", "deferred", "skipped_day", "last"} — persisted, so
        # a restart never runs a second full gate the same day; and the run in hand, None between runs
        self.full_gate = {}
        self.full_gate_running = None
        self._missed_checked = False   # [NIGHTLY-MISSED-FLAG-1] the missed-window check runs once per daemon start
        self._alive_at = None            # [NIGHTLY-MISSED-SAID-1] the last heartbeat of this daemon; how long the machine had
        self._suspended_at = None        # been suspended then; when it last woke; the sleep (from, to) not yet looked at for
        self._woke_at = None             # a missed window; {repo: (due, since)} of a late test that waits for the clock, and
        self._slept = None               # the repos whose test waits now
        self._late_from, self._late_waits = {}, set()
        self._empty_said = None          # [QUEUE-EMPTY-AFTER-RED-1] (the red, the ten minutes) looked at last
        # [PILOT-REFRESH-SCHEDULE-1] the day the scheduled pilot refresh was judged (run or skipped), and what was
        # last said about a refresh holding the queue — in memory; the refresh's own state is state/pilot-refresh.json
        self.pilot_refresh_day = None
        self._pilot_busy_said = None
        # [ORCH-QUEUE-PARK-RED-1] SD-2: the product reds since the last pass/stop (two in a row stop the queue); the
        # automatic re-check queued after a BLOCKED(environment) red (fired next, alone); briefs passed over because
        # they share ALLOWED paths with a parked brief — said once each.
        self.product_reds = []
        self.recheck = None
        self.park_waiting = {}
        self._passed_over = set()        # [PREDECESSOR-RETIRED-1] (parked brief, its next cut), each said once
        self._timeout_alerts = []        # [ORCH-TIMEOUT-PARKS] (kind, text, key) to push once self.lock is free
        # [RED-MAIN-LANE-1] the red-on-main verdict the queue is paused on ({brief, repo, error, at}; persisted), the
        # brief firing through that pause (None when none), and the briefs already said not to qualify.
        self.red_on_main = None
        self._lift_asked, self._lift_green = None, None     # [RED-ON-MAIN-LIFTS-1] what was judged last; the green main
        self.red_lane = None
        self._red_lane_said = {}
        # [ORCH-RESUME-GUARD-1] each George-only pause lifted by owner-resume: {id, pause, stop, by, words, requested_at,
        # applied_at} — persisted, the last OWNER_RESUMES_KEPT
        self.owner_resumes = []
        # [PARALLEL-ORCH-ROUTE-1] the side lane: the repo of the route run_loop is firing, and the one side route
        self.main_repo = None
        self.side_batch = None
        self.side_process = None
        self.side_thread = None
        self._side_said = None
        self.idle_since = None           # [QUEUE-DRY-LINE-1] set by the daemon's own loop; a saved one is carried by
        self.dry_census = None           # [DRY-SPELL-RESTART-1] at the first dry step, not loaded here
        self._dry_census_live = False
        self._saved_dry = None           # [DRY-SPELL-RESTART-1] {since, census} from the state file at load
        self.prior_beat = None           # [OUTAGE-PUSH-1] the last daemon's heartbeat (start_heartbeat)
        self._died = []                  # [OUTAGE-PUSH-1] [(route, repo)] whose dead marker this start cleared
        self._outage_nightly = set()     # [OUTAGE-PUSH-1] (repo, day) the outage alert already names
        self._finish_red_at = None       # [FINISH-RED-WAKE-1] monotonic time of the last finish-red scan
        self._state_saved = False        # [STATE-FILE-OWNER-1] has this daemon written its state once?
        self._cancel_early = None        # [CANCEL-BEFORE-PROCESS-1] the brief cancelled before its process was recorded
        self.memory_lost = False         # [STATE-FILE-OWNER-1] a start that refused the state and had no copy of its own
        self.test_turn = None            # [TEST-TURN-BETWEEN-1] the record scripts/slot_turn.py judges; persisted
        self.lock = threading.Lock()
        self._ensure_dirs()
        self._load_state()

    def _ensure_dirs(self):
        QUEUE_DIR.mkdir(parents=True, exist_ok=True)
        QUEUE_DONE.mkdir(parents=True, exist_ok=True)
        QUEUE_FAILED.mkdir(parents=True, exist_ok=True)

    def _load_state(self):
        if QUEUE_STATE.exists():
            try:
                data = json.loads(QUEUE_STATE.read_text())
                self.completed = data.get("completed", [])
                self.failed = data.get("failed", [])
                self.stopped = data.get("stopped", [])
                self.held = data.get("held", [])
                self.refused = data.get("refused", [])
                self.persisted_executor = _executor_of(data)
                self.persisted_repo = (data.get("config") or {}).get("repo")
                self.persisted_timeout = (data.get("config") or {}).get("timeout_seconds")
                self.config.update({k: v for k, v in (data.get("config") or {}).items()
                                    if k not in EXECUTOR_KEYS and k not in ("repo", "timeout_seconds")})
                self.consecutive_count = data.get("consecutive_count", 0)
                fg = data.get("full_gate_nightly")
                self.full_gate = fg if isinstance(fg, dict) else {}
                ack = data.get("control_ack")
                self.control_ack = ack if isinstance(ack, int) and not isinstance(ack, bool) else 0
                rom = data.get("red_on_main")                    # [RED-MAIN-LANE-1]
                self.red_on_main = rom if isinstance(rom, dict) else None
                ors = data.get("owner_resumes")                  # [ORCH-RESUME-GUARD-1]
                self.owner_resumes = ors if isinstance(ors, list) else []
                turn = data.get("test_turn")                     # [TEST-TURN-BETWEEN-1] a wait outlives a restart
                self.test_turn = turn if isinstance(turn, dict) else None
                since = data.get("idle_since")                   # [DRY-SPELL-RESTART-1]
                if isinstance(since, str) and since:
                    cen = data.get("dry_census")
                    self._saved_dry = {"since": since, "census": cen if isinstance(cen, dict) else None}
            except Exception:
                pass

    def _save_state(self):
        try:
            data = {
                "daemon_status": self.status,
                "started_at": self.started_at,
                "code": getattr(self, "code", None),   # [DAEMON-STALE-CODE-1]
                "current_batch": self.current_batch,
                "paused_reason": self.paused_reason,   # [QUEUE-PAUSE-OPAQUE] P-PAUSE
                "paused_at": self.paused_at,
                "pid": os.getpid(),
                "control_ack": self.control_ack,       # P-RESUME: the last request applied
                "control_result": self.control_result,
                "waiting": self.waiting,               # [ORCH-CAPACITY-1] C1
                "depends_waiting": self.depends_waiting,   # [ORCH-DEPENDS-ON-1] D4
                "red_on_main": self.red_on_main,       # [RED-MAIN-LANE-1]
                "red_lane": self.red_lane,
                "side_batch": getattr(self, "side_batch", None),   # [PARALLEL-ORCH-ROUTE-1]
                "idle_since": getattr(self, "idle_since", None),   # [QUEUE-DRY-LINE-1]
                "dry_census": getattr(self, "dry_census", None),
                "test_turn": getattr(self, "test_turn", None),     # [TEST-TURN-BETWEEN-1]
                "owner_resumes": self.owner_resumes[-OWNER_RESUMES_KEPT:],   # [ORCH-RESUME-GUARD-1]
                "full_gate_nightly": self.full_gate,   # [ORCH-GATE-COST-1] D4
                "full_gate_running": self.full_gate_running,
                "queue": [f.name for f in self._scan_queue()],
                "completed": self.completed[-30:],
                "failed": self.failed[-15:],
                "stopped": self.stopped[-15:],
                "held": self.held[-15:],
                "refused": self.refused[-15:],
                "config": self.config,
                "consecutive_count": self.consecutive_count,
                "updated_at": datetime.now().isoformat()
            }
            if not self.is_daemon:
                prior = read_persisted_state()
                data.update({k: prior.get(k) for k in DAEMON_OWNED_KEYS})
                # [EXECUTOR-DEFAULT-1] the model/effort on disk are the ones the DAEMON resolved
                data["config"] = {**self.config, **_executor_of(prior)}
            mark = test_run_mark() or (None if self.is_daemon else prior.get("test_run"))   # [STATE-FILE-OWNER-1]
            if mark:
                data["test_run"] = mark
            _write_json_atomic(QUEUE_STATE, data)
            self._state_saved = bool(self.is_daemon)
            if self.is_daemon and own_state_file().parent.is_dir():
                _write_json_atomic(own_state_file(), data)
        except Exception:
            pass

    def _own_state_step(self) -> Optional[str]:
        """[STATE-FILE-OWNER-1] queue-state.json is the running daemon's. One that carries another pid or another start, or a
        test run's mark, was written by somebody else: this daemon's own state goes back at once, one line says so.
        A CLI call keeps the daemon's pid and start (DAEMON_OWNED_KEYS). Never raises; returns the line, None when fine."""
        try:
            if not (self.is_daemon and self._state_saved) or self.status == "stopped" or not self.lock.acquire(timeout=5):
                return None
            try:
                st = _read_json(QUEUE_STATE)
                if (st.get("pid"), st.get("started_at")) == (os.getpid(), self.started_at) and (
                        not st.get("test_run") or test_run_mark()):
                    return None
                self._save_state()
            finally:
                self.lock.release()
            said = (f"it said {st.get('daemon_status')} ({st.get('paused_reason') or '-'}), pid {st.get('pid')}, written "
                    f"{st.get('updated_at')}" if st else "it was missing or not readable")
            line = f"{QUEUE_STATE.name} was not this daemon's (pid {os.getpid()}): {said} — own state written back"
            print(f"[QUEUE] ⚠ {line}")
            return line
        except Exception as e:                     # never takes the daemon down
            print(f"[QUEUE] ⚠ the owner of {QUEUE_STATE.name} was not checked ({e})")
            return None

    def _scan_queue(self):
        """The queued briefs in fire order. [STEM-TIER-ORDER-1] (Kanban 1429): by tier first — a `tier=` on the brief's
        `#!queue` header when it names a queue tier, else the tier its stem's leading zeros give (the old order) —
        then by file name (prefire.queue_order_key, one reader for the daemon and prefire)."""
        if not QUEUE_DIR.exists():
            return []
        return sorted((f for f in QUEUE_DIR.glob("*.md") if f.is_file()), key=prefire.queue_order_key)

    def get_status(self):
        with self.lock:
            queue_files = self._scan_queue()
            elapsed = None
            if self.current_batch and self.current_batch.get("started_at"):
                try:
                    st = datetime.fromisoformat(self.current_batch["started_at"])
                    elapsed = (datetime.now() - st).total_seconds()
                except Exception:
                    pass
            return {
                "daemon_status": self.status,
                "paused_reason": self.paused_reason,
                "paused_at": self.paused_at,
                "waiting": self.waiting,
                "depends_waiting": self.depends_waiting,   # [ORCH-DEPENDS-ON-1] D4
                "depends_held": depends_held(),
                "parked": parked_briefs(),                # [ORCH-QUEUE-PARK-RED-1]
                "safety_parked": safety_parked_files(parked_briefs()),   # [SAFETY-RED-PARK-1] QS-1
                "timeout_parked": timeout_parked_files(parked_briefs()),   # [ORCH-TIMEOUT-PARKS]
                "park_waiting": dict(self.park_waiting),
                "started_at": self.started_at,
                "current_batch": self.current_batch,
                "current_elapsed_s": elapsed,
                "current_elapsed_fmt": f"{elapsed/60:.1f}m" if elapsed else None,
                "queue": [{"name": f.name, "size": f.stat().st_size} for f in queue_files],
                "queue_count": len(queue_files),
                "completed": with_outcomes(self.completed[-10:]),   # [ORCH-QSTAT-PARTIAL-1] each with its outcome
                "failed": with_outcomes(self.failed[-5:]),   # [ORCH-QSTAT-PARTIAL-1] each with its outcome
                "stopped": with_outcomes(self.stopped[-5:]),   # [ORCH-QSTAT-PARTIAL-1] each with its outcome
                "held": with_outcomes(self.held[-5:]),   # [ORCH-QSTAT-PARTIAL-1] each with its outcome
                "merge_held": held_briefs(),              # [ORCH-MERGE-HOLD-1]
                "refused": self.refused[-5:],
                "config": self.config,
                "consecutive_count": self.consecutive_count,
                "completed_total": len(self.completed),
                "failed_total": len(self.failed),
                "stopped_total": len(self.stopped),
                "held_total": len(self.held)
            }

    def enqueue(self, batch_path):
        src = Path(batch_path).expanduser().resolve()
        refusal = stop_refusal()   # [TICK-STOP-MARKER-1] first: nothing is read or copied while an owner STOP stands
        if refusal:
            return {"ok": False, "error": f"{src.name} not enqueued — {refusal}",
                    "stop_marker": [str(p) for p in stop_markers()]}
        if not src.exists():
            return {"ok": False, "error": f"File not found: {batch_path}"}
        if not src.name.endswith(".md"):
            return {"ok": False, "error": "Only .md batch files accepted"}
        # [ORCH-PREFIRE-DRYRUN-GATE-1] Kanban 727, SD-6(a): a brief without the author's pasted dry run is not copied
        # in — prefire's DRY, the same reading the fire applies. PREFIRE_DRYRUN=off skips it (said by the fire).
        problems = prefire.enqueue_problems(src, REPOS_CONFIG)
        problems += prefire.refire_problems(src)          # [REFIRE-CAP-2] H-2: a third attempt goes to George first
        if problems:
            return {"ok": False, "error": f"{src.name} not enqueued — " + " · ".join(problems)}
        self._ensure_dirs()
        dst = QUEUE_DIR / src.name
        shutil.copy2(str(src), str(dst))
        said = record_enqueued(dst.name)                  # [QUEUE-WAIT-RECORD-1]
        if said:
            print(f"[QUEUE] {said}")
        self._save_state()
        return {"ok": True, "queued": src.name, "queue_count": len(self._scan_queue())}

    def _mark_paused(self, reason: str, say: bool = True, detail: Optional[str] = None):
        """[QUEUE-PAUSE-OPAQUE] P-PAUSE: every transition into `paused` says why and since when. The
        caller saves, holding the lock where it has to — this takes none. `say=False`: the caller prints
        its own line (a start says once which way it went). `detail`: the notice's `detail` key
        ([ORCH-EXECUTOR-AUTH-PROBE-1] G-C2)."""
        self.status = "paused"
        self.paused_reason = reason
        self.paused_at = datetime.now().isoformat()
        if say:
            print(f"[QUEUE] PAUSED — {reason}. Resume without a restart: {resume_command(reason)}")
        self._write_pause_notice(detail)

    def _write_pause_notice(self, detail: Optional[str] = None):
        """[ORCH-LANE-1] O2: the notice of the pause just taken, on disk at once; Slack follows from
        run_loop's next poll (_send_pause_notice), never under the lock. Only the daemon announces: a CLI
        object's pause is not the daemon's (DAEMON_OWNED_KEYS)."""
        if not self.is_daemon:
            return
        queue = self._scan_queue()
        notice = {"reason": self.paused_reason, "at": self.paused_at,
                  "next_brief": queue[0].name if queue else None, "queued": len(queue),
                  "resume": resume_command(self.paused_reason), "pid": os.getpid(), "slack": None}
        if detail:
            notice["detail"] = detail
        try:
            pause_notice_file().parent.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(pause_notice_file(), notice)
        except OSError as e:
            print(f"[QUEUE] could not write {pause_notice_file()}: {e}")
        self._pending_notice = notice

    def _cap_at_start(self) -> Optional[str]:
        """[CAP-STALL-START-1] a start whose count (read from queue-state.json) is at the cap: one line, and — when the
        start paused — the gemma-step alert. None below the cap. Never resets, resumes or fires anything."""
        cap = self.config.get("max_consecutive")
        try:
            at_cap = int(self.consecutive_count) >= int(cap)
        except (TypeError, ValueError):
            return None
        if not at_cap:
            return None
        if self.status != "paused":
            return (f"[QUEUE] ⚠ consecutive count {self.consecutive_count} carried from {QUEUE_STATE.name} is at the cap "
                    f"{cap}: the loop pauses max-consecutive:{cap} at once — Gemma: {cap_reset_command()}")
        said = cap_stall_push(self.paused_reason, self.paused_at, self.consecutive_count, cap,
                              f"the start read count {self.consecutive_count} from {QUEUE_STATE.name}")
        return (f"[QUEUE] ⚠ consecutive count {self.consecutive_count} carried from {QUEUE_STATE.name} is at the cap "
                f"{cap}: a bare resume will be refused — Gemma: {cap_reset_command()} · gemma-step alert — {said}")

    def _send_pause_notice(self):
        """[ORCH-LANE-1] O2: send the notice _write_pause_notice left, outside the lock — a Slack call can
        take its whole timeout — and record what happened in the notice while that pause still stands."""
        notice, self._pending_notice = self._pending_notice, None
        if not notice:
            return
        notice["slack"] = notify_slack(pause_notice_text(notice))
        if self.status == "paused" and self.paused_reason == notice["reason"]:
            try:
                _write_json_atomic(pause_notice_file(), notice)
            except OSError:
                pass
        print(f"[QUEUE] 📣 pause notice {pause_notice_file()} — {notice['slack']}")
        why = owner_stop(notice.get("reason"))
        if why:                                   # [OWNER-STOP-ALERT-1] a stop only George lifts: to him, at once, alone
            said = owner_push("owner-stop", owner_stop_alert_text(notice, why),
                              key=f"owner-stop:{notice.get('reason')}:{notice.get('at')}")
            print(f"[QUEUE] 🚨 owner alert (a stop only George lifts) — {said}")
        elif str(notice.get("reason") or "").startswith("max-consecutive:"):   # [CAP-STALL-REFUSED-1]
            said = cap_stall_push(notice.get("reason"), notice.get("at"), self.consecutive_count,
                                  self.config.get("max_consecutive"), "the daemon paused at the cap")
            print(f"[QUEUE] 🔔 gemma-step alert (the consecutive cap) — {said}")

    def _clear_pause_notice(self):
        """[ORCH-LANE-1] O2: leaving the pause removes its notice, and an unsent one is not sent."""
        self._pending_notice = None
        if self.is_daemon:
            try:
                pause_notice_file().unlink(missing_ok=True)
            except OSError as e:
                print(f"[QUEUE] could not remove {pause_notice_file()}: {e}")

    def pause(self, reason: str = "operator"):
        with self.lock:
            if self.status in ("running", "idle"):
                self._mark_paused(reason)
                self._save_state()
        return {"ok": True, "status": self.status}

    def resume(self):
        with self.lock:
            if self.status == "paused":
                self.status = "running"
                self.paused_reason = self.paused_at = None
                self._clear_pause_notice()
                self._save_state()
        return {"ok": True, "status": self.status}

    def cancel_current(self):
        with self.lock:
            if self.current_process and self.current_process.poll() is None:
                self.current_process.terminate()
                try:
                    self.current_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.current_process.kill()
            if self.current_batch and self.current_process is None:
                self._cancel_early = self.current_batch["file"]      # [CANCEL-BEFORE-PROCESS-1] _run_route ends it
            if self.current_batch:
                batch_file = QUEUE_DIR / self.current_batch["file"]
                _safe_move(batch_file, QUEUE_FAILED / batch_file.name)
                log_file = self.current_batch.get("log_file")
                if log_file:
                    # ORCH-STDOUT-1: the route's own log says why it stopped. Appended, so it
                    # lands beside whatever _run_route's trailer writes when wait() returns.
                    try:
                        with open(log_file, "a", encoding="utf-8") as lf:
                            lf.write(f"\n{'='*60}\nCancelled: {datetime.now().isoformat()}\n"
                                     f"Exit: -9 (cancelled by user)\n")
                    except OSError as e:
                        print(f"[QUEUE] could not write cancel trailer to {log_file}: {e}")
                self.failed.append({
                    "file": self.current_batch["file"],
                    "exit_code": -9,
                    "reason": "cancelled by user",
                    "finished_at": datetime.now().isoformat(),
                    "started_at": self.current_batch.get("started_at"),
                    "log_file": log_file,
                })
                self.current_batch = None
                self.current_process = None
                self._save_state()
        return {"ok": True, "status": "cancelled"}

    def clear_queue(self):
        with self.lock:
            removed = 0
            for f in self._scan_queue():
                f.unlink()
                removed += 1
            self._save_state()
        return {"ok": True, "removed": removed}

    def reset_consecutive(self):
        with self.lock:
            self.consecutive_count = 0
            if self.status == "paused":
                self.status = "running"
                self.paused_reason = self.paused_at = None
                self._clear_pause_notice()
            self._save_state()
        return {"ok": True, "consecutive_count": 0, "status": self.status}

    def update_config(self, key, value):
        """[CONFIG-TRUTH-1] set one of SETTABLE_CONFIG, or refuse and say why. A refusal writes nothing."""
        parsed, error = parse_config(key, value)
        if error:
            return {"ok": False, "error": error}
        with self.lock:
            self.config[key] = parsed
            self._save_state()
            return {"ok": True, "config": self.config}

    def queue_repos(self) -> list[QueueRepo]:
        """The repos this queue's briefs actually name — `#!queue repo=…`; a brief that names none
        adds none ([ORCH-YORSIE-SAFETY-1]: it will be refused, not fired). A queue is multi-repo; the
        trunk invariant is per repo, so it is asked once per repo rather than once per brief."""
        names = {n for f in self._scan_queue() if (n := _parse_batch_header(f).get("repo"))}
        return [r for r in (repo_route(n) for n in sorted(names)) if r is not None]

    def find_merged_briefs(self) -> list[Violation]:
        """Every queued brief whose route is already on its repo's merge target. Empty = clean."""
        out = []
        for repo in self.queue_repos():
            out.extend(check_queue_trunk_invariants(QUEUE_DIR, repo))
        return out

    def find_missing_gate_logs(self) -> list[GateLogViolation]:
        """ORCH-STDOUT-1 over the recorded history: every completed/failed/stopped entry whose log is
        not a readable, non-empty file. Empty = clean. Report only — `check-logs` calls this."""
        return check_gate_log_invariants(self.completed + self.failed + self.stopped)

    def retire_merged_briefs(self) -> int:
        """Boot assert B6, automated (QUEUE-RETIRE-1 / T3). Returns the number retired.

        This is the RECOVERY half. T1 makes the merging process retire its own brief, which is
        what closes the RESOLVER-1 window; a kill *inside* that window — or any brief that
        merged before this change shipped — still leaves an already-merged route's brief in
        queue/, and that is a state the merge itself could not have finished. Only a check
        against git can clear it, and it runs before the first batch so a restart cannot
        re-fire a merged route.

        IDEMPOTENT: the brief is moved to queue/done/, which the predicate does not scan, so a
        second start finds nothing. It moves, never deletes — a wrong retirement is recoverable
        from queue/done/ and this says which brief and which commit, every time.
        """
        retired = 0
        for v in self.find_merged_briefs():
            if _safe_move(v.path, QUEUE_DONE / v.brief):
                retired += 1
                print(f"[QUEUE] retired (route already merged): {v}")
        if retired:
            print(f"[QUEUE] {retired} already-merged brief(s) retired before the first batch (B6)")
        return retired

    def _refuse(self, brief: Path, reason: str):
        """[ORCH-YORSIE-SAFETY-1] move a brief that cannot fire to queue/failed/ and say why. Nothing
        fired, so it is not a route: no completed/failed entry, no stop_on_failure, no consecutive
        count. One that will not leave queue/ would be refused again at once, forever — that pauses."""
        _safe_move(brief, QUEUE_FAILED / brief.name)
        print(f"[QUEUE] REFUSED: {brief.name} — {reason}")
        with self.lock:
            self.refused.append({"file": brief.name, "reason": reason, "refused_at": datetime.now().isoformat()})
            if brief.exists():
                self._mark_paused(f"refused-unmovable:{brief.name}")
            self._save_state()

    def _next_brief(self, queue: list) -> Optional[Path]:
        """[ORCH-DEPENDS-ON-1] D4 · F-289: the brief to fire — the first in filename order whose `## Depends-on:`
        routes are all merged, judged by prefire.dependency_status (A11's own reading: canon_assert.route_merged).

        A brief whose unmet dependencies are all still in queue/ waits where it is — said WAITING once, no pause —
        and the next brief is taken. One with an unmet dependency the queue can no longer merge (failed/, held/,
        done/ unmerged, nowhere) is parked in queue/held/depends-on/ on the way (_hold_depends_on). A brief with
        no line is taken as today; so is one whose line cannot be read — A11 refuses it at the fire. None: nothing
        may fire now."""
        names = {b.name for b in queue}
        if self.red_lane:                       # [RED-MAIN-LANE-1] only the lane brief fires through the pause
            if self.red_lane in names:
                return QUEUE_DIR / self.red_lane
            print(f"[QUEUE] 🚑 red-main lane brief {self.red_lane} is no longer in queue/ — the queue is paused again")
            self._end_red_lane()
            return None
        waiting = {b: s for b, s in self.depends_waiting.items() if b in names}
        self._depends_unmovable &= names
        # [ORCH-QUEUE-PARK-RED-1] (b): the automatic re-check fires next, before any other brief
        if self.recheck:
            if self.recheck in names:
                return QUEUE_DIR / self.recheck
            print(f"[QUEUE] re-check {self.recheck} is no longer in queue/ — not fired")
            self.recheck = None
        self.park_waiting = {b: w for b, w in self.park_waiting.items() if b in names}
        chosen = None
        for brief in queue:
            try:
                deps, unreadable = prefire.dependency_status(brief, QUEUE_DIR, repo_route)
            except Exception as e:      # never the loop's end: the fire's own A11 judges it again
                print(f"[QUEUE] {brief.name}: its '## Depends-on:' could not be judged ({e}) — taken as it stands")
                deps, unreadable = [], str(e)
            unmet = [] if unreadable else [d for d in deps if not d.merged]
            if not unmet:
                waiting.pop(brief.name, None)
                held_by = self._parked_overlap(brief)          # [ORCH-QUEUE-PARK-RED-1] (a)
                if held_by:
                    if self.park_waiting.get(brief.name) != held_by:
                        print(f"[QUEUE] 🅿 {brief.name}: WAITING — {held_by}; not fired while that brief is parked "
                              f"(queue/held/parked/); the next independent brief fires")
                    self.park_waiting[brief.name] = held_by
                    continue
                self.park_waiting.pop(brief.name, None)
                chosen = brief
                break
            if all(d.queued for d in unmet):
                if brief.name not in waiting:
                    print(f"[QUEUE] ⏳ {brief.name}: WAITING depends-on {'; '.join(map(str, unmet))} — not fired "
                          f"until it merges; the next eligible brief fires")
                waiting[brief.name] = [d.stem for d in unmet]
                continue
            waiting.pop(brief.name, None)
            self._hold_depends_on(brief, unmet)
        if waiting != self.depends_waiting:
            with self.lock:
                self.depends_waiting = waiting
                self._save_state()
        return chosen

    def _parked_overlap(self, brief: Path) -> Optional[str]:
        """[ORCH-QUEUE-PARK-RED-1] (a): why `brief` waits for a parked brief of its own repo — the ALLOWED paths they
        share, or that either has no ALLOWED FILES list (independence not shown) — or None: it may fire."""
        tray = parked_dir()
        if not tray.is_dir():
            return None
        repo = _parse_batch_header(brief).get("repo")
        for p in sorted(tray.glob("*.md")):
            if _parse_batch_header(p).get("repo") != repo:
                continue
            after = self._next_cut_queued(p, repo)          # [PREDECESSOR-RETIRED-1]
            if after:
                if (p.name, after) not in self._passed_over:
                    self._passed_over.add((p.name, after))
                    print(f"[QUEUE] 🅿 parked {p.name} holds nothing any more: its next cut {after} lies in the queue")
                continue
            shared = shared_allowed_paths(brief, p)
            if shared is None:
                return f"parked {p.name}: an ALLOWED FILES list is missing, so the two are not shown independent"
            if shared:
                return f"shares {', '.join(shared[:4])}{' …' if len(shared) > 4 else ''} with parked {p.name}"
        return None

    def _next_cut_queued(self, parked: Path, repo) -> Optional[str]:
        """[PREDECESSOR-RETIRED-1] (S7-CORE-102, Kanban 2851) the brief in queue/ that is the next cut of a parked one: the same repo, and
        its `## Kanban:` line names every row of the parked one. A parked brief that names no row has none."""
        rows = set(prefire.kanban_rows(parked))
        for q in self._scan_queue() if rows else []:
            if q.name != parked.name and _parse_batch_header(q).get("repo") == repo and rows <= set(prefire.kanban_rows(q)):
                return q.name
        return None

    def _park(self, brief: Path, record: Optional[dict], safety: Optional[str] = None,
              timeout: Optional[str] = None) -> bool:
        """(a): move a FAIL(product) brief to queue/held/parked/ with `<stem>.reason`. False when it would not move.
        [SAFETY-RED-PARK-1] `safety`: the QS-1 judgement of a SAFETY-tier brief — its reason and line say so first.
        [ORCH-TIMEOUT-PARKS] `timeout`: the timeout_judgement of a build that ran out of time, no red at all."""
        tray = parked_dir()
        repo = _parse_batch_header(brief).get("repo")
        r = repo_route(repo) if repo else None
        branch = r.branch_for(brief.name) if r else "?"
        error = " ".join(str((record or {}).get("error") or "").split())[:400]
        reason = (f"PARKED after FAIL(product) — {error}. Route branch {branch} is kept. Briefs that neither depend on "
                  f"this one nor share its ALLOWED paths keep firing; those that do wait. Landing it is George's go "
                  f"(a re-fire or re-land); moving this brief out of queue/held/parked/ releases the waiters.")
        if safety:                                 # [SAFETY-RED-PARK-1]
            reason = (f"{SAFETY_PARKED_PREFIX} after a route-caused FAIL(product) — {safety}; {SAFETY_PARK_RULING}. "
                      f"Gate: {error}. Route branch {branch} is kept. Briefs that neither depend on this one nor share "
                      f"its ALLOWED paths keep firing; those that do wait. The re-cut of a red the route caused is "
                      f"Gemma's (RA-5); a third attempt at its row is George's (H-2); moving this brief out of "
                      f"queue/held/parked/ releases the waiters.")
        if timeout:                                # [ORCH-TIMEOUT-PARKS]
            reason = (f"{'SAFETY-tier build ' if SAFETY_TIER.match(brief.name) else ''}{TIMEOUT_PARKED_PREFIX} — {timeout}; "
                      f"{TIMEOUT_RULING}. Briefs that neither depend on this one nor share its ALLOWED paths keep firing; those "
                      f"that do wait. It is no attempt (D-S7CORE96-22); nothing fires it again by itself. Moving this brief out of "
                      f"queue/held/parked/ releases the waiters.")
        if not _safe_move(brief, tray / brief.name):
            return False
        try:
            (tray / f"{brief.stem}.reason").write_text(f"{datetime.now().isoformat()} {brief.name}: {reason}\n",
                                                       encoding="utf-8")
        except OSError as e:
            if timeout:                            # without its reason it would read as a red: _timeout_step_broke
                raise
            print(f"[QUEUE] could not write {brief.stem}.reason in {tray}: {e}")
        if timeout:
            print(f"[QUEUE] 🅿 PARKED: {timeout_parked_text(brief.name, timeout)} → {tray}/ ({TIMEOUT_RULING})")
            return True
        print(f"[QUEUE] 🅿 PARKED: {brief.name} — FAIL(product); {branch} kept → {tray}/ — independent work keeps "
              f"firing (SD-2)" + (f" ⚠ {SAFETY_PARKED_PREFIX}: {safety}" if safety else ""))
        return True

    def _queue_recheck(self, src: Path, name: str) -> Optional[str]:
        """(b): write `<stem>-recheck.md` — the brief with `## Re-gate of: <route branch> <tip>` — into queue/ and mark
        it to fire next. None when queued; else why no automatic re-check is possible (the caller stops the queue)."""
        repo = _parse_batch_header(src).get("repo")
        if _repo_config(repo).get("meta_fire"):
            return f"repo {repo} is the meta-fire lane, which does not re-gate gates-only (ORCH-REGATE-GATE-ONLY-1)"
        r = repo_route(repo) if repo else None
        if r is None:
            return f"repo {repo!r} is not in {REPOS_CONFIG}"
        branch = r.branch_for(name)
        res = subprocess.run(["git", "-C", str(r.path), "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
                             capture_output=True, text=True)
        tip = res.stdout.strip()
        if not tip:
            return f"no route branch {branch} in {r.path}"
        dst = QUEUE_DIR / f"{Path(name).stem}{RECHECK_SUFFIX}.md"
        if any((d / dst.name).exists() for d in (QUEUE_DIR, QUEUE_FAILED, QUEUE_DONE)):
            return f"{dst.name} exists already — one automatic re-check per route"
        try:
            dst.write_text(recheck_text(src.read_text(encoding="utf-8"), branch, tip, name), encoding="utf-8")
        except OSError as e:
            return f"could not write {dst}: {e}"
        self.recheck = dst.name
        print(f"[QUEUE] 🔁 {name}: BLOCKED(environment) — one automatic gates-only re-check queued, fired next and "
              f"alone: {dst.name} (## Re-gate of: {branch} {tip[:7]}); a red re-check stops the queue (SD-2 (b))")
        return None

    def _after_timeout(self, brief: Path, entry: dict, timeout: tuple) -> Optional[str]:
        """[ORCH-TIMEOUT-PARKS] the route's record is that of a timeout: park its brief and return None (the queue goes
        on), or the pause reason of today. `timeout`: timeout_judgement's answer. Called under self.lock."""
        name, (ok, why) = brief.name, timeout
        off = safety_park_off() if SAFETY_TIER.match(name) else None
        if ok and off:
            ok, why = False, f"the parks of SAFETY-tier briefs are off ({off})"
        if ok:
            entry["red"] = RED_TIMEOUT
            first = previous_timeout(self.completed + self.stopped + self.held, self.failed)
            if first:
                ok, why = False, (f"two builds in a row ran out of time ({first}, {name}), so the machine is the likely "
                                  f"cause")
            elif not self._park(brief, None, timeout=why):
                ok, why = False, "it could not be moved to queue/held/parked/"
        entry["timeout_park"] = why
        if not ok:
            _safe_move(brief, QUEUE_FAILED / name)
            print(f"[QUEUE] ⛔ {name}: not set aside as out of time: {why} — the queue stops (ORCH-TIMEOUT-PARKS)")
            return f"stop-on-failure:{name}"
        kind = SAFETY_TIMEOUT_KIND if SAFETY_TIER.match(name) else TIMEOUT_KIND
        self._timeout_alerts.append((kind, timeout_parked_text(name, why), f"{kind}:{name}:{entry.get('started_at')}"))
        return None

    def _timeout_step_broke(self, brief: Path, entry: dict, e: Exception) -> str:
        """[ORCH-TIMEOUT-PARKS] setting it aside raised: the brief goes to failed/ from wherever it is, the queue stops."""
        name = brief.name
        entry["red"], entry["timeout_park"] = RED_OTHER, f"setting it aside failed ({type(e).__name__}: {e})"
        for at in (brief, parked_dir() / name):
            if at.exists():
                _safe_move(at, QUEUE_FAILED / name)
        print(f"[QUEUE] ⛔ {name}: {entry['timeout_park']} — the queue stops (ORCH-TIMEOUT-PARKS)")
        return f"stop-on-failure:{name}"

    def _push_timeout_alerts(self) -> None:
        """[ORCH-TIMEOUT-PARKS] outside self.lock: a desktop toast may take its whole timeout. Never raises."""
        alerts, self._timeout_alerts = self._timeout_alerts, []
        for kind, text, key in alerts:
            try:
                print(f"[QUEUE] 🔔 {owner_push(kind, text, key=key)}")
            except Exception as e:
                print(f"[QUEUE] owner alert failed ({type(e).__name__}: {e}): {text}")

    def _after_red(self, brief: Path, entry: dict, timeout: Optional[tuple] = None) -> Optional[str]:
        """[ORCH-QUEUE-PARK-RED-1] SD-2: a route ended red. Move its brief and return the pause reason, or None to keep
        firing. The verdict is the route's own record (route_record, red_kind). Called under self.lock."""
        name = brief.name
        stop_all = f"stop-on-failure:{name}"
        if not self.config["stop_on_failure"]:
            _safe_move(brief, QUEUE_FAILED / name)
            return None
        is_regate = prefire.regate_line(brief) is not None if brief.exists() else False
        if park_off():
            _safe_move(brief, QUEUE_FAILED / name)
            return stop_all
        kind = red_kind(route_record(name, entry.get("started_at")))
        entry["red"] = kind
        if self.recheck == name or Path(name).stem.endswith(RECHECK_SUFFIX):
            self.recheck = None
            _safe_move(brief, QUEUE_FAILED / name)
            print(f"[QUEUE] ⛔ the automatic re-check {name} is red too ({kind}) — the queue stops")
            return f"recheck-red:{name}"
        if kind == RED_PREFIRE:
            return self._set_aside_prefire(brief, name, stop_all)
        if kind == RED_OTHER and timeout is not None:          # [ORCH-TIMEOUT-PARKS]
            try:
                return self._after_timeout(brief, entry, timeout)
            except Exception as e:
                return self._timeout_step_broke(brief, entry, e)
        if kind == RED_PRODUCT:
            record = route_record(name, entry.get("started_at"))
            safety = None
            if SAFETY_TIER.match(name):            # SAFETY tier, 7 zeros (D-S7CORE54-74) — verifier M-1
                off = safety_park_off()            # [SAFETY-RED-PARK-1] QS-1
                ok, why = (False, f"the QS-1 park is off ({off})") if off else safety_red_judgement(
                    record, _parse_batch_header(brief).get("repo"))
                entry["safety_park"] = why
                if not ok:
                    _safe_move(brief, QUEUE_FAILED / name)
                    print(f"[QUEUE] ⛔ {name}: FAIL(product) on a SAFETY-tier brief — not parked; the queue stops")
                    print(f"[QUEUE]    ↳ QS-1 not parked: {why} (SAFETY-RED-PARK-1)")
                    return f"safety-red:{name}"
                safety = why
            if not self._park(brief, record, safety=safety):
                _safe_move(brief, QUEUE_FAILED / name)
                print(f"[QUEUE] {name} could not be parked — the queue stops (fail closed)")
                return stop_all
            if safety:                             # [SAFETY-RED-PARK-1] never silent: one record for Gemma's tick
                said = owner_push(SAFETY_PARK_KIND, f"{name}: {SAFETY_PARKED_PREFIX} — {safety}. The queue keeps "
                                  f"firing; the re-cut is Gemma's (RA-5), a third attempt George's (H-2). Kill "
                                  f"switch: {SAFETY_PARK_ENV}=off or state/{SAFETY_PARK_OFF_FILE}",
                                  key=f"{SAFETY_PARK_KIND}:{name}:{entry.get('started_at')}")
                print(f"[QUEUE] 🔔 {said}")
            self.product_reds.append(name)
            if len(self.product_reds) >= 2:
                print(f"[QUEUE] ⛔ two product reds in a row ({', '.join(self.product_reds[-2:])}) — the queue stops")
                return f"two-product-reds:{','.join(self.product_reds[-2:])}"
            return None
        _safe_move(brief, QUEUE_FAILED / name)
        if kind == RED_ON_MAIN:
            print(f"[QUEUE] ⛔ {name}: BLOCKED(environment) {ALREADY_RED_SIGNAL} — main is red; the queue stops")
            record = route_record(name, entry.get("started_at")) or {}      # [RED-MAIN-LANE-1]
            self.red_on_main = {"brief": name, "repo": _parse_batch_header(QUEUE_FAILED / name).get("repo"),
                                "error": str(record.get("error") or ""), "at": datetime.now().isoformat()}
            self._red_lane_said = {}
            return f"{RED_ON_MAIN_PREFIX}{name}"
        if kind == RED_ENV:
            why = ("it is itself a gates-only re-gate" if is_regate
                   else self._queue_recheck(QUEUE_FAILED / name, name))
            if why is None:
                return None
            print(f"[QUEUE] {name}: BLOCKED(environment), no automatic re-check — {why}; the queue stops")
        return stop_all

    def _red_lane_step(self) -> bool:
        """[RED-MAIN-LANE-1] While paused red-on-main: the first queued brief (filename order) that qualifies
        (red_lane_problems) fires alone through the pause — status running, red_lane set — True. Else False; each
        brief that does not qualify is said once with why."""
        reason = self.paused_reason or ""
        rom = self.red_on_main or {}
        if red_lane_off() or not reason.startswith(RED_ON_MAIN_PREFIX) or rom.get("brief") != reason[len(RED_ON_MAIN_PREFIX):]:
            return False
        for brief in self._scan_queue():
            problems = red_lane_problems(brief, rom)
            if not problems:
                print(f"[QUEUE] 🚑 RED-MAIN LANE: {brief.name} — a tests-only P0 fix naming "
                      f"{', '.join(red_fix_paths(brief))} fires alone through the pause ({reason}); nothing else fires, "
                      f"and the queue is paused again after it")
                with self.lock:
                    self.red_lane = brief.name
                    self.status = "running"
                    self._save_state()
                return True
            if red_fix_paths(brief) and self._red_lane_said.get(brief.name) != problems:
                print(f"[QUEUE] 🚑 {brief.name} does not pass the red-on-main pause: {'; '.join(problems)}")
                self._red_lane_said[brief.name] = problems
            elif self._red_lane_said.get(brief.name) != problems and red_main_unsaid([brief], reason, rom):
                print(f"[QUEUE] 🚑 {red_main_unsaid_line([brief.name])}")            # [RED-MAIN-FIX-LINE-SAID-1]
                self._red_lane_said[brief.name] = problems
        return False

    def _red_main_lift_step(self) -> bool:
        """[RED-ON-MAIN-LIFTS-1] (PL-1) while paused red-on-main: True when the pause has lifted itself. Judged once for
        each new main, and again when a full test has finished since; a reason to stay is said once."""
        reason, rom = self.paused_reason or "", self.red_on_main or {}
        if (red_main_lifts_off() or self.status != "paused" or not reason.startswith(RED_ON_MAIN_PREFIX)
                or rom.get("brief") != reason[len(RED_ON_MAIN_PREFIX):]):
            return False
        name, since = str(rom.get("repo") or ""), self.paused_at
        repo = repo_route(name) if name else None
        named, was = red_main_named(rom)
        tip = _ca_git(repo.path, "rev-parse", f"refs/heads/{repo.merge_target}") if repo else None
        if not tip or (was and tip.startswith(was)):
            return False                             # main has not moved: nothing to ask
        full = _read_json(ORCH_DIR / "state" / f"{FULL_GATE_PREFIX}{_marker_slug(name)}.json")
        asked = (reason, since, tip, full.get("finished_at"))
        if asked == self._lift_asked or self._fire_locks(name):
            return False

        def stays(why: str) -> bool:
            self._lift_asked = asked
            print(f"[QUEUE] ⏸ {reason}: {name} {repo.merge_target} is {tip[:7]} now, and the pause stays — {why}")
            return False

        if not named:
            return stays("the verdict names no test file")
        def holds(a: str, b: str) -> bool:
            at = _ca_git(repo.path, "rev-parse", f"{a}^{{commit}}")
            return bool(at) and _ca_git(repo.path, "merge-base", at, b) == at

        if not holds(was, tip):
            return stays(f"{tip[:7]} does not hold {was}, where the test was red")
        live, unit, unknown = red_main_others(full, named)
        mended = {}
        if live:
            try:
                entries = json.loads((ORCH_DIR / "sit-archive" / "orchestrator-sit-log.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                entries = []
            mended = red_main_mended(entries, live, str(full.get("sha") or ""), tip, holds)
            live = [f for f in live if f not in mended]
        if live or unknown:
            return stays(unknown or f"the full test of {str(full.get('finished_at'))[:16]} found another new red, a live "
                                    f"test: {', '.join(live[:3])}" + (f" +{len(live) - 3} more" if len(live) > 3 else "")
                         + "; no gate of a build merged since has it on record as green")
        ask = tuple(named + unit)
        if self._lift_green != (tip, ask):
            print(f"[QUEUE] 🔎 {reason}: main moved from {was} to {tip[:7]} — {', '.join(ask)} runs there, alone")
            rc, said = self._run_named_tests(name, tip, list(ask))
            if rc != 0:
                return stays(said)
            self._lift_green = (tip, ask)
            print(f"[QUEUE] 🔎 {said}")
        self._poll_control()                         # a pause or a stop given meanwhile wins
        if (self.status, self.paused_reason, self.paused_at) != ("paused", reason, since):
            return False
        if _ca_git(repo.path, "rev-parse", f"refs/heads/{repo.merge_target}") != tip:
            return False                             # main moved again: the next pass asks the new one
        with self.lock:
            self.status = "running"
            self.paused_reason = self.paused_at = None
            self.red_on_main = None
            self._clear_pause_notice()
            self._save_state()
        line = (f"The pause {reason} (since {str(since)[:16]}) lifted itself: {', '.join(named)} was red on {was} and is green "
                f"on {name} {repo.merge_target} {tip[:7]}."
                + "".join(f" {f}, red in the last full test, was green in the gate of {s[:7]}." for f, s in sorted(mended.items()))
                + f" The queue runs again ({len(self._scan_queue())} waiting)")
        print(f"[QUEUE] ▶ {line}")
        print(f"[QUEUE] 🔔 {owner_push(RED_MAIN_LIFTED_KIND, line, key=f'{RED_MAIN_LIFTED_KIND}:{reason}:{since}')}")
        return True

    def _run_named_tests(self, repo: str, sha: str, files: list) -> tuple:
        """[RED-ON-MAIN-LIFTS-1] `orchestrator.py named-tests`: (its exit code, its last line)."""
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        try:
            r = subprocess.run([sys.executable, "-u", str(ORCH_DIR / "orchestrator.py"), "named-tests", "--repo", repo, "--sha",
                                sha, *files], cwd=str(ORCH_DIR), env=env, capture_output=True, text=True,
                               timeout=NAMED_TESTS_WALL_S)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 2, f"the named test was not run there ({type(e).__name__})"
        said = [x for x in (r.stdout or "").splitlines() if x.startswith("named-tests ")]
        return (r.returncode, said[-1]) if said else (r.returncode or 2, f"the named test was not run there (exit {r.returncode})")

    def _end_red_lane(self, batch_name: Optional[str] = None, exit_code: Optional[int] = None):
        """[RED-MAIN-LANE-1] The lane brief ended (or left queue/): the queue is paused again — with the reason its own
        red gave, else the red-on-main reason it fired through. Resuming stays a person's act."""
        with self.lock:
            name, self.red_lane = self.red_lane, None
            if self.status == "running":
                self.status = "paused"
            self._save_state()
        if batch_name is not None:
            how = "PASSED" if exit_code == 0 else f"ended (exit {exit_code})"
            print(f"[QUEUE] 🚑 RED-MAIN LANE: {name} {how} — the queue is paused ({self.paused_reason}); resume once "
                  f"main is green: python3 queue_daemon.py resume --reason {self.paused_reason}")

    def _set_aside_prefire(self, brief: Path, name: str, stop_all: str) -> Optional[str]:
        """[ORCH-QUEUE-LOOSEN-1] (1) HOOK-1 refused the brief at fire — no branch, no worktree, no gate: nothing to
        judge and nothing another brief could depend on having landed. Set it aside in queue/held/prefire/ with its
        reason and keep firing (11-20: 791's stale brief paused the whole queue ~30 min). Fails closed: a brief that
        cannot be moved pauses, as before. Fix the brief and re-enqueue it (enqueue re-runs prefire)."""
        tray = prefire_held_dir()
        if not _safe_move(brief, tray / name):
            print(f"[QUEUE] {name}: pre-fire refused and it could not be set aside in {tray} — the queue stops")
            return stop_all
        try:
            (tray / f"{Path(name).stem}.reason").write_text(
                f"{datetime.now().isoformat()} {name}: pre-fire assertions refused it at fire (HOOK-1) — fix the brief, "
                f"then `python3 queue_daemon.py enqueue <fixed brief>`\n", encoding="utf-8")
        except OSError as e:
            print(f"[QUEUE] could not write {Path(name).stem}.reason in {tray}: {e}")
        print(f"[QUEUE] ⏭ {name}: pre-fire refused — SET ASIDE in {tray}/ (nothing was cut); the queue keeps firing")
        return None

    def _hold_depends_on(self, brief: Path, unmet: list):
        """D4: park a brief whose unmet dependency the queue cannot merge in queue/held/depends-on/, its reason in
        `<stem>.reason` beside it. Nothing fired, so it is not a route: no completed/failed entry, no
        stop_on_failure, no consecutive count, no pause. One that will not move stays in queue/, passed over by
        _next_brief and never fired, said once."""
        if brief.name in self._depends_unmovable:
            return
        reason = (f"HELD depends-on {'; '.join(map(str, unmet))} — the queue cannot merge it, so this brief is "
                  f"not fired; move it back to queue/ once that route is merged")
        tray = depends_on_held_dir()
        if not _safe_move(brief, tray / brief.name):
            self._depends_unmovable.add(brief.name)
            print(f"[QUEUE] ⏸ {brief.name}: {reason} — it could not be moved to {tray}; it stays in queue/, "
                  f"passed over")
            return
        try:
            (tray / f"{brief.stem}.reason").write_text(f"{datetime.now().isoformat()} {brief.name}: {reason}\n",
                                                       encoding="utf-8")
        except OSError as e:
            print(f"[QUEUE] could not write {brief.stem}.reason in {tray}: {e}")
        print(f"[QUEUE] ⏸ {brief.name}: {reason} → {tray}/")

    def _poll_control(self):
        """[QUEUE-PAUSE-OPAQUE] P-RESUME, the daemon half: apply the request `pause` / `resume` left in
        control_file() — once, by its id — and acknowledge it by writing the id back into
        queue-state.json. Called at every poll of run_loop; never blocks, never raises."""
        req = _read_json(control_file())
        rid = req.get("id")
        if not isinstance(rid, int) or isinstance(rid, bool) or rid <= self.control_ack:
            return
        action, reset = req.get("action"), bool(req.get("reset_consecutive"))
        cap = self.config["max_consecutive"]
        expired = self._resume_expired(req, rid) if action == "resume" else None
        if action == "pause":
            self.pause("operator")
            result = f"pause → {self.status} ({self.paused_reason})"
        elif action == "resume" and self.status == "paused" and owner_stop(self.paused_reason):
            # [ORCH-RESUME-GUARD-1] every resume form — bare, exact --reason, free text, --reset-consecutive
            result = owner_stop_refusal(self.paused_reason, _resume_form(req.get("reason"), reset))
            owner_push("refused-resume", refused_resume_text(self.paused_reason, self.paused_at,   # [OWNER-STOP-ALERT-1]
                                                             _resume_form(req.get("reason"), reset)),
                       key=f"refused-resume:{self.paused_reason}:{self.paused_at}")
        elif action == "owner-resume":
            result = self._owner_resume(req, rid)
        elif expired:
            result = expired
        elif action == "resume" and not reset and self.status == "paused" and self.consecutive_count >= cap:
            result = f"resume refused — max-consecutive:{cap} still reached; use `resume --reset-consecutive`"
            said = cap_stall_push(self.paused_reason, self.paused_at, self.consecutive_count, cap,   # [CAP-STALL-REFUSED-1]
                                  f"a bare resume (request {rid}) was refused")
            print(f"[QUEUE] 🔔 gemma-step alert (the consecutive cap) — {said}")
        elif action == "resume":
            (self.reset_consecutive if reset else self.resume)()
            result = f"resume{' --reset-consecutive' if reset else ''} → {self.status}"
        else:
            result = f"unknown action {action!r} — ignored"
        with self.lock:
            self.control_ack, self.control_result = rid, result
            self._save_state()
        print(f"[QUEUE] control request {rid}: {result}")

    def _resume_expired(self, req: dict, rid: int) -> Optional[str]:
        """[ORCH-CONTROL-SCOPE-1] C1 · S7-CORE-18 L-45. None when this resume may be applied; else the
        result that says why it expired. Request 9 (`resume --reset-consecutive`) was written while
        route 95 ran; 95 failed, stop_on_failure paused the daemon, and the next poll applied request 9
        — 96 fired unamended. A request is scoped to the state it was issued against:
          · it applies only while the daemon's paused_reason (None when not paused) equals the one it
            was issued under — or, when it names one (`--reason`), the one it names;
          · a stop-on-failure pause is lifted only by a request issued after that pause began;
          · a request with no issued state (from a CLI that predates this) cannot be judged: expired.
        [ORCH-QUEUE-LOOSEN-1] (2) a `--reason` with whitespace in it is free text (a note: who said go, and why), not a
        pause reason — the daemon writes none with a space it would be asked to match (`operator`, `kind:detail`). It
        lifts whatever pause holds, provided it was issued after that pause began (the L-45 rule, kept) and the pause
        is not one only George lifts by name (safety-red:, executor-auth:). 11-20: "George go … go resume" expired."""
        now = self.paused_reason if self.status == "paused" else None
        named = req.get("reason")
        if "issued_status" not in req:
            issued, ok = "an unrecorded state (a request with no issued_status)", False
        else:
            batch, ipr = req.get("issued_current_batch"), req.get("issued_paused_reason")
            issued = (f"{req.get('issued_status')}" + (f" ({ipr})" if ipr else "") + (f" on {batch}" if batch else "")
                      + (f" (--reason {named})" if named else ""))
            ok = (named if named else ipr) == now
            if (not ok and named and now and any(c.isspace() for c in named)
                    and not now.startswith(("safety-red:", "executor-auth:"))):
                try:
                    ok = datetime.fromisoformat(str(req.get("requested_at"))) >= datetime.fromisoformat(str(self.paused_at))
                except ValueError:
                    ok = False
                issued += "" if ok else " before that pause began"
        if ok and now and now.startswith("stop-on-failure:"):
            try:
                ok = datetime.fromisoformat(str(req.get("requested_at"))) >= datetime.fromisoformat(str(self.paused_at))
            except ValueError:
                ok = False
            issued += "" if ok else " before that pause began"
        if ok:
            return None
        state = f"paused for {self.paused_reason}" if self.status == "paused" else self.status
        return f"resume request {rid} expired — issued while {issued}, daemon now {state}; nothing resumed"

    def _owner_resume(self, req: dict, rid: int) -> str:
        """[ORCH-RESUME-GUARD-1] the daemon half of `owner-resume`: lift the George-only pause the request names —
        exactly, and issued after that pause began (the L-45 scoping `resume` keeps) — with `by` George and his words;
        record who and why in the daemon log and queue-state.json `owner_resumes`. Anything else lifts nothing."""
        now = self.paused_reason if self.status == "paused" else None
        named, by = req.get("reason"), req.get("by")
        words = " ".join(str(req.get("words") or "").split())
        if by != OWNER_BY or not words or words == OWNER_WORDS_PLACEHOLDER:
            return (f"owner-resume request {rid} refused — {OWNER_STOP_RULE}: it needs --by {OWNER_BY} and his words "
                    f"(by={by!r}, words={words!r}); nothing resumed")
        if now is None:
            return f"owner-resume request {rid}: daemon is {self.status}, not paused — nothing resumed"
        if not owner_stop(now):
            return (f"owner-resume request {rid} refused — {OWNER_STOP_RULE}: the pause {now} is not a George-only stop; "
                    f"lift it with: {resume_command(now)}; nothing resumed")
        if named != now:
            return (f"owner-resume request {rid} expired — it names {named!r}, daemon now paused for {now}; "
                    f"nothing resumed")
        try:
            after = datetime.fromisoformat(str(req.get("requested_at"))) >= datetime.fromisoformat(str(self.paused_at))
        except ValueError:
            after = False
        if not after:
            return f"owner-resume request {rid} expired — issued before the pause {now} began; nothing resumed"
        record = {"id": rid, "pause": now, "stop": owner_stop(now), "by": by, "words": words,
                  "requested_at": req.get("requested_at"), "applied_at": datetime.now().isoformat()}
        self.resume()
        with self.lock:
            self.owner_resumes = (self.owner_resumes + [record])[-OWNER_RESUMES_KEPT:]
            self._save_state()
        print(f"[QUEUE] 🔓 owner-resume ({OWNER_STOP_RULE}): {now} lifted by {by} — \"{words}\" (request {rid})")
        return f"owner-resume → {self.status} — {now} lifted by {by}: \"{words}\""

    def _clear_stale_markers(self):
        """[QUEUE-PAUSE-OPAQUE] P-STALE: a running marker whose PID is dead does not hold a fire. The
        markers are the root running*.json (the legacy file the fire lock is waited on) and
        state/running*.json (the per-repo locks and their mirror). A marker's PID is its own `pid`,
        else — for a legacy root file written before it carried one — the pid of the per-repo lock
        naming the same batch. Dead ⇒ renamed aside to `<name>.killed-<ts>` (never deleted) and said
        once. No pid to be had ⇒ kept, and said once: it cannot be judged. Alive, unreadable or
        mid-write ⇒ left alone. Returns [(marker, its contents)] for every marker it cleared."""
        cleared = []
        state_dir = ORCH_DIR / "state"
        locks = {q: _read_json(q) for q in sorted(state_dir.glob("running*.json"))} if state_dir.is_dir() else {}
        for q in sorted(ORCH_DIR.glob("running*.json")) + list(locks):
            data = locks.get(q) or _read_json(q)
            if not data:
                continue
            pid = data.get("pid")
            batch = Path(str(data.get("batch_file") or "")).stem
            if pid is None and batch:
                pid = next((d.get("pid") for d in locks.values() if d.get("batch_id") == batch and d.get("pid")), None)
            if pid is None:
                try:
                    key = (str(q), q.stat().st_mtime)
                except OSError:
                    continue
                if key not in self._held_markers:
                    self._held_markers.add(key)
                    print(f"[QUEUE] 🛡 stale-running-marker: HOLD {q} (no pid recorded, and no per-repo lock "
                          f"names {batch or '?'}) — kept; move it aside by hand if its route is gone")
                continue
            if _pid_alive(pid) is not False:
                continue
            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            dst, n = q.with_name(f"{q.name}.killed-{ts}"), 1
            while dst.exists():
                dst, n = q.with_name(f"{q.name}.killed-{ts}-{n}"), n + 1
            try:
                os.replace(q, dst)
            except OSError as e:
                print(f"[QUEUE] could not archive stale marker {q}: {e}")
                continue
            print(f"[QUEUE] 🛡 stale-running-marker: CLEARED {q} (pid {pid} dead) → {dst.name}")
            cleared.append((q, data))
        return cleared

    def _recover_dead_routes(self) -> Optional[str]:
        """[ORCH-CONTROL-SCOPE-1] C7b · S7-CORE-19: a WSL restart killed the daemon and route 101 with its
        branch checked out in the clinical-mp tree and work uncommitted. P-STALE renamed the marker and
        left the tree dirty; the next route cut from that tree would have carried the work along (or run
        on the dead route's branch when the cut failed). At start, for each marker P-STALE clears, the
        route's tree is made safe — _recover_dead_route. A route that ran in its own worktree (meta-fire,
        a `worktree_mode: parallel` route) never had the main checkout, so that checkout is not its to
        judge. Returns the paused_reason a start must hold, or None."""
        held, seen = None, set()
        for _, data in self._clear_stale_markers():
            name, branch = data.get("repo"), data.get("branch")
            route = str(data.get("batch_id") or Path(str(data.get("batch_file") or "")).stem or branch or "?")
            if (route, name) not in self._died:
                self._died.append((route, name))               # [OUTAGE-PUSH-1]
            if not name or not branch or data.get("meta_fire_worktree") or data.get("route_worktree"):
                continue
            if (name, branch) in seen:       # state/running.json mirrors the per-repo lock it names
                continue
            seen.add((name, branch))
            held = self._recover_dead_route(name, branch, data.get("batch_id") or branch) or held
        return held

    def _recover_dead_route(self, name: str, branch: str, route: str) -> Optional[str]:
        """One dead route's repo, by its repos.yaml entry (never a path the marker names). Five cases:
          · clean on the merge target ⇒ nothing to do, nothing said;
          · clean on the route's own branch ⇒ [ORCH-CRASH-PRIMARY-ON-ROUTE-BRANCH-1] (592, 11-13: the route
            died mid-gate with its work committed) rename the branch `<branch>-died-<ts>` (its commits kept),
            check out the merge target, and say both in one line; a step that fails pauses the start
            (`start:route-branch:<repo>`). Unless an executor (a process whose argv[0] is `claude`, as
            fire_toni starts it, under setsid so it outlives its orchestrator) still has its working
            directory at or under the tree: then nothing moves, the line names its pid, and the start pauses
            (`start:route-branch:<repo>`);
          · clean on any other branch or a detached HEAD ⇒ left as it is, said in one line (a fire cuts its
            branch from the merge target);
          · dirty on the route's own branch ⇒ the work is the route's: stash it (untracked included) under a
            message naming the route, rename the branch `<branch>-died-<ts>`, check out the merge target,
            and say all three in one line;
          · dirty on any other branch ⇒ not attributable: left exactly as it is, and the start pauses
            (`start:dirty-tree:<repo>`).
        Every step is additive — a stash, a rename, a checkout of a clean tree; nothing is reset, removed or
        deleted."""
        repo = repo_route(name)
        tag = f"[QUEUE] 🛡 dead-route-recovery: {name} —"
        if repo is None:
            print(f"{tag} not in {REPOS_CONFIG}; its tree is not inspected")
            return None
        path, target, held = repo.path, repo.merge_target, f"start:dirty-tree:{name}"

        def git(args: str) -> subprocess.CompletedProcess:
            return subprocess.run(f"git -C {shlex.quote(str(path))} {args}", shell=True,
                                  capture_output=True, text=True)

        status = git("status --porcelain")
        if status.returncode != 0:
            print(f"{tag} {path} could not be read ({status.stderr.strip()[-200:]}); not inspected")
            return None
        on = git("symbolic-ref -q --short HEAD").stdout.strip() or "a detached HEAD"
        if not status.stdout.strip():
            if on == target:
                return None
            if on != branch:
                print(f"{tag} {path} is clean on {on}, not on {route}'s branch {branch} or {target}; left as it is")
                return None
            held_rb = f"start:route-branch:{name}"

            def executor_in_tree() -> Optional[tuple]:
                """(pid, cmdline) of a live process whose argv[0] is `claude` and whose cwd is at or under `path`, by
                path components (`<path>-wt` is not under it); a /proc entry that cannot be read is skipped."""
                root = Path(path).resolve()
                for d in sorted((x for x in os.listdir("/proc") if x.isdigit()), key=int):
                    try:
                        argv = [a.decode(errors="replace")
                                for a in Path(f"/proc/{d}/cmdline").read_bytes().split(b"\0") if a]
                        cwd = Path(os.readlink(f"/proc/{d}/cwd"))
                    except OSError:
                        continue
                    if argv and os.path.basename(argv[0]) == "claude" and (cwd == root or root in cwd.parents):
                        return int(d), " ".join(argv)
                return None

            holder = executor_in_tree()
            if holder:
                print(f"{tag} {path} is clean on {route}'s branch {branch}, but pid {holder[0]} ({holder[1][:80]}) "
                      f"still works in it; left as it is — PAUSED ({held_rb})")
                return held_rb
            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            died, tip = f"{branch}-died-{ts}", git("rev-parse HEAD").stdout.strip()
            for step, args in (("rename", f"branch -m {shlex.quote(branch)} {shlex.quote(died)}"),
                               ("checkout", f"checkout -q {shlex.quote(target)}")):
                r = git(args)
                if r.returncode != 0:
                    print(f"{tag} {path} is clean on {route}'s branch {branch}; the {step} failed "
                          f"({r.stderr.strip()[-200:]}) — PAUSED ({held_rb})")
                    return held_rb
            print(f"{tag} {path} was clean on {route}'s branch {branch} (tip {tip[:12]}); branch {branch} → {died}; "
                  f"{target} checked out in {path}")
            return None
        if on != branch:
            print(f"{tag} {path} is dirty on {on}, not on {route}'s branch {branch}; left as it is — PAUSED ({held})")
            return held
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        msg = f"{route} partial WIP (route process died {ts}), recovered by daemon start"
        died = f"{branch}-died-{ts}"
        stash = git(f"stash push -u -m {shlex.quote(msg)}")
        if stash.returncode != 0 or git("status --porcelain").stdout.strip():
            print(f"{tag} {path} is dirty on {branch} and `git stash push -u` did not leave it clean "
                  f"({(stash.stderr or stash.stdout).strip()[-200:]}); left as it is — PAUSED ({held})")
            return held
        sha = git("rev-parse refs/stash").stdout.strip()
        for step, args in (("rename", f"branch -m {shlex.quote(branch)} {shlex.quote(died)}"),
                           ("checkout", f"checkout -q {shlex.quote(target)}")):
            r = git(args)
            if r.returncode != 0:
                print(f"{tag} {route}'s uncommitted work stashed as {sha[:12]} ({msg}); the {step} after it "
                      f"failed ({r.stderr.strip()[-200:]}) — PAUSED ({held})")
                return held
        print(f"{tag} {route}'s uncommitted work stashed as {sha[:12]} ({msg}); branch {branch} → {died}; "
              f"{target} checked out in {path}")
        return None

    def _fire_locks(self, repo: str) -> list:
        """[ORCH-LANE-1] O1 · S7-CORE-19: the markers that hold a brief naming `repo`, after P-STALE has
        cleared the dead. The daemon waited on ANY root running*.json, so a direct `orchestrator.py run
        --repo ai-foundation` (109) held 110 (clinical-mp) for ~2 h. orchestrator.py's lock is per repo
        ([ORCH-4]); so is this wait. Held by:
          · state/running-<repo>.json, the repo's own lock;
          · a legacy global marker — the root running*.json, the state/running.json mirror — that names
            this repo: its own `repo`, else the repo of the per-repo lock naming its batch. One that names
            no repo at all (unreadable, mid-write, pre-[ORCH-4]) cannot be attributed and holds: the safe
            direction, and orchestrator's own _lock_candidates rule.
        A marker that names another repo never holds."""
        self._clear_stale_markers()
        state_dir = ORCH_DIR / "state"
        own = state_dir / f"running-{_marker_slug(repo)}.json"
        locks = {q: _read_json(q) for q in sorted(state_dir.glob("running-*.json"))} if state_dir.is_dir() else {}
        held = [own] if own.exists() else []
        for q in sorted(ORCH_DIR.glob("running*.json")) + [state_dir / "running.json"]:
            if not q.exists():
                continue
            data = _read_json(q)
            named = data.get("repo")
            batch = Path(str(data.get("batch_file") or "")).stem
            if not named and batch:
                named = next((d.get("repo") for d in locks.values() if d.get("batch_id") == batch), None)
            if not named or _marker_slug(named) == _marker_slug(repo):
                held.append(q)
        return held

    def _fire_lock_held(self, repo: str) -> bool:
        """[ORCH-LANE-1] O1: whether a brief naming `repo` must wait — see _fire_locks."""
        return bool(self._fire_locks(repo))

    def _resume_refusal(self, prior: dict, held: Optional[str]) -> Optional[str]:
        """[OUTAGE-PUSH-1] why a start after an outage does not resume the queue by itself; None when it may."""
        seen, boot = self.prior_beat or {}, boot_id()
        if prior.get("daemon_status") != "running" or prior.get("paused_reason"):
            return f"the queue was {prior.get('daemon_status') or 'in no known state'} ({prior.get('paused_reason') or '-'})"
        if seen.get("daemon_status") != "running" or seen.get("paused_reason"):
            return f"the last heartbeat says {seen.get('daemon_status')} ({seen.get('paused_reason') or '-'})"
        if not boot or not seen.get("boot_id") or seen["boot_id"] == boot:
            return "the machine did not restart, so the daemon was stopped or died on its own"
        if held:
            return f"a dead route's tree needs a look ({held})"
        if read_kill() is not None:
            return "KILL is set"
        markers = stop_markers()
        if markers:
            return "a STOP marker is present (" + ", ".join(str(p) for p in markers) + ")"
        if self.red_on_main:
            return "main is red (red-on-main)"
        ended = [(str(e.get("finished_at") or ""), kind) for kind, es in (("ok", self.completed), ("ok", self.stopped),
                 ("ok", self.held), ("red", self.failed)) for e in es if isinstance(e, dict)]
        if ended and max(ended)[1] == "red":
            return "the last route ended red (a second red in a row stops the queue, and a restart forgets the first)"
        try:
            if int(self.consecutive_count) >= int(self.config["max_consecutive"]):
                return f"the consecutive count is at its cap ({self.consecutive_count})"
        except (TypeError, ValueError):
            return "the consecutive count cannot be read"
        again = sorted({r for r, _ in self._died} & set(_read_json(outage_last_file()).get("died") or []))
        if again:
            return f"{', '.join(again)} also died in the outage before this one"
        return None

    def _tell_outage(self, down: Optional[datetime], no_resume: Optional[str]) -> None:
        """[OUTAGE-PUSH-1] the one alert of an outage, or a route-died alert for a shorter gap. Never raises."""
        if outage_off():
            return
        try:
            died = [f"{r} ({repo or '?'})" for r, repo in self._died]
            if not down:
                for r, repo in self._died:
                    print(f"[QUEUE] 💀 {owner_push('route-died', f'{r} ({repo}) died with its process; its brief is still queued unless the queue shows otherwise. Queue: {self.status}.', key=f'route-died:{r}:{self.started_at}')}")
                return
            now, missed = datetime.now(), []
            for repo, (hh, mm, hhmm) in sorted(full_gate_schedule().items()):
                day = missed_window(self.full_gate.get(repo) or {}, hh, mm, now)
                if day:
                    missed.append(f"{repo} {day} {hhmm}")
                    self._outage_nightly.add((repo, day))
            mins = int((now - down).total_seconds() // 60)
            queued = len(self._scan_queue())
            if self.status == "paused":
                state = (f"paused ({self.paused_reason})" + (f", not resumed by itself: {no_resume}" if no_resume else "")
                         + f"; lift it with: {resume_command(str(self.paused_reason))}")
            else:
                state = "running again by itself" if queued else "running, nothing queued"
            text = (f"The queue was down {down.strftime('%m-%d %H:%M')} to {now.strftime('%m-%d %H:%M')} ({mins // 60} h "
                    f"{mins % 60} min). Died on the way: {', '.join(died) or 'no route'}. Nightly missed: "
                    f"{', '.join(missed) or 'none'}. Queue now: {state}; {queued} queued.")
            phone = notify_slack(text)
            print(f"[QUEUE] 🚨 outage: {text} Phone: {phone}")
            said = owner_push("outage", f"{text} Phone: {phone}.", key=f"outage:{down.isoformat()}")
            print(f"[QUEUE] 🚨 {said}")
            for r, repo in self._died:
                owner_push("route-died", f"{r} ({repo}) died in the outage of {down.strftime('%m-%d %H:%M')}.",
                           key=f"route-died:{r}:{down.isoformat()}", toast=lambda *_: "named in the outage alert")
            outage_last_file().parent.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(outage_last_file(), {"from": down.isoformat(), "to": now.isoformat(timespec="seconds"),
                                                    "died": [r for r, _ in self._died], "missed": missed,
                                                    "resumed": self.status == "running" and bool(queued)})
        except Exception as e:                      # an alert never takes the daemon down
            print(f"[QUEUE] 🚨 outage alert failed ({e})")

    def run_loop(self):
        """Main daemon loop. Call from a background thread."""
        self._ensure_dirs()
        prior, prior_req = read_persisted_state(), _read_json(control_file())      # [OUTAGE-PUSH-1] before any save
        # QUEUE-RETIRE-1 / T3 — B6 before the first batch, never after it.
        self.retire_merged_briefs()
        # [QUEUE-PAUSE-OPAQUE] from here this object's state IS the daemon's. A control request left
        # before this start is not replayed: the start is itself the operator's act.
        self.is_daemon = True
        pending = _read_json(control_file()).get("id")
        if isinstance(pending, int) and not isinstance(pending, bool) and pending > self.control_ack:
            self.control_ack = pending
        self.started_at = datetime.now().isoformat()
        self.code = code_commit()        # [DAEMON-STALE-CODE-1]
        # [ORCH-CONTROL-SCOPE-1] C7b then C2: a dead route's tree is made safe, and a start with work
        # queued fires nothing until told (L-46) — `resume`, or a start with --start-running.
        held = self._recover_dead_routes()
        if self.memory_lost and not held:            # [STATE-FILE-OWNER-1]
            held = STATE_REFUSED_REASON
        queued = len(self._scan_queue())
        down = outage_since(self.prior_beat, datetime.now())          # [OUTAGE-PUSH-1]
        kept = outage_kept_pause(prior, prior_req) if down else None
        no_resume = self._resume_refusal(prior, held) if down and queued and not kept else None
        if kept:
            self._mark_paused(kept, say=False, detail=f"also: {held}" if held else None)
            if prior.get("paused_reason") == kept and prior.get("paused_at"):
                self.paused_at = prior["paused_at"]                   # the same stop, not a new one
                self._write_pause_notice(f"also: {held}" if held else None)
            start = (f"PAUSED ({kept}) — set before the outage and kept" + (f"; also {held}" if held else "")
                     + f"; nothing fires until: {resume_command(kept)}")
        elif down and queued and no_resume is None and not self.start_running:
            self.status = "running"
            self.paused_reason = self.paused_at = None
            self._clear_pause_notice()
            start = f"the queue was running before the outage — running again; {queued} brief(s) queued"
        elif held:
            self._mark_paused(held, say=False)
            why = ("is on its route branch and could not be returned to its merge target"
                   if held.startswith("start:route-branch:") else "is dirty and was left as it is")
            start = (f"PAUSED ({held}) — a dead route's repo {why}; nothing fires "
                     f"until `python3 queue_daemon.py resume`")
            if held == STATE_REFUSED_REASON:         # [STATE-FILE-OWNER-1]
                start = (f"PAUSED ({held}) — a test run had written {QUEUE_STATE.name} and there is no copy of the daemon's "
                         f"own; nothing fires until `python3 queue_daemon.py resume`")
        elif queued and not self.start_running:
            self._mark_paused(START_PAUSED_REASON, say=False)
            start = (f"{queued} brief(s) queued — PAUSED ({START_PAUSED_REASON}); nothing fires until "
                     f"`python3 queue_daemon.py resume` (or a start with --start-running)")
        else:
            self.status = "running"
            self.paused_reason = self.paused_at = None
            self._clear_pause_notice()
            start = (f"--start-running — running; {queued} brief(s) queued fire now" if queued
                     else "queue empty — running")
        self._save_state()

        print(f"[QUEUE] Daemon started. Watching {QUEUE_DIR}")
        cap_line = self._cap_at_start()                     # [CAP-STALL-START-1]
        if cap_line:
            print(cap_line)
        print(f"[QUEUE] Config: max={self.config['max_consecutive']}, "
              f"cooldown={self.config['cooldown_seconds']}s, "
              f"stop_on_fail={self.config['stop_on_failure']}")
        print(executor_default_line(self.persisted_executor, self.config, os.environ))
        print(repo_rule_line(self.persisted_repo, os.environ))
        most, floor = admission.limits(REPOS_CONFIG)
        print(f"[QUEUE] 🛡 admission: at most {most} live route(s) across every repo, and MemAvailable >= {floor:g} "
              f"GiB — config/repos.yaml `admission:`, read at each fire; a refusal waits (ORCH-CAPACITY-1 C1)")
        print(f"[QUEUE] 🛡 route-wall: per route — its brief's route timeout + its repo's gate budget + "
              f"{admission.ROUTE_WALL_SLACK_S}s slack (ORCH-CAPACITY-1 C4)"
              + (f"; persisted timeout_seconds={self.persisted_timeout} not applied" if self.persisted_timeout else ""))
        print(f"[QUEUE] 🛡 start: {start}")
        self._tell_outage(down, no_resume)                            # [OUTAGE-PUSH-1]

        while self.status != "stopped":
            self._own_state_step()                                       # [STATE-FILE-OWNER-1]
            self._poll_control()
            self._send_pause_notice()
            self._dry_step()                                         # [QUEUE-DRY-LINE-1]
            self._finish_red_step()                                  # [FINISH-RED-WAKE-1]
            self._empty_after_red_step()                             # [QUEUE-EMPTY-AFTER-RED-1]
            if self._red_main_lift_step():                           # [RED-ON-MAIN-LIFTS-1]
                continue
            if self.status == "paused" and not self._red_lane_step():   # [RED-MAIN-LANE-1]
                self._full_gate_step()   # [ORCH-GATE-COST-1] D4: says a window missed while paused; never runs one
                time.sleep(PAUSED_POLL_S)
                continue

            if self.consecutive_count >= self.config["max_consecutive"]:
                print(f"[QUEUE] Max consecutive ({self.config['max_consecutive']}) reached. Pausing.")
                self._mark_paused(f"max-consecutive:{self.config['max_consecutive']}")
                self._save_state()
                continue

            if not self.red_lane and self._full_gate_step():   # D4: a scheduler step between routes — never over one
                continue

            if not self.red_lane and self._pilot_refresh_step():   # [PILOT-REFRESH-SCHEDULE-1] likewise
                continue
            busy = pilot_refresh_busy()      # an on-demand refresh holds the queue until it ends
            if busy:
                if busy != self._pilot_busy_said:
                    print(f"[QUEUE] 🧪 waiting — {busy}")
                    self._pilot_busy_said = busy
                time.sleep(PAUSED_POLL_S)
                continue
            self._pilot_busy_said = None

            # [ORCH-DEPENDS-ON-1] D4: filename order, less a brief waiting on a dependency still queued; one whose
            # dependency the queue cannot merge is parked in queue/held/depends-on/ on the way. None: nothing to fire.
            next_batch = self._next_brief(self._side_filter(self._scan_queue()))   # [PARALLEL-ORCH-ROUTE-1]
            if next_batch is None:
                if self.waiting:
                    with self.lock:
                        self.waiting = self._waiting_said = None
                        self._save_state()
                time.sleep(10)
                continue

            batch_name = next_batch.name
            # [ORCH-YORSIE-SAFETY-1] Y1: a brief names its repo or is refused — before the fire lock and
            # before current_batch, so nothing fires and the next brief is taken at once.
            lane = _parse_batch_header(next_batch).get("repo")
            if not lane:
                self._refuse(next_batch, NO_REPO_REFUSAL)
                continue
            if lane in self._late_waits and not self.red_lane:   # [NIGHTLY-MISSED-SAID-1] its late full test goes first
                time.sleep(PAUSED_POLL_S)
                continue
            if self._test_turn_step(next_batch):     # [TEST-TURN-BETWEEN-1] not current_batch yet: no test run is held by it
                time.sleep(PAUSED_POLL_S)
                continue
            start_time = datetime.now()

            with self.lock:
                self._cancel_early = None                # [CANCEL-BEFORE-PROCESS-1] a cancel is for the fire it was given in
                self.current_batch = {
                    "file": batch_name,
                    "started_at": start_time.isoformat()
                }
                self._save_state()

            # S7-CORE-11: never fire into a live route. The orchestrator holds a fire
            # lock per repo (and a legacy global `running.json`); firing anyway would
            # be refused, and with stop_on_failure the whole queue would halt on a
            # brief that was never actually wrong. Wait for the lock instead.
            # [QUEUE-PAUSE-OPAQUE] P-STALE: a marker whose pid is dead is cleared, not waited on; the
            # wait itself polls the control file, and a pause or stop ends it without firing.
            # [ORCH-LANE-1] O1: the lock of the repo this brief names, and only that one.
            _waited = 0
            while self.status == "running" and (held := self._fire_locks(lane)):
                if _waited == 0:
                    print(f"[QUEUE] fire lock held for {lane} ({held[0]}) — waiting before {batch_name}")
                time.sleep(30)
                _waited += 30
                self._poll_control()
                if _waited > 14400:   # 4h: something is wedged, say so and stop trying
                    print(f"[QUEUE] fire lock still held after 4h — leaving {batch_name} queued")
                    break
            if self.status != "running" or self._fire_lock_held(lane):
                with self.lock:
                    self.current_batch = None
                    self._save_state()
                if self.status == "running":
                    time.sleep(self.config["cooldown_seconds"])
                continue
            if _waited:
                print(f"[QUEUE] lock clear after {_waited}s")

            # A batch may name its own model/effort on the first line as
            #   #!queue model=claude-sonnet-4-5 effort=high repo=clinical-mp
            # so a mechanical cleanup route can run Sonnet while RM increments run
            # Fable, without restarting the daemon (George, 2026-09-16). It MUST name its repo.
            hdr = _parse_batch_header(next_batch)   # re-read: it may have been edited while it waited
            b_model = hdr.get("model", self.config["model"])
            b_effort = hdr.get("effort", self.config["effort"])
            if "effort" in hdr:   # [ORCH-LEAN-GATE-1] a header's xhigh needs its reason in the brief
                b_effort, said = header_effort(next_batch, b_effort)
                if said:
                    print(said)
            b_repo = hdr.get("repo")
            if not b_repo:
                with self.lock:
                    self.current_batch = None
                self._refuse(next_batch, NO_REPO_REFUSAL)
                continue
            if b_repo != lane:
                # [ORCH-LANE-1] edited while it waited to name another repo, whose lock was never asked
                print(f"[QUEUE] {batch_name} now names repo={b_repo}, not {lane} — its lock is asked before it fires")
                with self.lock:
                    self.current_batch = None
                    self._save_state()
                continue

            # [ORCH-TONI-GUARDS-1] the last check before the spawn: while KILL exists nothing fires. A wait, like
            # admission's below: the brief stays first in queue/, said once per KILL, shown by `status` as waiting.
            killed = read_kill()
            if killed is not None:
                self._wait_for_unkill(batch_name, killed)
                continue
            self._kill_said = None

            # [DEMOTION-SELF-MERGE-DETECT-1] (937) after KILL, before admission claims a slot: a commit on the
            # target no orchestrator merge made, or a write in the live checkout, holds the queue (safety-red).
            if not self._self_merge_step(batch_name, b_repo):
                continue

            # [ORCH-CAPACITY-1] C1 · L-70: one Toni route at a time across every repo, and only with memory to
            # spare. A refusal is a wait, never a failure: nothing fires and the brief stays first in queue/. The
            # yes claims the slot (state/admitted-<pid>.json); the route adopts the claim (ORCH_ADMISSION_CLAIM)
            # rather than asking again, and the daemon releases it when the route returns.
            ok, why = admission.admit(b_repo, next_batch.stem, claim=True, orch_dir=ORCH_DIR, config_path=REPOS_CONFIG)
            if not ok:
                self._wait_for_admission(batch_name, why)
                continue
            claim = admission.claim_path(ORCH_DIR)
            self.waiting = self._waiting_said = None
            print(f"[QUEUE] 🛡 admission: {why}")
            # [ORCH-EXECUTOR-AUTH-PROBE-1] G-C2: once per fire, after admission's yes and the claim — never in a wait
            # loop. A refusal releases the claim and pauses (George's resume); the brief stays first in queue/.
            fire, auth_checked = self._executor_auth_step(next_batch, batch_name, claim)
            if not fire:
                continue
            # C4: this route's wall — its brief's route timeout, as orchestrator.py derives it, + its gates' budget.
            wall = admission.route_wall(next_batch, b_repo, config_path=REPOS_CONFIG)

            print(f"[QUEUE] Firing: {batch_name}")
            for w in prefire.queue_waits(QUEUE_DIR, skip=(batch_name,)):   # [QUEUE-WAIT-FIRE-1] said, nothing changed
                print(f"[QUEUE] ⏳ still queued behind {batch_name}: {w['file']} ({w['tier']}) — "
                      f"{w['waited_min']} min since enqueue")

            cmd = route_command(next_batch, b_repo, b_model, b_effort, claim, auth_checked)
            print(f"[QUEUE] repo={b_repo} model={b_model} effort={b_effort}")
            print(f"[QUEUE] ⏱ route wall {wall.describe()}")

            log_path = route_log_path(b_repo, batch_name, start_time)
            with self.lock:
                if self.current_batch is not None:
                    self.current_batch["log_file"] = str(log_path)
                    self.current_batch["wall"] = wall.as_dict()
                self._save_state()
            print(f"[QUEUE] log={log_path}")

            before = None if timeout_parks_off() else merge_state(b_repo, batch_name)      # [ORCH-TIMEOUT-PARKS]
            killed = read_kill()             # once more: the login check and the reading above took time
            if killed is not None:
                admission.release(claim)
                self._wait_for_unkill(batch_name, killed)
                continue
            self.main_repo = b_repo                  # [PARALLEL-ORCH-ROUTE-1] the side lane reads it from _run_route's poll
            try:
                exit_code = self._run_route(cmd, batch_name, log_path)
            finally:
                self.main_repo = None
                admission.release(claim)

            self._finish_route(next_batch, batch_name, b_repo, start_time, log_path, exit_code, before=before, claim=claim)
            if self.status == "running" and self.config["cooldown_seconds"] > 0:
                print(f"[QUEUE] Cooldown {self.config['cooldown_seconds']}s...")
                time.sleep(self.config["cooldown_seconds"])

        self._send_pause_notice()
        print("[QUEUE] Daemon stopped.")

    def _finish_route(self, next_batch: Path, batch_name: str, b_repo: str, start_time: datetime, log_path: Path,
                      exit_code: int, *, side: bool = False, before: Optional[dict] = None, claim=None) -> None:
        """A route has returned: its entry, its tray, its pause, Kanban auto-close and auto-push — run_loop's after-route
        block, moved here as it was (PARALLEL-ORCH-ROUTE-1) so the side lane's route ends the same way. `side` clears
        the side lane's record instead of current_batch / current_process. `before` (merge_state just before the fire) and
        `claim` (the fire's admission claim) are what a timeout is judged on; without them it stops the queue."""
        end_time = datetime.now()
        duration_s = (end_time - start_time).total_seconds()
        timeout = None if exit_code in (0, EXIT_STOPPED, EXIT_HELD) else timeout_judgement(      # [ORCH-TIMEOUT-PARKS]
            batch_name, start_time.isoformat(), b_repo, exit_code, log_path, before, claim)
        pause = None

        with self.lock:
            entry = {
                "file": batch_name,
                "exit_code": exit_code,
                "duration_s": round(duration_s, 1),
                "started_at": start_time.isoformat(),
                "finished_at": end_time.isoformat(),
                "log_file": str(log_path),
            }

            if exit_code == 0:
                # Normally already retired by the merge itself (QUEUE-RETIRE-1 / T1) —
                # a no-op here, and that is the healthy case. The entry is recorded
                # regardless: state bookkeeping is still the scheduler's.
                _safe_move(next_batch, QUEUE_DONE / batch_name)
                self.completed.append(entry)
                self.consecutive_count += 1
                self.product_reds = []            # [ORCH-QUEUE-PARK-RED-1] "in a row" ends at a pass
                if self.recheck == batch_name:
                    self.recheck = None
                print(f"[QUEUE] PASSED: {batch_name} ({duration_s:.0f}s)")
            elif exit_code == EXIT_STOPPED:
                # [ORCH-HANDBACK-STOP-STATUS-1] G-6: a fire that merged what `passed` would, whose handback
                # says STOP / PARTIAL. The tray as the merge left it (as for 0); no pause (OPEN (d)).
                entry["status"] = "stopped"
                _safe_move(next_batch, QUEUE_DONE / batch_name)
                self.stopped.append(entry)
                self.consecutive_count += 1
                self.product_reds = []            # [ORCH-QUEUE-PARK-RED-1]
                if self.recheck == batch_name:
                    self.recheck = None
                print(f"[QUEUE] STOPPED: {batch_name} (handback STATUS STOP/PARTIAL — read it before closing "
                      f"the Kanban row, rule #15; {duration_s:.0f}s)")
            elif exit_code == EXIT_HELD:
                # [ORCH-MERGE-HOLD-1]: green, held for a human merge — the brief to queue/held/merge-hold/ with its
                # reason; no pause, no red in a row; a held re-gate (a release red-gated) is handled as a red below.
                entry["status"] = "held"
                tray = merge_hold_dir()
                tray.mkdir(parents=True, exist_ok=True)
                record = route_record(batch_name, entry.get("started_at")) or {}
                why = str(record.get("error") or "held for a human merge (config/merge-hold.json)")
                if not _safe_move(next_batch, tray / batch_name):
                    _safe_move(next_batch, QUEUE_DONE / batch_name)
                try:
                    (tray / f"{Path(batch_name).stem}.reason").write_text(
                        f"{end_time.isoformat()} {batch_name}: {why}\n", encoding="utf-8")
                except OSError as e:
                    print(f"[QUEUE] could not write the hold reason for {batch_name}: {e}")
                self.held.append(entry)
                self.consecutive_count += 1
                self.product_reds = []
                if self.recheck == batch_name:
                    self.recheck = None
                print(f"[QUEUE] ⏸ HELD: {batch_name} — green, held for a human merge ({why[:200]}); release with "
                      f"python3 queue_daemon.py {RELEASE_USAGE} — the queue keeps firing ({duration_s:.0f}s)")
            else:
                # [ORCH-QUEUE-PARK-RED-1] SD-2: park a product red and keep firing independent work; one
                # automatic re-check of an environment red; stop on everything else, as before.
                pause = self._after_red(next_batch, entry, timeout)
                # a brief _after_red left in queue/ (it moves, parks or re-checks it) still goes to failed/ —
                # never fired twice; a no-op when it has moved (tests/test_queue_retire.py pins this site)
                _safe_move(next_batch, QUEUE_FAILED / batch_name)
                self.failed.append(entry)
                print(f"[QUEUE] FAILED: {batch_name} (exit {exit_code}, {duration_s:.0f}s)")
                if pause:
                    if pause.startswith("stop-on-failure:"):
                        print(f"[QUEUE] stop_on_failure=true. Pausing queue.")
                    self._mark_paused(pause, detail=f"not set aside as out of time: {entry['timeout_park']}"
                                      if entry.get("timeout_park") else None)   # [ORCH-TIMEOUT-PARKS] why it is not parked

            # ORCH-STDOUT-1 — post-route oracle. Reports; changes no state and no verdict.
            for v in check_gate_log_invariants([entry]):
                print(f"[QUEUE] ⛔ ORCH-STDOUT-1 invariant: {v}")

            if side:                                 # [PARALLEL-ORCH-ROUTE-1] the side lane's own record
                self.side_batch = None
                self.side_process = None
            else:
                self.current_batch = None
                self.current_process = None
                # [TEST-TURN-BETWEEN-1] a route has ended: one turn may come before the next. A brief refused before the fire
                # built nothing, so a turn given before it is not given again.
                if exit_code in (0, EXIT_STOPPED, EXIT_HELD) or red_kind(
                        route_record(batch_name, start_time.isoformat())) != RED_PREFIRE:
                    self.test_turn = {"state": "due", "after": batch_name, "at": end_time.isoformat(timespec="seconds")}
            self._save_state()

        self._push_timeout_alerts()              # [ORCH-TIMEOUT-PARKS]
        if exit_code not in (0, EXIT_STOPPED, EXIT_HELD):
            self._tell_red(entry, pause)         # [QUEUE-EMPTY-AFTER-RED-1]
        if exit_code == 0:                       # [KANBAN-AUTO-CLOSE-1] outside self.lock: it may wait on a lock
            said = auto_close(QUEUE_DONE / batch_name if (QUEUE_DONE / batch_name).exists() else next_batch,
                              batch_name, b_repo, log_path)
            print(f"[QUEUE] 📋 Kanban: {batch_name}: {said}")
            with self.lock:
                entry["kanban"] = said
                self._save_state()
            bugs = bug_auto_close(QUEUE_DONE / batch_name if (QUEUE_DONE / batch_name).exists() else next_batch,
                                  batch_name, b_repo, log_path)    # [BUG-AUTO-CLOSE-1] only when the brief names one
            if bugs is not None:
                print(f"[QUEUE] 🐞 Bug Registry: {batch_name}: {bugs}")
                with self.lock:
                    entry["bugs"] = bugs
                    self._save_state()
            pushed = auto_push(batch_name, b_repo, log_path)       # [AUTO-PUSH-AFTER-MERGE-1] H-1, after the close
            print(f"[QUEUE] ⬆ push: {batch_name}: {pushed}")
            with self.lock:
                entry["push"] = pushed
                self._save_state()
            pin = agentic_pin_after_merge(batch_name, b_repo, log_path)   # [AGENTIC-PIN-AFTER-MERGE-1]
            if pin is not None:
                print(f"[QUEUE] 🤖 agentic pin: {batch_name}: {pin}")
                with self.lock:
                    entry["agentic_pin"] = pin
                    self._save_state()
        if self.red_lane == batch_name:          # [RED-MAIN-LANE-1] paused again after the lane brief
            self._end_red_lane(batch_name, exit_code)


    def _test_turn_step(self, brief: Path) -> bool:
        """[TEST-TURN-BETWEEN-1] True: `brief` is not fired now, a safety bundle has its one test turn first. Never raises and
        never pauses; whatever cannot be read ends the wait."""
        rec = getattr(self, "test_turn", None)
        if not isinstance(rec, dict) or rec.get("state") not in ("due", "waiting"):
            return False
        if self.status != "running" or self.red_lane or read_kill() is not None:
            return False                             # those steps say what holds; the wait keeps its own end
        said, now, before = None, TEST_TURN_CLOCK().timestamp(), self.waiting
        try:
            st = slot_turn_module()
            if turn_wait_off():
                new = st.spent(rec, "switched off", now)
            elif st.urgent(brief, prefire.parse_microfire_trigger):
                new = rec if rec["state"] == "due" else st.spent(rec, f"{brief.name} is a P0", now)
            else:
                slot, why = _read_within(TEST_TURN_READ_S, st.read_slot, slot_lock_path())
                new, said = (st.spent(rec, f"the test slot: {why}", now), None) if why else st.judge(
                    rec, slot, now, any_bundle=not SAFETY_TIER.match(brief.name))      # [GATE-SLOT-TURN-1]
        except Exception as e:                       # a damaged record, a file that is not there: no wait
            new, said = {"state": "spent", "why": f"not judged ({type(e).__name__}: {e})"}, None
        line = f"{brief.name} {said}" if said else None
        if new != rec or (line and line != before):
            with self.lock:
                if line or rec.get("state") == "waiting":
                    self.waiting = line
                self.test_turn = new
                self._save_state()
        if line and line != before:
            print(f"[QUEUE] 🧪 {line} — one turn, then the queue goes on (TEST-TURN-BETWEEN-1)")
        elif new.get("state") == "spent" and (new.get("bundle") or new["why"].startswith(("not judged", "the test slot"))):
            print(f"[QUEUE] 🧪 test turn: {new['why']} — the queue goes on with {brief.name}")
        return bool(said)

    def _nightly_through_pause(self) -> bool:
        """[EXECUTOR-AUTH-WATCH-1] George 2026-12-10 15:55 ET G-1: the nightly full gate needs no executor, so a pause
        on executor-auth:<brief> does not skip it (12-10 02:30 was skipped "daemon paused"). ORCH_NIGHTLY_ON_AUTH_PAUSE=off
        ⇒ as before. [RED-ON-MAIN-LIFTS-1] (PL-1) nor does a red-on-main pause: what is red on main is what it shows.
        Every other pause still defers it."""
        if self.status == "paused" and str(self.paused_reason or "").startswith(RED_ON_MAIN_PREFIX):
            return not red_main_lifts_off()
        if os.environ.get(NIGHTLY_ON_AUTH_PAUSE_VAR, "").strip().lower() == "off":
            return False
        return self.status == "paused" and str(self.paused_reason or "").startswith("executor-auth:")

    def _dry_step(self, now: Optional[datetime] = None) -> None:
        """[QUEUE-DRY-LINE-1] once per loop pass: open a dry spell (idle_since), close one (a record when ≥ 1 min), and
        at QUEUE_DRY_SLIP_MIN minutes start the one bounded census read (a thread; the loop never waits on it)."""
        if not queue_dry_on():
            return
        now = now or datetime.now()
        queued = QUEUE_DIR.is_dir() and any(f.is_file() for f in QUEUE_DIR.glob("*.md"))
        dry = not self.current_batch and not getattr(self, "side_batch", None) and not queued
        since = getattr(self, "idle_since", None)
        saved = getattr(self, "_saved_dry", None)
        if saved and since is None:                  # [DRY-SPELL-RESTART-1] the spell open when the last daemon stopped
            self._saved_dry = None
            if dry:
                with self.lock:
                    self.idle_since, self.dry_census = saved["since"], saved.get("census")
                    self._save_state()
                print(f"[QUEUE] 🏜 queue dry spell carried across the daemon restart: dry since "
                      f"{str(saved['since'])[11:16]}")
                return
            self._end_dry_spell(saved["since"], now, census=saved.get("census"), reason="daemon-restart")
        if dry and since is None:
            with self.lock:
                self.idle_since, self.dry_census = now.isoformat(timespec="seconds"), None
                self._save_state()
            return
        if not dry and since is not None:
            self._end_dry_spell(since, now)
            with self.lock:
                self.idle_since = self.dry_census = None
                self._save_state()
            return
        if dry and since and self.dry_census is None and not self._dry_census_live:
            try:
                mins = (now - datetime.fromisoformat(since)).total_seconds() / 60
            except ValueError:
                return
            if mins >= QUEUE_DRY_SLIP_MIN:
                self._dry_census_live = True
                threading.Thread(target=self._dry_census, args=(since,), daemon=True).start()

    def _dry_census(self, since: str) -> None:
        got = dry_census_run()
        same = False
        with self.lock:
            self._dry_census_live = False
            if self.idle_since == since:              # still the same spell
                self.dry_census = got
                self._save_state()
                same = True
        if same and queue_dry_alert_on() and isinstance(got.get("authorable"), int) and got["authorable"] > 0:
            said = owner_push(QUEUE_DRY_ALERT_KIND, queue_dry_alert_text(since, datetime.now(), got),
                              key=f"{QUEUE_DRY_ALERT_KIND}:{since}")      # [QUEUE-DRY-AUTHOR-ALERT-1]
            print(f"[QUEUE] 🏜 queue dry with authorable work: {said}")
        print(f"[QUEUE] 🏜 queue dry since {since[11:16]}: census — "
              + (f"{got['authorable']} authorable, next {got.get('next') or '-'}" if got.get("authorable") is not None
                 else f"not measured ({got.get('why')})"))

    def _end_dry_spell(self, since: str, now: datetime, census: Optional[dict] = None,
                       reason: Optional[str] = None) -> None:
        try:
            mins = round((now - datetime.fromisoformat(since)).total_seconds() / 60, 1)
        except (TypeError, ValueError):
            return
        if mins < 1:
            return
        c = census if isinstance(census, dict) else (self.dry_census if isinstance(self.dry_census, dict) else {})
        rec = {"start": since, "end": now.isoformat(timespec="seconds"), "min": mins,
               "authorable": c.get("authorable"), "next": c.get("next"), "census_at": c.get("at")}
        if reason:                                    # [DRY-SPELL-RESTART-1] closed by a daemon restart
            rec["end_reason"] = reason
        print(f"[QUEUE] 🏜 queue dry spell ended: {mins} min since {since[11:16]}"
              + (f" ({c.get('authorable')} authorable on the Kanban)" if c.get("authorable") is not None else ""))
        try:
            spells = queue_dry_spells() + [rec]
            queue_dry_spells_file().parent.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(queue_dry_spells_file(), spells[-QUEUE_DRY_KEEP:])
        except OSError as e:
            print(f"[QUEUE] could not write {queue_dry_spells_file()}: {e}")

    def _tell_red(self, entry: dict, pause: Optional[str]) -> None:
        """[QUEUE-EMPTY-AFTER-RED-1] a build ended red: one line for the main session at once. Never raises."""
        if not empty_after_red_on():
            return
        try:
            name = str(entry.get("file"))
            goes = f"the queue is paused ({pause})" if pause else f"the queue goes on, {len(self._scan_queue())} queued"
            text = (f"BUILD RED: {re.sub(r'[.]md$', '', name)} (exit {entry.get('exit_code')}, "
                    f"{float(entry.get('duration_s') or 0) / 60:.0f} min, {entry.get('red') or 'not judged'}); {goes}; log "
                    f"{entry.get('log_file')}")
            tell_main_session(text)
            told = (owner_stop(pause) if pause else None) or entry.get("red") == RED_TIMEOUT or (
                entry.get("safety_park") and not pause)
            if not told:
                print(f"[QUEUE] 📣 {owner_push(BUILD_RED_KIND, text, key=f'{BUILD_RED_KIND}:{name}:' + str(entry.get('started_at')))}")
        except Exception as e:                      # a word never takes the daemon down
            print(f"[QUEUE] 📣 the red was not told ({type(e).__name__}: {e})")

    def _empty_after_red_step(self, now: Optional[datetime] = None) -> None:
        """[QUEUE-EMPTY-AFTER-RED-1] every EMPTY_AFTER_RED_MIN minutes while the last build was red and nothing is queued or
        built: say it when a lane holds something that could go. Never raises."""
        if not empty_after_red_on() or self.current_batch or getattr(self, "side_batch", None) or not self.failed:
            return
        try:
            red = self.failed[-1]
            at = str(red.get("finished_at") or "")
            if any(str(e.get("finished_at") or "") > at for e in self.completed[-1:] + self.stopped[-1:] + self.held[-1:]):
                return                                       # something was built since
            if self._scan_queue():
                return
            now = now or datetime.now()
            since = max(datetime.fromisoformat(s) for s in (at, str(getattr(self, "idle_since", None) or at)))
            mins = int((now - since).total_seconds() // 60)
            slot = (red.get("file"), at, mins // EMPTY_AFTER_RED_MIN)
            if mins < EMPTY_AFTER_RED_MIN or slot == self._empty_said:
                return
            self._empty_said = slot
            ready = ready_in_lanes(datetime.fromisoformat(at))
            if not ready:
                return
            text = (f"QUEUE EMPTY {mins} min after {re.sub(r'[.]md$', '', str(red.get('file')))} red — " + "; ".join(ready[:6])
                    + (f" (+{len(ready) - 6} more)" if len(ready) > 6 else ""))
            tell_main_session(text, now)
            if not any(r.get("kind") == QUEUE_EMPTY_KIND for r in owner_alerts_pending()):
                print(f"[QUEUE] 📣 {owner_push(QUEUE_EMPTY_KIND, text, key=f'{QUEUE_EMPTY_KIND}:{slot}')}")
        except Exception as e:                      # a look never takes the loop down
            print(f"[QUEUE] 📣 the empty queue was not looked at ({type(e).__name__}: {e})")

    def _finish_red_step(self, mono: Optional[float] = None, now: Optional[datetime] = None) -> None:
        """[FINISH-RED-WAKE-1] every FINISH_RED_SCAN_EVERY_S: the stranded scan, its record, one alert per red."""
        if not (stranded_on() and finish_red_wake_on()):
            return
        mono = _FINISH_RED_CLOCK() if mono is None else mono
        if self._finish_red_at is None:
            self._finish_red_at = mono                # the first scan one period after the daemon starts
            return
        if mono - self._finish_red_at < FINISH_RED_SCAN_EVERY_S:
            return
        self._finish_red_at = mono
        try:
            found = write_stranded(now)
        except Exception as e:                      # a scan never takes the loop down
            print(f"[QUEUE] ⛔ finish-red scan failed: {e}")
            return
        for e in found:
            if FINISH_RED_STAGE.match(str(e.get("stage") or "")):
                said = owner_push(FINISH_RED_KIND, finish_red_text(e, now or datetime.now()), key=finish_red_key(e))
                if "already pushed" not in said:
                    print(f"[QUEUE] ⛔ finish red: {stranded_text(e)} — {said}")

    def _stranded_prestep(self) -> None:
        """[LANE-STRANDED-LINE-1] the nightly full gate's pre-step: scan, record, one line. Never raises."""
        if not stranded_on():
            return
        try:
            found = write_stranded()
        except Exception as e:                      # a pre-step never takes the nightly down
            print(f"[QUEUE] 🌙 stranded scan failed: {e}")
            return
        print(f"[QUEUE] 🌙 stranded routes: {len(found)}"
              + (" — " + "; ".join(stranded_text(e) for e in found[:5]) if found else ""))

    def _full_gate_step(self) -> bool:
        """[ORCH-GATE-COST-1] D4: run one nightly full gate that is due, if the daemon is running and idle. True
        when it ran one (the loop polls the control file again before its next brief). Due: the repo's
        `full_gate_nightly` time has passed today and no full gate ran for it today. Not running (paused) or not
        idle (admission would refuse a route now) ⇒ deferred, said once a day per reason; it runs at the next idle
        moment today. A day that ended with its window deferred is said SKIPPED, once."""
        schedule = full_gate_schedule()
        if not schedule:
            return False
        now = FULL_GATE_CLOCK()
        today, changed = now.date().isoformat(), False
        self._late_waits = set()                         # [NIGHTLY-MISSED-SAID-1]
        if self._alive_at is not None:                   # the loop may be awake before the next heartbeat is
            self._note_awake(max(now, self._alive_at))
        if not self._missed_checked:                     # [NIGHTLY-MISSED-FLAG-1] once per daemon start
            self._missed_checked, self._slept = True, None
            changed = self._note_missed_windows(schedule, now)
        elif self._slept:                                # [NIGHTLY-MISSED-SAID-1] and once after each sleep
            slept, self._slept = self._slept, None
            changed = self._note_missed_windows(schedule, now, slept)
        for repo, (hh, mm, hhmm) in sorted(schedule.items()):
            rec = self.full_gate.setdefault(repo, {})
            missed = rec.get("deferred_day")
            if missed and missed != today and rec.get("ran_day") != missed:
                print(f"[QUEUE] 🌙 full-gate {repo}: SKIPPED {missed} — the {hhmm} window was missed "
                      f"({rec.get('deferred')}) and no idle moment followed that day")
                rec.update(skipped_day=missed, skipped=rec.get("deferred"), deferred_day=None, deferred=None)
                changed = True
            if rec.get("ran_day") == today or now.time() < dtime(hh, mm):
                continue
            if self.status != "running" and not self._nightly_through_pause():
                why = f"daemon {self.status}" + (f" ({self.paused_reason})" if self.paused_reason else "")
            else:
                why = self._late_wait(repo, now, datetime.combine(now.date(), dtime(hh, mm)))   # [NIGHTLY-MISSED-SAID-1]
                if not why:
                    ok, adm = admission.admit(repo, f"{FULL_GATE_PREFIX}nightly", orch_dir=ORCH_DIR,
                                              config_path=REPOS_CONFIG)
                    why = None if ok else f"busy — {adm}"
            if why:
                kind = why.split(" — ")[0].split(" (")[0]
                if rec.get("deferred_day") != today or rec.get("deferred_kind") != kind:
                    print(f"[QUEUE] 🌙 full-gate {repo}: due at {hhmm}, not run now — {why}; it runs at the next "
                          f"idle moment today, else it is logged SKIPPED")
                    rec.update(deferred_day=today, deferred=why, deferred_kind=kind)
                    changed = True
                continue
            rec.update(ran_day=today, deferred_day=None, deferred=None, deferred_kind=None)
            if self.status != "running":   # [EXECUTOR-AUTH-WATCH-1] only _nightly_through_pause lets a pause get here
                print(f"[QUEUE] 🌙 full-gate {repo}: running through the pause ({self.paused_reason}) — the full gate "
                      f"needs no executor; nothing else fires "
                      f"({RED_MAIN_LIFTS_VAR if self.paused_reason.startswith(RED_ON_MAIN_PREFIX) else NIGHTLY_ON_AUTH_PAUSE_VAR}"
                      f"=off stops this)")
            self._stranded_prestep()                     # [LANE-STRANDED-LINE-1]
            self._run_full_gate(repo, hhmm)
            return True
        if changed:
            with self.lock:
                self._save_state()
        return False

    def _note_awake(self, now: datetime) -> None:
        """[NIGHTLY-MISSED-SAID-1] a sign of life. Two of them more than WOKE_GAP_S apart, or more suspended time than at the
        last one: the machine has just woken. More than OUTAGE_GAP_S apart: it slept, and a window may have passed."""
        (prev, self._alive_at), (was, self._suspended_at) = (self._alive_at, now), (self._suspended_at, suspended_s())
        if prev is None:
            return
        gap = (now - prev).total_seconds()
        if gap > OUTAGE_GAP_S:
            self._slept = (prev, now)
        if gap > WOKE_GAP_S or (was is not None and self._suspended_at is not None and self._suspended_at - was > WOKE_SUSPENDED_S):
            self._woke_at = now
            print(f"[QUEUE] 💓 the machine is awake again: last sign of life {prev:%m-%d %H:%M}, now {now:%m-%d %H:%M}")

    def _late_wait(self, repo: str, now: datetime, due: datetime) -> Optional[str]:
        """[NIGHTLY-MISSED-SAID-1] why a full test that is late does not begin yet; None: it may. NIGHTLY_QUIET_MIN minutes at
        most, counted from the first time it had to wait. While it waits, run_loop fires no build of `repo` (_late_waits)."""
        if nightly_missed_off() or (now - due).total_seconds() < NIGHTLY_LATE_S:
            return None
        steps = clock_steps()
        try:
            step = datetime.fromisoformat(str(steps[-1]["at"])).replace(tzinfo=None) if steps else None
        except ValueError:
            step = None
        facts = [f"{what} {at:%H:%M:%S}" for what, at in (("the clock stepped at", step), ("the machine woke at", self._woke_at),
                                                          ("the machine booted at", machine_booted_at()))
                 if at is not None and 0 <= (now - at).total_seconds() < NIGHTLY_QUIET_MIN * 60]
        if not facts:
            return None
        if self._late_from.get(repo, (None,))[0] != due:
            self._late_from[repo] = (due, now)
        until = self._late_from[repo][1] + timedelta(minutes=NIGHTLY_QUIET_MIN)
        if now >= until:
            return None
        self._late_waits.add(repo)
        return f"late — it waits for a clock at rest ({', '.join(facts)}), until {until:%H:%M:%S} at the latest; no build of {repo} goes first"

    def _note_missed_windows(self, schedule: dict, now: datetime, slept: Optional[tuple] = None) -> bool:
        """[NIGHTLY-MISSED-FLAG-1] each scheduled repo whose latest window no daemon saw (missed_window) is said MISSED
        once, with one record-only owner alert (kind nightly-missed, keyed repo + day). Today's window: it runs at the
        next idle moment as before (the catch-up). An earlier day's: today's window, still ahead, covers it.
        ORCH_NIGHTLY_MISSED=off ⇒ nothing. Writes no record: returns False (the caller's save flag)."""
        if nightly_missed_off():
            return False
        today = now.date().isoformat()
        why = ("no daemon was running at the window" if not slept else
               f"the machine slept through the window ({slept[0]:%m-%d %H:%M} to {slept[1]:%m-%d %H:%M})")
        for repo, (hh, mm, hhmm) in sorted(schedule.items()):
            rec = self.full_gate.setdefault(repo, {})
            day = missed_window(rec, hh, mm, now)
            if not day:
                continue
            last = rec.get("last") if isinstance(rec.get("last"), dict) else {}
            prior = f"last full gate {last.get('outcome') or '?'} {str(last.get('at') or '?')[:16]}"
            if day == today:
                plan = "the catch-up full gate runs at the next idle moment today"
            else:
                mins = int((datetime.combine(now.date(), dtime(hh, mm)) - now).total_seconds() // 60)
                plan = f"today's {hhmm} window (in {mins} min) runs a full gate over the same main — it covers it"
            line = f"full-gate {repo}: MISSED {day} {hhmm} — {why} ({prior}); {plan}"
            told = nightly_missed_words(repo, rec, day, now)                    # [NIGHTLY-MISSED-SAID-1]
            print(f"[QUEUE] 🌙 {line}")
            print(f"[QUEUE] 🌙 full-gate {repo}: {told}")
            line = f"{told}. {line}"
            named = (lambda *_: "named in the outage alert") if (repo, day) in self._outage_nightly else None
            print(f"[QUEUE] 🌙 {owner_push('nightly-missed', line, key=f'nightly-missed:{repo}:{day}', toast=named)}")
        return False

    def _run_full_gate(self, repo: str, hhmm: str) -> int:
        """[ORCH-GATE-COST-1] D4: `orchestrator.py full-gate --repo <repo> --trigger nightly`, its stdout+stderr to
        logs/<log_subdir>/full-gate-<ts>.log (ORCH-STDOUT-1's shape: a file, never a pipe), under FULL_GATE_WALL_S.
        The run takes the repo's fire lock itself; the daemon records it as full_gate_running, never as a route
        (current_batch stays empty). Returns its exit code: 0 PASS, 1 NEW FAILURES or BLOCKED, 2 refused."""
        started = datetime.now()
        log_path = LOG_DIR / _log_subdir(repo) / f"{FULL_GATE_PREFIX}{started:%Y%m%d-%H%M%S}.log"
        cmd = (f"cd {shlex.quote(str(ORCH_DIR))} && unset ANTHROPIC_API_KEY && python3 -u orchestrator.py full-gate "
               f"--repo {shlex.quote(repo)} --trigger nightly --log-file {shlex.quote(str(log_path))}"
               f" --due {started.date().isoformat()}T{hhmm}:00")                 # [NIGHTLY-MISSED-SAID-1]
        with self.lock:
            self.full_gate_running = {"repo": repo, "started_at": started.isoformat(), "log": str(log_path)}
            self._save_state()
        print(f"[QUEUE] 🌙 full-gate {repo}: nightly {hhmm} — running the full SIT + unit suites; log={log_path}")
        rc, note = -2, ""
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as lf:
                lf.write(f"=== QUEUE FULL GATE ===\nRepo: {repo}\nStarted: {started.isoformat()}\nCommand: {cmd}\n"
                         f"{'=' * 60}\n\n")
                lf.flush()
                proc = self.current_process = subprocess.Popen(cmd, shell=True, executable="/bin/bash",
                                                               stdout=lf, stderr=subprocess.STDOUT)
                try:
                    rc = proc.wait(timeout=FULL_GATE_WALL_S)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    rc, note = -1, f" (the daemon's {FULL_GATE_WALL_S}s backstop fired)"
                lf.write(f"\n{'=' * 60}\nFinished: {datetime.now().isoformat()}\nExit: {rc}{note}\n")
        except Exception as e:
            note = f" (error: {e})"
        result = _read_json(ORCH_DIR / "state" / f"{FULL_GATE_PREFIX}{_marker_slug(repo)}.json")
        fresh = str(result.get("started_at") or "") >= started.isoformat()[:19]
        outcome = (result.get("outcome") if fresh and result.get("outcome") else
                   "REFUSED" if rc == 2 else f"exit {rc}")
        sha = str(result.get("sha") or "?")[:7] if fresh else "-"
        with self.lock:
            self.full_gate.setdefault(repo, {})["last"] = {"at": datetime.now().isoformat(), "exit": rc,
                                                            "outcome": outcome, "sha": sha, "log": str(log_path)}
            self.full_gate_running = None
            self.current_process = None
            self._save_state()
        print(f"[QUEUE] 🌙 full-gate {repo}: {outcome} (exit {rc}{note}) — sha {sha}; log={log_path}")
        return rc

    def _pilot_refresh_step(self) -> bool:
        """[PILOT-REFRESH-SCHEDULE-1] the scheduled pilot refresh: True when one ran (the loop polls the control file
        again before its next brief). Judged at most once a day, and only once that day's nightly full gate of the
        pilot's repo has a result: a PASS that day, the cadence met, no STOP / FREEZE / route / full gate ⇒ it runs
        `scripts/pilot_refresh.py run --scheduled`; anything else is said once and the day is done. Before 03:45, paused,
        a full gate in hand, or admission busy ⇒ not judged yet (it runs at the next idle moment that day)."""
        try:
            pr = pilot_refresh_module()
            cfg = pr.config()
        except Exception as e:                       # a broken script must never stop the queue
            if self.pilot_refresh_day != "config-error":
                print(f"[QUEUE] 🧪 pilot-refresh: not scheduled — scripts/pilot_refresh.py unusable ({e})")
                self.pilot_refresh_day = "config-error"
            return False
        repo = cfg.get("nightly_repo")
        if not cfg.get("scheduled", True) or repo not in full_gate_schedule():
            return False
        now = PILOT_REFRESH_CLOCK()
        today = now.date().isoformat()
        if (self.pilot_refresh_day == today or now.time() < PILOT_REFRESH_NOT_BEFORE or self.status != "running"
                or self.full_gate_running):
            return False
        nightly = _read_json(ORCH_DIR / "state" / f"{FULL_GATE_PREFIX}{_marker_slug(repo)}.json")
        if str(nightly.get("started_at") or "")[:10] != today or not nightly.get("finished_at"):
            return False                             # tonight's nightly has not run (or not finished) yet
        ok, adm = admission.admit(repo, "pilot-refresh-scheduled", orch_dir=ORCH_DIR, config_path=REPOS_CONFIG)
        if not ok:
            return False
        bl = pr.blockers(cfg, pr.Host(), scheduled=True)
        self.pilot_refresh_day = today
        if bl:
            print(f"[QUEUE] 🧪 pilot-refresh: not today — {bl[0]}" + (f" (+{len(bl) - 1} more)" if len(bl) > 1 else ""))
            return False
        self._run_pilot_refresh(now)
        return True

    def _run_pilot_refresh(self, started: datetime) -> int:
        """`scripts/pilot_refresh.py run --scheduled`, its log lines to logs/pilot-refresh/refresh-<ts>.log, under
        PILOT_REFRESH_WALL_S. The run is recorded by the script itself (state/pilot-refresh.json); this says its line."""
        log_path = LOG_DIR / "pilot-refresh" / f"refresh-{started:%Y%m%d-%H%M%S}.log"
        print(f"[QUEUE] 🧪 pilot-refresh: scheduled (every other day after a PASS nightly) — log={log_path}")
        rc = -2
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as lf:
                proc = self.current_process = subprocess.Popen(
                    [sys.executable, "-u", str(ORCH_DIR / "scripts" / "pilot_refresh.py"), "run", "--scheduled"],
                    cwd=str(ORCH_DIR), stdout=subprocess.DEVNULL, stderr=lf,
                    env={**os.environ, "PILOT_REFRESH_LOG": str(log_path)})
                try:
                    rc = proc.wait(timeout=PILOT_REFRESH_WALL_S)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    rc = -1
                    lf.write(f"the daemon's {PILOT_REFRESH_WALL_S}s backstop fired\n")
        except Exception as e:
            print(f"[QUEUE] 🧪 pilot-refresh: could not run ({e})")
        finally:
            self.current_process = None
        last = _read_json(ORCH_DIR / "state" / "pilot-refresh.json").get("last") or {}
        print(f"[QUEUE] 🧪 pilot-refresh: exit {rc} — {last.get('outcome', '?')} · pilot "
              f"{str(last.get('pilot_sha') or '?')[:8]} · {((last.get('t1') or {}).get('summary') or 'no T1')}")
        return rc

    def _wait_for_admission(self, batch_name: str, why: str):
        """[ORCH-CAPACITY-1] C1: admission said no — nothing fired, the brief stays first in queue/, and the loop
        asks again after the cooldown. One log line per change of reason (MemAvailable moving is not a change);
        `status` line 1 shows the latest as `waiting: …`."""
        said = re.sub(r"MemAvailable [\d.]+ GiB", "MemAvailable … GiB", why)
        if said != self._waiting_said:
            print(f"[QUEUE] 🛡 admission: waiting before {batch_name} — {why}")
            self._waiting_said = said
        with self.lock:
            self.current_batch = None
            self.waiting = f"{batch_name} — {why}"
            self._save_state()
        if self.status == "running":
            time.sleep(self.config["cooldown_seconds"] or PAUSED_POLL_S)

    def _executor_auth_step(self, next_batch: Path, batch_name: str, claim: Path) -> tuple[bool, Optional[str]]:
        """[ORCH-EXECUTOR-AUTH-PROBE-1] G-C2: (fire?, the EXECUTOR_AUTH_CHECKED value for the route command). Off or a
        gates-only re-gate ⇒ no probe. Not ok ⇒ the claim is released, nothing fires, the brief stays first in queue/,
        and the daemon pauses — executor-auth:<brief> (only George can fix it) or executor-check:<brief>
        (BLOCKED(environment)). Never lifted by the daemon itself: George's resume."""
        if executor_auth.probe_off():
            print(f"[QUEUE] 🛡 executor-auth: OFF ({executor_auth.PROBE_VAR}=off) — not checked")
            self._auth_said = "OFF"
            return True, None
        if prefire.regate_line(next_batch) is not None:
            return True, None
        checked = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        v = executor_auth.probe()
        if v.ok:
            if getattr(self, "_auth_said", None) != "CLEAN":
                print(f"[QUEUE] 🛡 executor-auth: CLEAN — {v.detail}")
            self._auth_said = "CLEAN"
            return True, checked
        admission.release(claim)
        fix = executor_auth.fix_for(v.kind)
        if v.kind == "auth":
            reason = (f"executor-auth:{batch_name} — Toni's login has expired or been refused; only George can fix "
                      f"it: run claude, then /login, then resume")
        else:
            reason = (f"executor-check:{batch_name} — BLOCKED(environment): the executor check could not reach a "
                      f"verdict; not a login problem — check the network and the claude CLI, then resume")
        with self.lock:
            self.current_batch = None
            self._mark_paused(reason, say=False, detail=f"{v.detail} {fix}")
            self._save_state()
        self._auth_said = "BLOCKED"
        print(f"[QUEUE] 🛡 executor-auth: BLOCKED — {v.detail} — {batch_name} not fired; {fix} "
              f"Then: {resume_command(reason)}")
        return False, None

    def _self_merge_step(self, batch_name: str, b_repo: str) -> bool:
        """[DEMOTION-SELF-MERGE-DETECT-1] (937) before each fire: True ⇒ fire; False ⇒ paused safety-red, nothing
        fired, the brief stays first in queue/. One `🛡 self-merge:` line either way."""
        if os.environ.get(SELF_MERGE_VAR, "").strip().lower() == "off":
            return True
        repo = repo_route(b_repo)
        if repo is None:
            return True
        tip = _ca_git(repo.path, "rev-parse", repo.merge_target)
        if not tip:
            print(f"[QUEUE] 🛡 self-merge: UNKNOWN — git cannot read {b_repo} {repo.merge_target}; not judged")
            return True
        base = _read_json(self_merge_file(b_repo)).get("baseline")
        hits: list = []
        if not base:
            _self_merge_record(b_repo, tip, "first sight")
            print(f"[QUEUE] 🛡 self-merge: BASELINE — {b_repo} {repo.merge_target} {tip[:8]} recorded; "
                  f"commits after it are judged from the next fire")
            base = tip
        elif base != tip:
            when = _ca_git(repo.path, "log", "-1", "--format=%ct", base)
            newer = float(when) - 86400 if when and when.isdigit() else None
            ranges = logged_merge_ranges(LOG_DIR / _log_subdir(b_repo), repo.merge_target, newer_than=newer)
            ranges += ledger_merge_tips(ledger_chain.ledger_path(ledger_chain.ledger_dir(LOG_DIR)), b_repo,
                                        repo.merge_target)
            found = unrecorded_merges(repo, base, ranges)
            if found is None:
                print(f"[QUEUE] 🛡 self-merge: UNKNOWN — git cannot judge {b_repo} {base[:8]}..{tip[:8]}; not judged")
            else:
                hits.extend(found)
        # The daemon's own checkout (the orchestrator repo, meta lane) holds its runtime files — state, logs, the
        # session log, killed markers — untracked by design: its live half is not judged. Measured 2026-11-25: three
        # such files there, none in clinical-mp's live checkout.
        if repo.path.resolve() == ORCH_DIR.resolve():
            live = []
        else:
            live = live_checkout_writes(repo, _repo_config(b_repo).get("briefs_subdir", "briefs"))
        if live is None:
            print(f"[QUEUE] 🛡 self-merge: UNKNOWN — git cannot read {b_repo}'s live checkout status; not judged")
        else:
            hits.extend(live)
        if not hits:
            if base != tip:
                _self_merge_record(b_repo, tip, "clean")
            print(f"[QUEUE] 🛡 self-merge: CLEAN — {b_repo} {repo.merge_target} {tip[:8]}: every commit since the "
                  f"baseline is an orchestrator merge; the live checkout holds nothing outside a route")
            return True
        named = "; ".join(str(h) for h in hits[:SELF_MERGE_NAMED]) + (
            f"; … +{len(hits) - SELF_MERGE_NAMED} more" if len(hits) > SELF_MERGE_NAMED else "")
        first = hits[0]
        reason = f"{SELF_MERGE_PREFIX}{b_repo}:{first.ref[:12] if first.kind != 'live-write' else first.ref}"
        fix = (f"AP-GEMMA demotion trigger PDT-57-1: stop the agent that did it, route its work through the queue, "
               f"LESSONS + Agent Inventory. If George rules it legitimate: "
               f"`cd {shlex.quote(str(ORCH_DIR))} && python3 queue_daemon.py accept-main {shlex.quote(b_repo)} "
               f"--reason \"<ruling>\"`, then resume")
        with self.lock:
            self.current_batch = None
            self._mark_paused(reason, say=False, detail=f"{named}. {fix}")
            self._save_state()
        print(f"[QUEUE] 🛡 self-merge: HOLD — DEMOTION-SELF-MERGE — {named} — {batch_name} not fired. {fix}. "
              f"Then: {resume_command(reason)}")
        return False

    def _wait_for_unkill(self, batch_name: str, killed: dict):
        """[ORCH-TONI-GUARDS-1] KILL exists: nothing fired, the brief stays in queue/, and the loop looks again after
        PAUSED_POLL_S. One log line per KILL (per what it says); `status` line 1 shows it as `waiting: …`."""
        why = f"KILL present ({kill_file()}: {killed.get('reason') or NO_REASON}, since {killed.get('at') or '?'})"
        if why != self._kill_said:
            print(f"[QUEUE] 🛡 {why} — {batch_name} not fired; nothing fires until "
                  f"`cd {shlex.quote(str(ORCH_DIR))} && python3 queue_daemon.py unkill --reason \"<text>\"` "
                  f"(ORCH-TONI-GUARDS-1)")
            self._kill_said = why
        with self.lock:
            self.current_batch = None
            self.waiting = f"{batch_name} — {why}"
            self._save_state()
        if self.status == "running":
            time.sleep(PAUSED_POLL_S)

    def _run_route(self, cmd: str, batch_name: str, log_path: Path, *, wall: Optional[dict] = None,
                   side: bool = False) -> int:
        """Run one route with its stdout+stderr going to `log_path`; return its exit code.

        ORCH-STDOUT-1. The child gets an open FILE as stdout — fire_toni's shape — never a
        pipe: a pipe nobody reads deadlocks once the child writes 64 KiB, and a pipe read into
        memory loses everything if the daemon dies mid-route. With a file there is no buffer to
        fill, output is on disk as it is produced (`tail -f` works), and a kill leaves a partial
        log. Appended, not truncated, so cancel_current's trailer and this one both land.

        Exit codes are unchanged: the child's own, -1 on timeout, -2 on any other error
        (including a log that cannot be opened). A trailer is written on every path it can be.

        [ORCH-CAPACITY-1] C4: the timeout is this route's wall (run_loop records it in current_batch), polled
        on ROUTE_CLOCK every ROUTE_POLL_S. A kill names the clock that fired and the phase the route was in.
        Outside run_loop there is no brief to derive from: the wall is the 180-minute cap's, plus the slack.
        """
        # [PARALLEL-ORCH-ROUTE-1] `wall` / `side`: the side lane's route (its own wall, its own process slot); a main
        # route's poll (every ROUTE_POLL_S) gives the side lane its chance to fire beside it.
        wall = wall or (self.current_batch or {}).get("wall") or admission.route_wall(
            None, "", env={"TONI_TIMEOUT_MIN": str(admission.TIMEOUT_HARD_CAP_MIN)}).as_dict()
        timeout = int(wall["seconds"])
        try:
            lf = open(log_path, "a", encoding="utf-8")
        except Exception as e:
            print(f"[QUEUE] Error on {batch_name}: cannot open {log_path}: {e}")
            return -2
        with lf:
            note = ""
            proc = None
            try:
                lf.write(f"=== QUEUE ROUTE ===\nBatch: {batch_name}\n")
                lf.write(f"Started: {datetime.now().isoformat()}\nCommand: {cmd}\n{'='*60}\n\n")
                lf.flush()
                proc = subprocess.Popen(
                    cmd, shell=True, executable="/bin/bash",
                    stdout=lf, stderr=subprocess.STDOUT)
                if side:
                    self.side_process = proc
                else:
                    # [CANCEL-BEFORE-PROCESS-1] S7-CORE-96: a cancel given between the spawn and this line found no process to
                    # end; the route ran on and was recorded a second time, as passed. It is ended here.
                    with getattr(self, "lock", None) or contextlib.nullcontext():
                        self.current_process = proc
                        early = getattr(self, "_cancel_early", None) == batch_name
                    if early:
                        print(f"[QUEUE] {batch_name}: cancelled before its process was recorded — ended now")
                        proc.terminate()
                        try:
                            proc.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                deadline = ROUTE_CLOCK() + timeout
                while True:
                    try:
                        exit_code = proc.wait(timeout=max(0.0, min(ROUTE_POLL_S, deadline - ROUTE_CLOCK())))
                        break
                    except subprocess.TimeoutExpired:
                        if ROUTE_CLOCK() >= deadline:
                            raise
                        tick = None if side else getattr(self, "_side_lane_tick", None)
                        if tick is not None:
                            tick()                   # [PARALLEL-ORCH-ROUTE-1] never raises
            except subprocess.TimeoutExpired:
                why = (f"⏱ ROUTE WALL — the daemon's route wall fired on {batch_name} after {timeout}s, in phase "
                       f"{route_phase(log_path)}; the wall: {wall.get('describe')}. orchestrator.py's own clocks "
                       f"(Toni, each gate leg) had not ended the route. Killing.")
                print(f"[QUEUE] {why}")
                try:
                    lf.write(f"\n[QUEUE] {why}\n")
                    lf.flush()
                except Exception:
                    pass
                proc.kill()
                proc.wait()
                exit_code, note = -1, f" (timeout after {timeout}s)"
            except Exception as e:
                print(f"[QUEUE] Error on {batch_name}: {e}")
                exit_code, note = -2, f" (error: {e})"
            try:
                lf.write(f"\n{'='*60}\nFinished: {datetime.now().isoformat()}\n"
                         f"Exit: {exit_code}{note}\n")
            except Exception as e:
                print(f"[QUEUE] could not write trailer to {log_path}: {e}")
        return exit_code

    # ── [PARALLEL-ORCH-ROUTE-1] the side lane (Kanban 1459; C-2, George 2026-12-11 09:20 ET "aligned with all E1-6") ──
    # Rule #14 "one code route at a time" becomes one route per repo for config/repos.yaml `parallel_routes.repos`
    # (clinical-mp + orchestrator): separate repos, separate trees. While run_loop's route of one of them is firing, the
    # daemon may fire ONE route of `parallel_routes.side_repo` (orchestrator) beside it, from _run_route's poll, in a
    # thread of its own; it ends through _finish_route as any route does. Admission (the memory floor, and one route
    # per repo) still gates it; KILL, the repo's fire lock, the self-merge check, a pause, the red lane, a re-check,
    # max-consecutive, a full gate or a pilot refresh holds it. While it is live run_loop skips that repo's briefs.
    # ORCH_PARALLEL_REPOS=off or no `parallel_routes:` block ⇒ no side lane and one route across every repo.
    def _side_live(self) -> bool:
        t = getattr(self, "side_thread", None)
        return getattr(self, "side_batch", None) is not None or bool(t is not None and t.is_alive())

    def _side_filter(self, queue: list) -> list:
        """run_loop's queue less the side route's repo while it is live (that repo's lock would hold them; the next
        brief of another repo fires). The red-lane and re-check briefs are never dropped."""
        side = getattr(self, "side_batch", None)
        if not side:
            return queue
        keep = {getattr(self, "red_lane", None), getattr(self, "recheck", None)} - {None}
        return [b for b in queue if b.name in keep
                or (b.name != side.get("file") and _parse_batch_header(b).get("repo") != side.get("repo"))]

    def _side_say(self, said: str) -> None:
        """One line per change of what the side lane has to say (its poll runs every ROUTE_POLL_S)."""
        if said != getattr(self, "_side_said", None):
            print(f"[QUEUE] 🛤 side lane: {said}")
            self._side_said = said

    def _side_candidate(self, side_repo: str) -> Optional[Path]:
        """The first queued brief of `side_repo` in fire order whose `## Depends-on:` routes are all merged and that no
        parked brief holds — _next_brief's tests without its side effects (it never parks, waits or clears a
        re-check). None: nothing for the side lane now."""
        for brief in self._scan_queue():
            if _parse_batch_header(brief).get("repo") != side_repo:
                continue
            try:
                deps, unreadable = prefire.dependency_status(brief, QUEUE_DIR, repo_route)
            except Exception:
                continue
            if unreadable or any(not d.merged for d in deps):
                continue
            if self._parked_overlap(brief):
                continue
            return brief
        return None

    def _side_lane_tick(self) -> Optional[str]:
        """_run_route's poll of a main route calls this; it never raises. The name of the brief fired, or None."""
        try:
            return self._side_lane_fire()
        except Exception as e:
            self._side_say(f"not fired — {type(e).__name__}: {e}")
            return None

    def _side_lane_fire(self) -> Optional[str]:
        if not getattr(self, "is_daemon", False) or self.status != "running":
            return None
        if self.red_lane or self.recheck or self._side_live() or self.full_gate_running:
            return None
        if self.consecutive_count >= self.config["max_consecutive"]:
            return None
        side_repo = admission.side_lane_repo(REPOS_CONFIG)
        main_repo = getattr(self, "main_repo", None)
        if not side_repo or not main_repo or admission._slug(main_repo) == admission._slug(side_repo):
            return None
        if admission._slug(main_repo) not in admission.parallel_repos(REPOS_CONFIG):
            return None
        if pilot_refresh_busy():
            return None
        brief = self._side_candidate(side_repo)
        if brief is None:
            return None
        name = brief.name
        if self._fire_lock_held(side_repo):
            self._side_say(f"{name} waits — the {side_repo} fire lock is held")
            return None
        if read_kill() is not None:
            return None
        ok, why = admission.admit(side_repo, brief.stem, orch_dir=ORCH_DIR, config_path=REPOS_CONFIG)
        if not ok:
            self._side_say(f"{name} waits — {why}")
            return None
        keep = self.current_batch
        if not self._self_merge_step(name, side_repo):
            with self.lock:                      # the hold paused the queue; the main route's record stays its own
                self.current_batch = keep
                self._save_state()
            return None
        ok, why = admission.admit(side_repo, brief.stem, claim=True, claim_tag=SIDE_CLAIM_TAG, orch_dir=ORCH_DIR,
                                  config_path=REPOS_CONFIG)
        if not ok:
            self._side_say(f"{name} waits — {why}")
            return None
        claim = admission.claim_path(ORCH_DIR, tag=SIDE_CLAIM_TAG)
        hdr = _parse_batch_header(brief)
        b_model = hdr.get("model", self.config["model"])
        b_effort = hdr.get("effort", self.config["effort"])
        if "effort" in hdr:
            b_effort, said = header_effort(brief, b_effort)
            if said:
                print(said)
        wall = admission.route_wall(brief, side_repo, config_path=REPOS_CONFIG)
        start_time = datetime.now()
        log_path = route_log_path(side_repo, name, start_time)
        # no EXECUTOR_AUTH_CHECKED: the side route's orchestrator.py checks the executor itself (checked_by_daemon)
        cmd = route_command(brief, side_repo, b_model, b_effort, claim, None)
        beside = (self.current_batch or {}).get("file")
        with self.lock:
            self.side_batch = {"file": name, "repo": side_repo, "started_at": start_time.isoformat(),
                               "log_file": str(log_path), "wall": wall.as_dict(), "beside": beside}
            self._save_state()
        self._side_said = None
        print(f"[QUEUE] 🛤 side lane: firing {name} (repo={side_repo} model={b_model} effort={b_effort}) beside {beside} "
              f"({main_repo}) — PARALLEL-ORCH-ROUTE-1; 🛡 admission: {why}")
        print(f"[QUEUE] 🛤 side lane: ⏱ route wall {wall.describe()}; log={log_path}")
        t = threading.Thread(target=self._side_route_run, name="queue-side-lane", daemon=True,
                             args=(brief, name, side_repo, cmd, log_path, start_time, claim, wall.as_dict()))
        self.side_thread = t
        t.start()
        return name

    def _side_route_run(self, brief: Path, name: str, repo: str, cmd: str, log_path: Path, start_time: datetime,
                        claim: Path, wall: dict) -> None:
        """The side lane's thread: the route, its claim released, then _finish_route(side=True). Never raises."""
        exit_code = -2
        before = None if timeout_parks_off() else merge_state(repo, name)      # [ORCH-TIMEOUT-PARKS]
        if read_kill() is not None:          # once more, as in run_loop: nothing fired, the brief stays in queue/
            admission.release(claim)
            self._side_say(f"{name} not fired — KILL present ({kill_file()})")
            with self.lock:
                self.side_batch = None
                self._save_state()
            return
        try:
            exit_code = self._run_route(cmd, name, log_path, wall=wall, side=True)
        except Exception as e:
            print(f"[QUEUE] 🛤 side lane: {name}: {type(e).__name__}: {e}")
        finally:
            admission.release(claim)
        try:
            self._finish_route(brief, name, repo, start_time, log_path, exit_code, side=True, before=before, claim=claim)
        except Exception as e:
            print(f"[QUEUE] 🛤 side lane: {name}: the after-route step failed — {type(e).__name__}: {e}")
        finally:
            with self.lock:
                self.side_batch = None
                self.side_process = None
                self._save_state()

    def _cancel_side(self) -> None:
        """stop(): the side route goes with the daemon, as cancel_current takes the main one."""
        proc = getattr(self, "side_process", None)
        if proc is not None and proc.poll() is None:
            print(f"[QUEUE] 🛤 side lane: stopping {(getattr(self, 'side_batch', None) or {}).get('file')} with the daemon")
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    def stop(self):
        self.cancel_current()
        self._cancel_side()                          # [PARALLEL-ORCH-ROUTE-1]
        self.status = "stopped"
        self._save_state()


def start_daemon_thread(daemon):
    """Start daemon in a background thread. Returns the thread."""
    t = threading.Thread(target=daemon.run_loop, daemon=True, name="queue-daemon")
    t.start()
    return t


def _control_args(cmd: str, args: list) -> Optional[dict]:
    """[ORCH-CONTROL-SCOPE-1] C6: what `pause` / `resume` take, or None for anything they do not — `--help`
    and `-h` included (`pause --help` wrote a real pause request). None ⇒ usage, exit 2, nothing written."""
    if cmd == "pause":
        return None if args else {}
    opts, rest = {"reset_consecutive": False, "reason": None}, list(args)
    while rest:
        a = rest.pop(0)
        if a == "--reset-consecutive" and not opts["reset_consecutive"]:
            opts["reset_consecutive"] = True
        elif a == "--reason" and opts["reason"] is None and rest and not rest[0].startswith("-"):
            opts["reason"] = rest.pop(0)
        else:
            return None
    return opts


OWNER_RESUME_USAGE = 'owner-resume --reason <paused_reason, exactly> --by George --words "<his words>"'


def _owner_resume_args(args: list) -> Optional[tuple]:
    """[ORCH-RESUME-GUARD-1] `--reason R --by George --words W` (any order, each once) → (R, "George", W), or None:
    a missing or repeated option, `--by` other than George, empty words or the placeholder ⇒ usage, nothing written."""
    rest, opts = list(args), {}
    while rest:
        if len(rest) < 2 or rest[0] not in ("--reason", "--by", "--words") or rest[0] in opts:
            return None
        opts[rest[0]], rest = rest[1], rest[2:]
    if set(opts) != {"--reason", "--by", "--words"}:
        return None
    words = " ".join(opts["--words"].split())
    if opts["--by"] != OWNER_BY or not words or words == OWNER_WORDS_PLACEHOLDER or not opts["--reason"].strip():
        return None
    return opts["--reason"], OWNER_BY, words


def _override_args(args: list) -> Optional[tuple]:
    """`<repo> <branch> --verdict V --by B --reason R` → (repo, branch, V, B, R), or None when malformed."""
    if len(args) < 2 or args[0].startswith("--") or args[1].startswith("--"):
        return None
    repo, branch, rest, opts = args[0], args[1], args[2:], {}
    while rest:
        if len(rest) < 2 or rest[0] not in ("--verdict", "--by", "--reason") or rest[0] in opts:
            return None
        opts[rest[0]], rest = rest[1], rest[2:]
    if set(opts) != {"--verdict", "--by", "--reason"}:
        return None
    return repo, branch, opts["--verdict"], opts["--by"], opts["--reason"]


# [STATUS-SHORT-1] S7-CORE-93 Lane OE9 (Kanban 2245; Anthropic guides review U-3; George 2026-12-22 08:53 ET "agree with
# all 8", D-S7CORE92-13): `status` printed 18,538 characters on 2026-12-22, 12,107 of them the last 25 ended routes with
# every field. Plain `status` keeps line 1 and every key, and cuts only the long histories to their newest
# STATUS_KEEP entries; `status --full` is the old output and `status --json` (scripts, tick_status.py) is unchanged.
# STATUS_SHORT=off = --full.
STATUS_SHORT_VAR = "STATUS_SHORT"
STATUS_KEEP = 2
STATUS_ROUTE_LISTS = ("completed", "failed", "stopped", "held")
STATUS_ROUTE_KEYS = ("file", "exit_code", "outcome", "status", "reason", "started_at", "finished_at")


def short_status(r: dict) -> dict:
    """[STATUS-SHORT-1] `r` with its histories cut; every key stays and each cut list is counted in `cut`."""
    out, cut = dict(r), {}
    for k in STATUS_ROUTE_LISTS + ("clock_steps", "owner_resumes"):
        v = r.get(k)
        if not isinstance(v, list) or not v:
            continue
        keep = v[-STATUS_KEEP:]
        if k in STATUS_ROUTE_LISTS:
            keep = [{x: e[x] for x in STATUS_ROUTE_KEYS if x in e} if isinstance(e, dict) else e for e in keep]
        if len(v) > len(keep):
            cut[k] = len(v) - len(keep)
        out[k] = keep
    out["cut"] = {"older_entries": cut, "full": "queue_daemon.py status --full (or --json)"}
    return out


def main(argv: list) -> int:
    if not argv or argv == ["--start-running"]:
        said, kept = refuse_test_state()     # [STATE-FILE-OWNER-1] before the load
        if said:
            print(f"[QUEUE] ⛔ {said}")
        d = QueueDaemon()
        d.memory_lost = not kept
        d.start_running = bool(argv)   # [ORCH-CONTROL-SCOPE-1] C2
        start_auth_watch(d)            # [EXECUTOR-AUTH-WATCH-1] beside the loop, routes running or not
        start_clock_watch(d)           # [DAEMON-CLOCK-STEP-WATCH-1] beside the loop too
        start_heartbeat(d)             # [OUTAGE-PUSH-1] reads the last beat first, then beats beside the loop
        try:
            d.run_loop()
        except KeyboardInterrupt:
            d.stop()
            print("\\nQueue daemon stopped.")
        finally:
            stop_auth_watch(d)         # [EXECUTOR-AUTH-WATCH-1] the watch ends with the loop
            stop_clock_watch(d)        # [DAEMON-CLOCK-STEP-WATCH-1]
            stop_heartbeat(d)          # [OUTAGE-PUSH-1]
        return 0
    cmd = argv[0]
    if cmd in ("kill", "unkill"):
        # [ORCH-TONI-GUARDS-1] before QueueDaemon(): no queue state is read or written, whatever state it is in
        reason = _kill_args(cmd, argv[1:])
        if reason is None:
            print(USAGE, file=sys.stderr)
            return 2
        return kill(reason) if cmd == "kill" else unkill(reason)
    if cmd == "override":                     # [ORCH-QUEUE-PARK-RED-1] G-3: appended, never overwritten
        opts = _override_args(argv[1:])
        if opts is None:
            print("Usage: python3 queue_daemon.py " + OVERRIDE_USAGE, file=sys.stderr)
            return 2
        rc, msg = append_override(*opts)
        print(("✅ override appended — " if rc == 0 else "⛔ override refused — ") + msg)
        return rc
    if cmd == "accept-main":                  # [DEMOTION-SELF-MERGE-DETECT-1] (937) George's ruling
        rest = argv[1:]
        if len(rest) != 3 or rest[1] != "--reason" or not rest[2].strip():
            print("Usage: python3 queue_daemon.py accept-main <repo> --reason \"<text>\"", file=sys.stderr)
            return 2
        rc, msg = accept_main(rest[0], rest[2].strip())
        print(("✅ baseline moved — " if rc == 0 else "⛔ accept-main refused — ") + msg)
        return rc
    if cmd == "release-hold":                 # [ORCH-MERGE-HOLD-1] appended, then a gates-only re-gate queued
        opts = _release_args(argv[1:])
        if opts is None:
            print("Usage: python3 queue_daemon.py " + RELEASE_USAGE, file=sys.stderr)
            return 2
        rc, msg = release_hold(*opts)
        print(("✅ hold released — " if rc == 0 else "⛔ release refused — ") + msg)
        return rc
    if cmd == "stop-check":                   # [TICK-STOP-MARKER-1] the read every tick and lane makes first
        if argv[1:]:
            print("Usage: python3 queue_daemon.py stop-check", file=sys.stderr)
            return 2
        refusal = stop_refusal()
        if refusal:
            print("⛔ " + refusal)
            return 1
        print(f"✅ no STOP marker ({ORCH_DIR / STOP_FILE_NAME} and {ORCH_DIR.parent / '_eos'}/*/{STOP_FILE_NAME} absent)")
        return 0
    if cmd == "pilot-refresh":                # [PILOT-REFRESH-SCHEDULE-1] on demand; reads no queue state of its own
        return pilot_refresh_cli(argv[1:])
    if cmd == "owner-resume":                 # [ORCH-RESUME-GUARD-1] George's stops: his name and his words
        opts = _owner_resume_args(argv[1:])
        if opts is None:
            print("Usage: python3 queue_daemon.py " + OWNER_RESUME_USAGE, file=sys.stderr)
            return 2
        reason, by, words = opts
        rc, msg = request_control("owner-resume", reason=reason, owner={"by": by, "words": words})
        print(msg)
        return rc
    if cmd == "stranded":                     # [LANE-STRANDED-LINE-1] scan now, record, print; exit 1 when any
        if argv[1:] not in ([], ["--json"]):
            print("Usage: python3 queue_daemon.py stranded [--json]", file=sys.stderr)
            return 2
        found = write_stranded()
        print(json.dumps(found, indent=2) if argv[1:] else
              ("\n".join("⚠ stranded: " + stranded_text(e) for e in found) or "✅ no stranded route (finish-stages: "
               f"{ORCH_DIR.parent / '_eos'}/*/{FINISH_STAGES_NAME}, last {STRANDED_MAX_AGE_H} h)"))
        return 1 if found else 0
    if cmd == "depth":                        # [QUEUE-DEPTH-2] read-only; exit 1 when below the floor
        if argv[1:] not in ([], ["--json"]):
            print("Usage: python3 queue_daemon.py depth [--json]", file=sys.stderr)
            return 2
        dp = queue_depth(read_persisted_state())
        print(json.dumps(dp, indent=2) if argv[1:] else queue_depth_line(dp))
        return 1 if dp["low"] else 0
    d = QueueDaemon()
    if cmd == "enqueue" and len(argv) > 1:
        r = d.enqueue(argv[1])
        print(json.dumps(r, indent=2, ensure_ascii=False))
        if not r["ok"]:
            return 1                  # [ORCH-PREFIRE-DRYRUN-GATE-1] a refused enqueue is not a success
    elif cmd == "status" and argv[1:] in ([], ["--json"], ["--full"]):
        # [QUEUE-PAUSE-OPAQUE] P-PAUSE: this process is not the daemon. Line 1 and every daemon field
        # below come from what the daemon persisted, never from this object's own "idle".
        # [ORCH-CONTROL-SCOPE-1] C6: `--json` prints the JSON alone, for a machine reader.
        # [ORCH-LANE-1] O2: a paused daemon's notice — next brief, the resume command — on line 1 too.
        st = read_persisted_state()
        said_by = {k: st.get(k) for k in ("daemon_status", "paused_reason", "paused_at")}
        unknown = state_unknown(st)                # [STATE-FILE-OWNER-1]
        if unknown:
            st = {**st, "daemon_status": "unknown", "paused_reason": None, "paused_at": None}
        notice = pause_notice_for(st)
        # [ORCH-GATE-COST-1] D4: and each repo's last full-gate result, from state/full-gate-<repo>.json.
        summary = full_gate_summary()
        fg = full_gate_line(st, summary)
        fg_age = last_full_test_line(summary)      # [NIGHTLY-MISSED-SAID-1]
        # [ORCH-DEPENDS-ON-1] D4: the briefs the daemon passes over for a queued dependency, and those it held.
        deps = depends_on_line(st.get("depends_waiting"), depends_held())
        # [ORCH-QUEUE-PARK-RED-1] the briefs parked after a product red, waiting for George
        parked = parked_briefs()
        park = ("🅿 parked in queue/held/parked/: " + ", ".join(p["file"] for p in parked)) if parked else ""
        merge_held = held_briefs()                # [ORCH-MERGE-HOLD-1]
        if merge_held:
            park += (" | " if park else "") + "⏸ held for a human merge: " + ", ".join(p["file"] for p in merge_held)
        stops = [str(p) for p in stop_markers()]   # [TICK-STOP-MARKER-1]
        alert = auth_alert()                       # [EXECUTOR-AUTH-WATCH-1]
        apin = agentic_pin_last()                  # [AGENTIC-PIN-STATUS-1]
        apin_seg = agentic_pin_line(apin)
        code = code_state(st)                      # [DAEMON-STALE-CODE-1]
        cap_seg = cap_stall_line(st)               # [CAP-STALL-STATUS-1]
        cb = st.get("current_batch") if isinstance(st.get("current_batch"), dict) else {}
        qwait = prefire.queue_waits(QUEUE_DIR, skip=(cb.get("file"),))   # [QUEUE-WAIT-RECORD-1]
        qwait_seg = queue_wait_line(qwait)
        csteps = clock_steps()                     # [DAEMON-CLOCK-STEP-WATCH-1]
        clock_seg = clock_step_line(csteps)
        ovl_sum = overload_summary(overload_runs())   # [GATE-OVERLOAD-STATUS-1]
        ovl_seg = overload_line(ovl_sum)
        strand = stranded_record()                 # [LANE-STRANDED-LINE-1]
        unsaid = red_main_unsaid(sorted(QUEUE_DIR.glob("*.md")), st.get("paused_reason"), st.get("red_on_main"))
        lead = " | ".join(s for s in (red_main_unsaid_line(unsaid),                      # [RED-MAIN-FIX-LINE-SAID-1]
                                      safety_parked_line(safety_parked_files(parked)),   # [SAFETY-RED-PARK-1]
                                      stranded_line(strand), queue_dry_line(st)) if s)   # [QUEUE-DRY-LINE-1]
        if unknown:                                # [STATE-FILE-OWNER-1]
            lead = (f"⚠ the daemon's state is UNKNOWN — {QUEUE_STATE.name} says {said_by['daemon_status']} "
                    f"({said_by['paused_reason'] or '-'}), but {unknown}; a running daemon writes its own back within "
                    f"{HEARTBEAT_EVERY_S} s" + (f" | {lead}" if lead else ""))
        if argv[1:] != ["--json"]:
            print((f"{lead} | " if lead else "") + status_line(st) + (f" | {pause_notice_line(notice)}" if notice else "") + (f" | {fg}" if fg else "")
                  + (f" | {fg_age}" if fg_age else "")
                  + (f" | {deps}" if deps else "") + (f" | {park}" if park else "")
                  + (" | ⛔ STOP marker: " + ", ".join(stops) + " — enqueue refused" if stops else "")
                  + (f" | {auth_alert_line(alert)}" if alert else "")
                  + (f" | {apin_seg}" if apin_seg else "")
                  + (f" | {cap_seg}" if cap_seg else "")
                  + (f" | {qwait_seg}" if qwait_seg else "")
                  + (f" | {clock_seg}" if clock_seg else "")
                  + (f" | {ovl_seg}" if ovl_seg else "") + (f" | {code['words']}" if code["words"] else ""))
        r = d.get_status()
        r.update({k: st.get(k) for k in DAEMON_OWNED_KEYS})
        r["config"] = {**r["config"], **_executor_of(st)}   # the daemon's executor, not this process's
        if unknown:
            r["state_unknown"], r["state_says"] = unknown, said_by     # [STATE-FILE-OWNER-1]
        r["pause_notice"] = notice
        r["full_gate"] = summary
        r["stop_marker"] = stops   # [TICK-STOP-MARKER-1] [] when none
        r["executor_auth_alert"] = alert   # [EXECUTOR-AUTH-WATCH-1] None when none
        r["agentic_pin"] = apin   # [AGENTIC-PIN-STATUS-1] the last after-merge check (stale: redeployed since); None when none
        r["queue_depth"] = queue_depth(st)   # [QUEUE-DEPTH-2] queued briefs not firing, and whether below the floor
        r["cap_stall"] = cap_seg or None     # [CAP-STALL-STATUS-1] the cap holding a pause of another name; None otherwise
        r["queue_wait"] = qwait               # [QUEUE-WAIT-RECORD-1] queued briefs past the floor ([] when none)
        r["clock_steps"] = csteps[-10:]       # [DAEMON-CLOCK-STEP-WATCH-1] the newest recorded steps ([] when none)
        r["overload_runs"] = ovl_sum          # [GATE-OVERLOAD-STATUS-1] the last 24 h's OVERLOADED runs and re-runs
        r["queue_dry_min"] = queue_dry_minutes(st)   # [QUEUE-DRY-LINE-1] None when not dry (or no record)
        r["stranded"] = strand                # [LANE-STRANDED-LINE-1] the last scan's stranded routes ([] when none)
        r["code_state"] = code                # [DAEMON-STALE-CODE-1] the commit it runs, main, the own files that differ
        if not argv[1:] and os.environ.get(STATUS_SHORT_VAR, "").strip().lower() != "off":
            r = short_status(r)                # [STATUS-SHORT-1]
        print(json.dumps(r, indent=2, default=str))
    elif cmd in ("pause", "resume"):
        opts = _control_args(cmd, argv[1:])
        if opts is None:
            print(USAGE, file=sys.stderr)
            return 2
        rc, msg = request_control(cmd, **opts)
        print(msg)
        return rc
    elif cmd == "clear":
        r = d.clear_queue()
        print(json.dumps(r, indent=2))
    elif cmd == "config" and len(argv) == 3:
        # [CONFIG-TRUTH-1] a refusal is printed and the exit is 1. This process is not the daemon: a
        # running one keeps its config in memory and rewrites queue-state.json at its next save, so a
        # value written here while one may be running would change nothing — refused too, and said.
        key, value = argv[1:]
        _, error = parse_config(key, value)
        st = read_persisted_state()
        pid = st.get("pid")
        if error is None and st.get("daemon_status") not in (None, "stopped") and (
                pid is None or _pid_alive(pid) is not False):
            error = (f"{key} not set: a daemon may be running (daemon_status={st.get('daemon_status')}, "
                     f"pid {pid if pid is not None else 'not recorded'}); it keeps its config in memory and "
                     f"rewrites queue-state.json at its next save, so a value written here would change "
                     f"nothing — set it while no daemon runs")
        r = {"ok": False, "error": error} if error else d.update_config(key, value)
        if r["ok"]:
            r["config"] = {**r["config"], **_executor_of(read_persisted_state())}   # as `status` shows it
            r["note"] = "written to queue-state.json; the next daemon start reads it"
        print(json.dumps(r, indent=2, ensure_ascii=False))
        return 0 if r["ok"] else 1
    elif cmd == "check":
        # Boot assert B6 as a command — the two commands a human used to run by hand,
        # report-only. The daemon retires on start; this one never moves anything.
        violations = d.find_merged_briefs()
        for v in violations:
            print(f"FAIL {v}")
        print(f"B6: {len(violations)} queued brief(s) whose route already merged")
        return 1 if violations else 0
    elif cmd == "check-logs":
        # ORCH-STDOUT-1 over completed + failed + stopped, report-only. Deliberately NOT part of
        # `check`: B6's exit semantics stay B6's. Entries recorded before ORCH-STDOUT-1
        # have no log_file and report no-log-recorded until they roll out of the lists.
        violations = d.find_missing_gate_logs()
        for v in violations:
            print(f"FAIL {v}")
        counts = {}
        for v in violations:
            counts[v.reason] = counts.get(v.reason, 0) + 1
        breakdown = ", ".join(f"{n} {r}" for r, n in counts.items())
        print(f"ORCH-STDOUT-1: {len(violations)} recorded route(s) without a readable log"
              + (f" ({breakdown})" if violations else ""))
        return 1 if violations else 0
    else:
        print(USAGE)
    return 0


# ── [DAEMON-SINGLETON-1] one queue daemon: a daemon start beside a live daemon run is refused ─────────────────────────
# S7-CORE-88 Lane OR3 (weekly retro 12-11→12-18 §11 / §13 STATUS-TRUTH; L-856, absorbs L-844; RA-3: only adds a check).
# 12-18 09:2x a bare `python3 queue_daemon.py` started PID 3776195 beside the systemd unit's 2047909 and overwrote
# state/queue-state.json; "never run queue_daemon.py without a subcommand" (card §3 Queue mechanics) is text. At the
# PROCESS entry (`__main__` — a test calling main() is unaffected), a daemon start (no sub-command, or only
# --start-running) scans /proc for another live queue-daemon run — scripts/restart_daemon.py's scan_daemon_pids /
# is_daemon_cmdline, the one definition of the unit's shape and the hand-started one — and refuses, exit 1, naming the
# pid(s). A CLI call (status, enqueue, …) is never checked. restart_daemon.py stops the old pid (or runs `systemctl
# --user restart`) before it starts the new one, so its restarts are unaffected. A scan that cannot run is said on
# stderr and the start goes on (a daemon that cannot start is the worse failure). ORCH_DAEMON_SINGLETON=off skips it.
DAEMON_SINGLETON_VAR = "ORCH_DAEMON_SINGLETON"
DAEMON_START_ARGVS = ([], ["--start-running"])


def _restart_daemon():
    """scripts/restart_daemon.py, loaded from beside this file (never another checkout's)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_restart_daemon_singleton",
                                                  Path(__file__).resolve().parent / "scripts" / "restart_daemon.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _daemon_scan(proc: Path) -> list:
    return _restart_daemon().scan_daemon_pids(proc)


def singleton_refusal(argv: list, proc: Path = Path("/proc"), me: Optional[int] = None, scan=None,
                      warn=lambda s: print(s, file=sys.stderr)) -> Optional[str]:
    """[DAEMON-SINGLETON-1] the refusal line when `argv` starts a daemon while another daemon run is alive, else
    None. `scan(proc)` lists the live daemon-run pids (default: restart_daemon.scan_daemon_pids); `me` is excluded."""
    if list(argv) not in DAEMON_START_ARGVS:
        return None
    if os.environ.get(DAEMON_SINGLETON_VAR, "").strip().lower() == "off":
        warn(f"⚠ DAEMON-SINGLETON-1: {DAEMON_SINGLETON_VAR}=off — not checked for another daemon run")
        return None
    me = os.getpid() if me is None else me
    try:
        pids = sorted(int(p) for p in (scan or _daemon_scan)(proc) if int(p) != me)
    except Exception as e:   # the check never stops a start it cannot judge
        warn(f"⚠ DAEMON-SINGLETON-1: the daemon scan did not run ({type(e).__name__}: {e}) — starting anyway")
        return None
    if not pids:
        return None
    return (f"queue daemon NOT started — another queue-daemon run is alive: pid {', '.join(map(str, pids))} "
            f"(DAEMON-SINGLETON-1, L-856: one daemon only; a second one overwrites state/queue-state.json). Read it: "
            f"`python3 queue_daemon.py status --json`; replace it: `python3 scripts/restart_daemon.py --plan`, then "
            f"`python3 scripts/restart_daemon.py`. {DAEMON_SINGLETON_VAR}=off skips this check.")


if __name__ == "__main__":
    _refusal = singleton_refusal(sys.argv[1:])   # [DAEMON-SINGLETON-1]
    if _refusal:
        print("⛔ " + _refusal, file=sys.stderr)
        sys.exit(1)
    sys.exit(main(sys.argv[1:]))
