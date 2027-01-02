#!/usr/bin/env python3
# filename: owner_alert.py
"""[OWNER-STOP-ALERT-1] Every George-only pause reaches George at once, on its own (E-3 as code).

Why (retro 12-04 → 12-11 §6 (a), #6 (r), L-769; Roadmap v2-126 §4DD Inc 3; George 2026-12-11 retro "agree with
recom"; RA-3: only adds a check): on 12-10 a two-product-reds stop sat 3 h 49 m — the classifier rightly refused
Gemma's resume, and the ask went out in a batch of six. The 1412 push path (queue_daemon.notify_slack) reaches no one
on this laptop: no Slack webhook is configured. This module is the push that exists without a paid service or a new
account: one record per event in state/owner-alerts/ (Gemma's tick reads it: `owner_alert.py pending`, exit 1 while
one waits) and one Windows desktop toast (powershell.exe through WSL interop; the built-in toast API, no module).

  push(kind, text, key=None, orch_dir=None) -> str     one event = one record + one toast; never batched, never raises.
        The same `key` again is not pushed twice (one stop, one alert). Kinds: owner-stop (a pause only George lifts:
        two product reds, a SAFETY-tier red, executor-auth), refused-resume, executor-auth (the 1412 watch), refire-cap,
        gemma-step ([CAP-STALL-ALERT-1] a queue held by the consecutive cap: Gemma's step, so the record only — no
        desktop toast; Gemma's tick reads it with `pending`).

  python3 owner_alert.py pending [--full | --json]   Gemma's tick: the alerts not yet acknowledged; exit 1 when any, 0
                                                none. [ALERTS-SHORT-1] short by default: the newest SHORT_PER_KIND of each
                                                kind and how many older ones wait (2026-12-22: 1,997 alerts, 1,966 of them
                                                clock-step, printed 784,679 characters at every tick). --full = every one,
                                                as before; --json = every one, for a machine. OWNER_ALERT_SHORT=off = --full
  python3 owner_alert.py ack (ID … | --all) --by <who>   moves each into state/owner-alerts/acked/ (said; exit 0)
  python3 owner_alert.py test                   one test toast + record (George's go: it shows on his desktop)
  python3 owner_alert.py wait [--kinds K,K] [--timeout-min N] [--poll-s S]
                                                [QUEUE-FEED-WAKE-1] block until an alert of those kinds (any, when
                                                none named) is pending, print it, exit 1; none by --timeout-min: one
                                                line, exit 0. A live session runs it in the background: its exit is the
                                                wake (S7-CORE-88 Lane OR2; retro 12-11 → 12-18 fix 2, dream
                                                DR-2026-12-18-3).
Switches: OWNER_ALERT=off — nothing recorded or shown (said); OWNER_ALERT_TOAST=off — the record only;
OWNER_ALERT_DIR — where the records go (default <orch>/state/owner-alerts); OWNER_ALERT_POWERSHELL — the toast's
powershell.exe. Under pytest no real toast is shown (a test passes its own `toast`).
Exit: 0 done / none pending · 1 alerts pending · 2 usage.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

HERE = Path(__file__).resolve().parent
RULE = "OWNER-STOP-ALERT-1 (E-3, rule #6 (r))"
OFF_VAR, TOAST_VAR, DIR_VAR, PS_VAR = "OWNER_ALERT", "OWNER_ALERT_TOAST", "OWNER_ALERT_DIR", "OWNER_ALERT_POWERSHELL"
POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
TOAST_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
TOAST_TIMEOUT_S = 20
KINDS = {"owner-stop": "Spectricom: a stop only you can lift",
         "refused-resume": "Spectricom: a resume of your stop was refused",
         "executor-auth": "Spectricom: executor login failed",
         "refire-cap": "Spectricom: a third fire needs your go",
         "gemma-step": "Spectricom: queue held by the consecutive cap (Gemma's step)",
         "gate-new-kind": "Spectricom: a gate failed in a way the archive has not seen (Gemma's step)",
         "nightly-missed": "Spectricom: a nightly full gate window passed with no daemon running (Gemma's step)",
         "clock-step": "Spectricom: the wall clock stepped back (Gemma's step: a gate red then is environment)",
         "safety-parked": "Spectricom: a SAFETY route was parked, the queue keeps firing (Gemma's re-cut)",
         "safety-timeout": "Spectricom: a SAFETY build ran out of time and was set aside",
         "build-timeout": "Spectricom: a build ran out of time and was set aside (Gemma's step)",
         "queue-dry": "Spectricom: the queue is dry with authorable work on the Kanban (Gemma's step)",
         "finish-red": "Spectricom: a lane's finish stopped red and nothing re-ran it (Gemma's step)",
         "lane-silent": "Spectricom: an authoring lane has gone silent (Gemma's step)",
         "lane-gap": "Spectricom: the lane slot is empty with authorable work on the Kanban (Gemma's step)",
         "outage": "Spectricom: the queue was down",
         "route-died": "Spectricom: a route died with its process",
         "build-red": "Spectricom: a build ended red (Gemma's step)",
         "queue-empty": "Spectricom: the queue is empty after a red build and a cleared brief waits (Gemma's step)",
         "red-main-lifted": "Spectricom: main is green again, the queue runs",
         "test": "Spectricom: owner alert test"}
# [CAP-STALL-ALERT-1] kinds that are a Gemma step, not a George-only stop: recorded for Gemma's tick, never toasted on
# George's desktop (rule #6: the max-consecutive reset is Gemma's; only named-go items reach George).
# [GATE-FAILURE-FINGERPRINT-1] HX-2: a new gate failure kind is Gemma's to read (rule #17), recorded, not toasted.
# [NIGHTLY-MISSED-FLAG-1] a missed nightly window: the daemon catches it up itself; toasted since OUTAGE-PUSH-1 (below).
# [DAEMON-CLOCK-STEP-WATCH-1] a wall-clock step back: evidence for Gemma's read of a red, recorded, not toasted.
# [SAFETY-RED-PARK-1] QS-1: a SAFETY route parked on a red it caused — the queue keeps firing, the re-cut is Gemma's
# (RA-5); recorded for her tick, not toasted (status line 1 and qstat say it too).
# [ORCH-TIMEOUT-PARKS] S7-CORE-96 Lane TP: a parked SAFETY build that ran out of time (safety-timeout) is shown on the
# desktop; one of another tier (build-timeout) is recorded only.
# [QUEUE-FEED-WAKE-1] S7-CORE-88 Lane OR2: queue-dry (QUEUE-DRY-AUTHOR-ALERT-1) and finish-red (FINISH-RED-WAKE-1) are
# Gemma's to act on (rule #11) — recorded for her tick / `wait`, never toasted on George's desktop.
# [LANE-HEARTBEAT-1] S7-CORE-92: lane-silent / lane-gap (scripts/lane_heartbeat.py) — Gemma's to act on, record only.
# [OUTAGE-PUSH-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-3, George 2026-12-22 09:22 ET "yes", D-S7CORE92-15): on 12-22
# the queue was dead about 7 h and nobody was told, because nightly-missed was record only and no Gemma was running to
# read it. outage, nightly-missed and route-died are shown on the desktop; OUTAGE_PUSH=off makes nightly-missed record
# only again (the other two are then not pushed at all).
# [RED-ON-MAIN-LIFTS-1] (PL-1) red-main-lifted: a red-on-main pause lifted itself; shown on the desktop, as George asked.
OUTAGE_VAR = "OUTAGE_PUSH"
# [QUEUE-EMPTY-AFTER-RED-1] S7-CORE-102: build-red / queue-empty are the main session's to act on, record only.
RECORD_ONLY_KINDS = frozenset({"lane-silent", "lane-gap", "gemma-step", "gate-new-kind", "clock-step", "safety-parked",
                               "queue-dry", "finish-red", "build-timeout", "build-red", "queue-empty"})
WAIT_TIMEOUT_MIN, WAIT_POLL_S = 90.0, 30.0
RECORD_ONLY_TOAST = "record only (a Gemma step: no desktop toast)"
EXIT_OK, EXIT_PENDING, EXIT_USAGE = 0, 1, 2
TEXT_MAX = 2000
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")


def _off(var: str, env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(var, "")).split()).lower() == "off"


def record_only(kind: str) -> bool:
    return kind in RECORD_ONLY_KINDS or (kind == "nightly-missed" and _off(OUTAGE_VAR))


def alert_dir(orch_dir=None) -> Path:
    d = os.environ.get(DIR_VAR, "").strip()
    return Path(d) if d else Path(orch_dir or HERE) / "state" / "owner-alerts"


def _records(d: Path, acked: bool = True) -> list[dict]:
    out = []
    for sub in ([d, d / "acked"] if acked else [d]):
        for p in sorted(sub.glob("*.json")) if sub.is_dir() else []:
            try:
                r = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(r, dict):
                r["_path"] = str(p)
                out.append(r)
    return out


def _write(p: Path, rec: dict) -> None:
    tmp = p.with_name(p.name + ".%d.tmp" % os.getpid())
    tmp.write_text(json.dumps({k: v for k, v in rec.items() if not k.startswith("_")}, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    os.replace(tmp, p)


def ps_quote(s: str) -> str:
    """A PowerShell single-quoted literal: control characters become spaces, ' doubles."""
    return "'" + _CTRL.sub(" ", str(s)).replace("'", "''") + "'"


