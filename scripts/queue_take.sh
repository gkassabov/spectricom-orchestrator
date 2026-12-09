# shellcheck shell=bash
# [APPLY-PAUSE-ACK-WAIT-1] (Kanban 1305; SESSION-BOOT rule -16 (a) pause-ACK wait, D-S7CORE76-16)
#
# The one way an owner / apply script takes the queue and gives it back (beside scripts/owner_flow.sh). Never call
# `queue_daemon.py pause` / `resume` from such a script: `pause` waits a fixed 15 s, and a daemon with a route live
# applies the pause only when that route returns (apply-g1.sh 12-08 08:12; dgseed.sh 12-07 12:59).
#
# Use (source it):
#   source ~/spectricom-orchestrator/scripts/queue_take.sh
#   qt_take apply-g1 || exit $?   # returns 0 only when paused AND no route live; on its own timeout it withdraws
#                                 # its pause request (none left pending) and returns 1; 2 = no running daemon
#   … the step that needs the queue still …
#   qt_release                    # resumes ONLY the pause qt_take took (exact paused_reason); 3 = refused
#
# Extra qt_take arguments go to `queue_take.py take` (--max-wait S, --poll S). One line per poll goes to stdout.

QT_PY="${QT_PY:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/queue_take.py}"
QT_TOKEN=""

qt_take() {
    # qt_take <name> [--max-wait S] [--poll S]
    local name="${1:-queue-take}"
    [ $# -gt 0 ] && shift
    QT_TOKEN="$(mktemp "${TMPDIR:-/tmp}/queue-take-${name//[^A-Za-z0-9_.-]/_}.XXXXXX")" || return 2
    python3 "$QT_PY" take --token "$QT_TOKEN" "$@"
}

qt_release() {
    # qt_release — refused (3) before qt_take, or before its pause is acknowledged
    if [ -z "$QT_TOKEN" ]; then
        echo "queue_take: RESUME REFUSED — qt_release before qt_take; nothing resumed" >&2
        return 3
    fi
    python3 "$QT_PY" release --token "$QT_TOKEN"
}
