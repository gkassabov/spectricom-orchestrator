#!/bin/bash
# filename: systemd/minig-gate-pause.sh
# [MINIG-GATE-PAUSE-1] authors the rest of backlog 1489 LOCAL-MODEL-GATE-HOLD-1 ("pause a running MiniG when a gate
# opens"; rule #14; L-688: MiniG listen_ingest + ollama gemma3 at ~376 % CPU beside routes 1215 / 1205 — 3.7 h of gate
# time). 1501's drop-in (minig-gate-hold.conf) holds a run that is about to START while a gate is open; a run already
# going when a gate opens kept its CPU beside the gate. One tick (minig-gate-pause.timer, every 60 s):
#   * asks the one gate reader through scripts/gate_hold.py check (exit 1 = a route or full gate is open);
#   * gate open ⇒ each unit named on the command line that is running (active / activating) is paused — SIGSTOP to its
#     processes through `systemctl --user kill` — and recorded in the state folder;
#   * gate not open, or gate_hold unreadable / off (fails OPEN) ⇒ every unit this script paused gets SIGCONT and its
#     record goes;
#   * a pause longer than MINIG_PAUSE_MAX_S (default 3600 s, under listen-ingest's 6 h start timeout) is lifted, said,
#     and not paused again until the gate closes.
# It pauses only the units it is named and resumes only what it paused itself. The ollama server is never signalled: a
# request already sent finishes. GATE_HOLD=off ⇒ gate_hold says clear ⇒ everything paused is resumed.
# SHIPPED, NOT INSTALLED (George's go — it touches the MiniG cron). Install / undo: see minig-gate-pause.timer.
# Usage: minig-gate-pause.sh UNIT [UNIT ...]     Exit: 0 (each line says what it did) · 2 usage.
# Env (tests and overrides): ORCH_ROOT, SYSTEMCTL, MINIG_PAUSE_STATE, MINIG_PAUSE_MAX_S, QUEUE_STATE.
set -u
ROOT="${ORCH_ROOT:-$HOME/spectricom-orchestrator}"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
STATE_DIR="${MINIG_PAUSE_STATE:-$ROOT/state/minig-gate-pause}"
MAX_S="${MINIG_PAUSE_MAX_S:-3600}"
say() { echo "minig-gate-pause: $*"; }
if [ $# -lt 1 ]; then
  say "usage: minig-gate-pause.sh UNIT [UNIT ...]"
  exit 2
fi
case "$MAX_S" in ''|*[!0-9]*) say "MINIG_PAUSE_MAX_S=$MAX_S is not a whole number — 3600 used"; MAX_S=3600;; esac
mkdir -p "$STATE_DIR"
now=$(date +%s)
if [ -n "${QUEUE_STATE:-}" ]; then
  python3 "$ROOT/scripts/gate_hold.py" check --unit MiniG --queue-state "$QUEUE_STATE" >/dev/null 2>&1
else
  python3 "$ROOT/scripts/gate_hold.py" check --unit MiniG >/dev/null 2>&1
fi
rc=$?

resume() {  # UNIT WHY
  if "$SYSTEMCTL" --user kill --signal=SIGCONT "$1" >/dev/null 2>&1; then
    say "$1 resumed — $2"
  else
    say "$1 not signalled (unit not running) — $2"
  fi
  rm -f "$STATE_DIR/$1"
}

if [ "$rc" -eq 1 ]; then
  for u in "$@"; do
    if [ -f "$STATE_DIR/$u" ]; then
      since=$(cat "$STATE_DIR/$u" 2>/dev/null)
      case "$since" in ''|*[!0-9]*) since=$now;; esac
      if [ $((now - since)) -ge "$MAX_S" ]; then
        resume "$u" "paused ${MAX_S}s or more (MINIG_PAUSE_MAX_S); lifted with the gate still open"
        : > "$STATE_DIR/$u.lifted"
      fi
      continue
    fi
    [ -e "$STATE_DIR/$u.lifted" ] && continue
    state=$("$SYSTEMCTL" --user is-active "$u" 2>/dev/null)
    case "$state" in
      active|activating)
        if "$SYSTEMCTL" --user kill --signal=SIGSTOP "$u" >/dev/null 2>&1; then
          echo "$now" > "$STATE_DIR/$u"
          say "$u paused — a route or full gate is open (MINIG-GATE-PAUSE-1, rule #14)"
        else
          say "$u not paused — systemctl could not signal it"
        fi
        ;;
    esac
  done
else
  [ "$rc" -eq 0 ] || say "gate_hold check exit $rc — not judged; anything paused is resumed (fails open)"
  for f in "$STATE_DIR"/*; do
    [ -e "$f" ] || continue
    b=$(basename "$f")
    case "$b" in
      *.lifted) rm -f "$f" ;;
      *) resume "$b" "gate over" ;;
    esac
  done
fi
exit 0
