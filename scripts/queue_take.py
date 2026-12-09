#!/usr/bin/env python3
# filename: scripts/queue_take.py
"""[APPLY-PAUSE-ACK-WAIT-1] (Kanban 1305; SESSION-BOOT rule -16 (a) pause-ACK wait, D-S7CORE76-16) take the queue
for an owner / apply step, and give it back — the one way, shared (the shell half is scripts/queue_take.sh).

`queue_daemon.py pause` waits a fixed CONTROL_ACK_WAIT_S (15 s) for the daemon's ACK, and a daemon with a route live
applies a pause only when that route returns. 12-08 08:12 apply-g1.sh stopped "queue pause not acknowledged" after
15 s; its pending pause landed 08:18:57 and held the queue until 08:45. 12-07 12:59 dgseed.sh resumed at 12:59:15,
before the daemon applied its pending pause at 12:59:23.

  take     request the pause (unless the daemon is paused already — then the pause is not ours), then read
           queue-state.json (what `queue_daemon.py status --json` prints) every --poll s until the request is
           acknowledged, daemon_status is paused AND no route is live. The wait is bounded by the live route's
           remaining wall (current_batch.wall.seconds from started_at, + MARGIN_S), IDLE_WAIT_S with no route live,
           NO_WALL_WAIT_S for a live route with no wall — never a fixed 15 s. One line per poll. On its own timeout it
           WITHDRAWS its request (the control file's request, same id, becomes action `withdrawn`, which the daemon
           acknowledges and ignores), so no pause is left pending; a pause that landed in that same moment is resumed.
  release  resume ONLY the pause `take` took: refused (exit 3) before the ACK, with no token, or when the daemon is
           paused for another reason or by a later pause (paused_reason and paused_at must be the ones take saw);
           a pause that was not ours is left as it is. Resumes with `--reason <its exact paused_reason>`.

Exit: 0 taken / released; 1 timeout (request withdrawn) or resume not acknowledged; 2 no running daemon; 3 refused.
Never signals, restarts or edits the daemon; reads queue-state.json, writes only the control file (via queue_daemon's
request_control, and the withdraw) and the token file.
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ORCH_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ORCH_DIR))
import queue_daemon as qd  # noqa: E402

IDLE_WAIT_S = 120            # no route live: the daemon applies a request at its next poll
NO_WALL_WAIT_S = 3 * 3600    # a live route that records no wall
MARGIN_S = 120               # past the route's wall: its return, the daemon's save, its next poll
POLL_S = 5.0
EXIT_OK, EXIT_TIMEOUT, EXIT_NO_DAEMON, EXIT_REFUSED = 0, 1, 2, 3


def say(line: str) -> None:
    print("queue_take: " + line, flush=True)


def live_batch(st: dict):
    return (st.get("current_batch") or {}).get("file")


def bound_s(st: dict, now: datetime) -> float:
    """How long take waits: the live route's remaining wall + MARGIN_S; IDLE_WAIT_S with none live."""
    cb = st.get("current_batch") or {}
    if not cb.get("file"):
        return float(IDLE_WAIT_S)
    try:
        left = float((cb.get("wall") or {})["seconds"]) - (now - datetime.fromisoformat(cb["started_at"])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return float(NO_WALL_WAIT_S)
    return max(left, 0.0) + MARGIN_S


def _write_token(token: Path, tok: dict) -> None:
    tmp = token.with_name(token.name + ".tmp")
    tmp.write_text(json.dumps(tok, indent=2))
    os.replace(tmp, token)


def _read_token(token: Path) -> dict:
    try:
        tok = json.loads(token.read_text())
    except (OSError, ValueError):
        return {}
    return tok if isinstance(tok, dict) else {}


def _acked(st: dict, rid) -> bool:
    ack = st.get("control_ack")
    return rid is None or (isinstance(ack, int) and ack >= rid)


def withdraw(rid: int) -> bool:
    """Replace OUR pending request (same id, not yet acknowledged) with action `withdrawn`. True when withdrawn."""
    f = qd.control_file()
    req = qd._read_json(f)
    if req.get("id") != rid or req.get("action") != "pause" or _acked(qd.read_persisted_state(), rid):
        return False
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({**req, "action": "withdrawn", "withdrawn_at": datetime.now().isoformat(),
                               "withdrawn_by_pid": os.getpid()}, indent=2))
    os.replace(tmp, f)
    return True