def toast_script(title: str, body: str) -> str:
    return ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = "
            "WindowsRuntime] > $null; "
            "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
            "[Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
            "$x = $t.GetElementsByTagName('text'); "
            "$x.Item(0).AppendChild($t.CreateTextNode(%s)) > $null; "
            "$x.Item(1).AppendChild($t.CreateTextNode(%s)) > $null; "
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier(%s).Show("
            "[Windows.UI.Notifications.ToastNotification]::new($t))"
            % (ps_quote(title[:80]), ps_quote(body[:400]), ps_quote(TOAST_APP_ID)))


def show_toast(title: str, body: str, runner: Optional[Callable] = None) -> str:
    """One Windows toast through powershell.exe -EncodedCommand (the text never meets a shell). What happened, in words."""
    if _off(TOAST_VAR):
        return "toast off (%s=off) — the record stands" % TOAST_VAR
    if runner is None and os.environ.get("PYTEST_CURRENT_TEST"):
        return "toast not shown (under pytest) — the record stands"
    exe = os.environ.get(PS_VAR, "").strip() or POWERSHELL
    if runner is None and not Path(exe).is_file():
        return "toast not shown (no %s) — the record stands" % exe
    enc = base64.b64encode(toast_script(title, body).encode("utf-16-le")).decode("ascii")
    try:
        r = (runner or subprocess.run)([exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                                       capture_output=True, text=True, timeout=TOAST_TIMEOUT_S,
                                       stdin=subprocess.DEVNULL)
    except Exception as e:                     # timeout, interop off, exec format error
        return "toast failed (%s) — the record stands" % (type(e).__name__ + (": %s" % e if str(e) else ""))[:200]
    if r.returncode == 0:
        return "desktop toast shown"
    err = " ".join(str(r.stderr or r.stdout or "").split())[:160]
    return "toast failed (rc %s: %s) — the record stands" % (r.returncode, err)


def push(kind: str, text: str, key: Optional[str] = None, orch_dir=None, toast: Optional[Callable] = None,
         now: Optional[datetime] = None) -> str:
    """One event: one record + one toast, alone (never batched with another). Never raises; returns what happened."""
    try:
        if _off(OFF_VAR):
            return "owner alert off (%s=off) — not pushed" % OFF_VAR
        d = alert_dir(orch_dir)
        key = key or "%s:%s" % (kind, text)
        for r in _records(d):
            if r.get("key") == key:
                return "owner alert already pushed for this (%s, %s)" % (r.get("id"), r.get("state"))
        at = now or datetime.now()
        d.mkdir(parents=True, exist_ok=True)
        stem = "%s-%s" % (at.strftime("%Y%m%dT%H%M%S"), re.sub(r"[^a-z0-9-]", "-", kind.lower()))
        n, p = 1, d / (stem + ".json")
        while p.exists() or (d / "acked" / p.name).exists():
            n += 1
            p = d / ("%s-%d.json" % (stem, n))
        rec = {"id": p.stem, "kind": kind, "title": KINDS.get(kind, "Spectricom: owner alert"),
               "text": str(text)[:TEXT_MAX], "key": key, "at": at.isoformat(timespec="seconds"), "pid": os.getpid(),
               "state": "pending", "toast": None, "rule": RULE}
        _write(p, rec)
        rec["toast"] = (RECORD_ONLY_TOAST if record_only(kind)
                        else (toast or show_toast)(rec["title"], rec["text"]))
        _write(p, rec)
        return "owner alert %s (%s) — %s" % (rec["id"], p.parent, rec["toast"])
    except Exception as e:                     # never takes a caller down
        return "owner alert failed (%s)" % e


def pending(orch_dir=None) -> list[dict]:
    return [r for r in _records(alert_dir(orch_dir), acked=False) if r.get("state") == "pending"]


SHORT_VAR, SHORT_PER_KIND, SHORT_TEXT = "OWNER_ALERT_SHORT", 3, 300        # [ALERTS-SHORT-1]


def short_lines(rs: list) -> list:
    """[ALERTS-SHORT-1] the kinds George is shown first, then the record-only ones; each kind's newest alerts with
    their ids, and one line counting its older ones. Every kind that waits is named."""
    kinds: dict = {}
    for r in sorted(rs, key=lambda r: str(r.get("at") or ""), reverse=True):
        kinds.setdefault(str(r.get("kind")), []).append(r)
    out = []
    for kind in sorted(kinds, key=lambda k: (record_only(k), k)):
        for r in kinds[kind][:SHORT_PER_KIND]:
            text = " ".join(str(r.get("text") or "").split())
            out.append("🚨 %s %s — %s%s" % (r.get("id"), kind, text[:SHORT_TEXT], "…" if len(text) > SHORT_TEXT else ""))
        older = kinds[kind][SHORT_PER_KIND:]
        if older:
            out.append("   … and %d older %s alert(s) since %s: `owner_alert.py pending --full`"
                       % (len(older), kind, str(older[-1].get("at"))[:16]))
    return out


def ack(ids: list, by: str, orch_dir=None, all_: bool = False, now: Optional[datetime] = None) -> list[str]:
    d, out = alert_dir(orch_dir), []
    for r in pending(orch_dir):
        if all_ or r.get("id") in ids:
            r.update(state="acked", acked_by=by, acked_at=(now or datetime.now()).isoformat(timespec="seconds"))
            (d / "acked").mkdir(parents=True, exist_ok=True)
            src = Path(r["_path"])
            _write(d / "acked" / src.name, r)
            src.unlink(missing_ok=True)
            out.append("acked %s (%s) by %s" % (r["id"], r.get("kind"), by))
    return out


def wait(kinds: Optional[set] = None, timeout_min: float = WAIT_TIMEOUT_MIN, poll_s: float = WAIT_POLL_S,
         orch_dir=None, sleep: Callable = None, clock: Callable = None) -> list[dict]:
    """[QUEUE-FEED-WAKE-1] the pending alerts of `kinds` (every kind when None) as soon as there are any; [] when none
    came within timeout_min. Read-only (it acks nothing)."""
    import time as _time
    sleep, clock = sleep or _time.sleep, clock or _time.monotonic
    end = clock() + max(0.0, float(timeout_min)) * 60
    while True:
        rs = [r for r in pending(orch_dir) if not kinds or r.get("kind") in kinds]
        if rs:
            return rs
        if clock() >= end:
            return []
        sleep(max(0.01, min(float(poll_s), end - clock())))


def main(argv: Optional[list] = None, orch_dir=None, sleep: Callable = None, clock: Callable = None) -> int:
    ap = argparse.ArgumentParser(prog="owner_alert.py", description="George-only stops, pushed at once, alone")
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("pending")
    p1.add_argument("--json", action="store_true")
    p1.add_argument("--full", action="store_true", help="every alert, uncut")
    p2 = sub.add_parser("ack")
    p2.add_argument("ids", nargs="*")
    p2.add_argument("--all", action="store_true")
    p2.add_argument("--by", required=True)
    sub.add_parser("test")
    p3 = sub.add_parser("wait")                                          # [QUEUE-FEED-WAKE-1]
    p3.add_argument("--kinds", default="")
    p3.add_argument("--timeout-min", type=float, default=WAIT_TIMEOUT_MIN)
    p3.add_argument("--poll-s", type=float, default=WAIT_POLL_S)
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    if a.cmd == "pending":
        rs = pending(orch_dir)
        if a.json:
            print(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in rs], indent=2,
                             ensure_ascii=False))
        else:
            for line in (["🚨 %s %s — %s [%s]" % (r.get("id"), r.get("kind"), r.get("text"), r.get("toast")) for r in rs]
                         if a.full or _off(SHORT_VAR) else short_lines(rs)):
                print(line)
            print("%d owner alert(s) pending in %s" % (len(rs), alert_dir(orch_dir)))
        return EXIT_PENDING if rs else EXIT_OK
    if a.cmd == "ack":
        if not a.ids and not a.all:
            print("ack: name an alert id or --all")
            return EXIT_USAGE
        lines = ack(a.ids, a.by, orch_dir, all_=a.all)
        print("\n".join(lines) if lines else "nothing pending matched — nothing acked")
        return EXIT_OK
    if a.cmd == "wait":                                                  # [QUEUE-FEED-WAKE-1]
        kinds = {k.strip() for k in a.kinds.split(",") if k.strip()}
        unknown = sorted(k for k in kinds if k not in KINDS)
        if unknown or a.timeout_min < 0 or a.poll_s <= 0:
            print("wait: unknown kind(s) %s (known: %s)" % (", ".join(unknown), ", ".join(sorted(KINDS)))
                  if unknown else "wait: --timeout-min must be >= 0 and --poll-s > 0")
            return EXIT_USAGE
        rs = wait(kinds or None, a.timeout_min, a.poll_s, orch_dir, sleep=sleep, clock=clock)
        for r in rs:
            print("🚨 %s %s — %s [%s]" % (r.get("id"), r.get("kind"), r.get("text"), r.get("toast")))
        print("%d owner alert(s) pending%s in %s" % (len(rs), " of %s" % ",".join(sorted(kinds)) if kinds else "",
                                                    alert_dir(orch_dir))
              if rs else "no owner alert%s pending within %g min — nothing to wake for"
              % (" of %s" % ",".join(sorted(kinds)) if kinds else "", a.timeout_min))
        return EXIT_PENDING if rs else EXIT_OK
    if a.cmd == "test":
        print(push("test", "Owner alert test from %s — if you read this, George-only stops reach your desktop."
                   % HERE, key="test:%s" % datetime.now().isoformat(), orch_dir=orch_dir))
        return EXIT_OK
    ap.print_usage()
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