def take(token: Path, max_wait_s=None, poll_s: float = POLL_S, clock=time.monotonic, sleep=time.sleep) -> int:
    st = qd.read_persisted_state()
    owned, rid = False, None
    if st.get("daemon_status") != "paused":
        rc, msg = qd.request_control("pause", wait_s=0, poll_s=0.01)
        if rc == EXIT_NO_DAEMON:
            say(msg)
            return EXIT_NO_DAEMON
        req = qd._read_json(qd.control_file())
        if req.get("action") == "pause" and req.get("requested_by_pid") == os.getpid():
            owned, rid = True, req.get("id")
    bound = float(max_wait_s) if max_wait_s is not None else bound_s(st, datetime.now())
    _write_token(token, {"state": "requested", "owned": owned, "rid": rid, "pid": os.getpid(),
                         "requested_at": datetime.now().isoformat()})
    say("pause %s; waiting up to %.0fs (%s) for paused + no route live" % (
        "requested (request %s)" % rid if owned else "not requested — the daemon is paused already, not by us",
        bound, "route %s live" % live_batch(st) if live_batch(st) else "no route live"))
    start = clock()
    while True:
        st = qd.read_persisted_state()
        waited = clock() - start
        say("poll status=%s current_batch=%s waited=%.0fs" % (st.get("daemon_status"), live_batch(st) or "-", waited))
        if _acked(st, rid) and st.get("daemon_status") == "paused" and not live_batch(st):
            _write_token(token, {"state": "taken", "owned": owned, "rid": rid, "pid": os.getpid(),
                                 "paused_reason": st.get("paused_reason"), "paused_at": st.get("paused_at")})
            say("TAKEN — paused (%s) and no route live after %.0fs%s" % (
                st.get("paused_reason"), waited, "" if owned else "; the pause is not ours and is left as it is"))
            return EXIT_OK
        if waited >= bound:
            break
        sleep(poll_s)
    if owned and withdraw(rid):
        say("TIMEOUT after %.0fs — pause request %s withdrawn; no pause left pending" % (bound, rid))
    elif owned:
        st = qd.read_persisted_state()
        if _acked(st, rid) and st.get("daemon_status") == "paused":
            rc, msg = qd.request_control("resume", reason=st.get("paused_reason"), wait_s=IDLE_WAIT_S)
            say("TIMEOUT after %.0fs — our pause landed as we gave up; resumed it (%s)" % (bound, msg))
        else:
            say("TIMEOUT after %.0fs — request %s already acknowledged; nothing pending" % (bound, rid))
    else:
        say("TIMEOUT after %.0fs — nothing of ours to withdraw" % bound)
    token.unlink(missing_ok=True)
    return EXIT_TIMEOUT


def release(token: Path, wait_s: float = IDLE_WAIT_S, poll_s: float = 0.5) -> int:
    tok = _read_token(token)
    if tok.get("state") != "taken":
        say("RESUME REFUSED — %s: a resume before the pause is acknowledged is refused; nothing resumed" % (
            "no take token at %s" % token if not tok else "the pause was requested, not acknowledged"))
        return EXIT_REFUSED
    if not tok.get("owned"):
        say("the pause (%s) was not ours — left as it is" % tok.get("paused_reason"))
        token.unlink(missing_ok=True)
        return EXIT_OK
    st = qd.read_persisted_state()
    if st.get("daemon_status") != "paused":
        say("daemon is %s — our pause was already lifted; nothing to resume" % st.get("daemon_status"))
        token.unlink(missing_ok=True)
        return EXIT_OK
    if (st.get("paused_reason"), st.get("paused_at")) != (tok.get("paused_reason"), tok.get("paused_at")):
        say("RESUME REFUSED — the daemon is paused for %s since %s, not our pause (%s since %s); left as it is" % (
            st.get("paused_reason"), st.get("paused_at"), tok.get("paused_reason"), tok.get("paused_at")))
        return EXIT_REFUSED
    rc, msg = qd.request_control("resume", reason=tok["paused_reason"], wait_s=wait_s, poll_s=poll_s)
    say("resume --reason %s → %s" % (tok["paused_reason"], msg))
    if rc == EXIT_OK:
        token.unlink(missing_ok=True)
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="queue_take.py", description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="verb", required=True)
    t = sp.add_parser("take")
    t.add_argument("--token", required=True)
    t.add_argument("--max-wait", type=float, default=None)
    t.add_argument("--poll", type=float, default=POLL_S)
    r = sp.add_parser("release")
    r.add_argument("--token", required=True)
    a = ap.parse_args(argv)
    if a.verb == "take":
        return take(Path(a.token), a.max_wait, a.poll)
    return release(Path(a.token))


if __name__ == "__main__":
    sys.exit(main())
