# shellcheck shell=bash
# [OWNER-FLOW-STOP-ON-FAIL-1] (Kanban 1258; rule C-1 / L-698, ruled George 2026-12-07 09:51 ET, D-S7CORE75-05 E-2)
#
# One shared runner for owner-flow setup scripts (the run before an owner step, e.g. a T2 setup). S7-CORE-74's
# t2now.sh logged "READY for George T2" over an O-1 exit 1; this file makes the rule code, not care:
#   · a step that exits non-zero STOPS the flow at once: the line names the step and its exit code, and the
#     script exits with that code — later steps never run;
#   · READY is printed only by of_ready, and only when at least one step ran and every step passed.
#
# Use (source it; every step is one command — wrap a pipeline as `bash -c '…'`):
#   source ~/spectricom-orchestrator/scripts/owner_flow.sh
#   of_begin t2go ~/_eos/sNN/t2go.log [~/_eos/sNN/session-log.md]
#   of_step O-1-enable-bots npx tsx … scripts/enable-bots.ts
#   of_step O-4-mark grep -q "build mark: [1-9]" ~/_eos/sNN/t2go.log
#   of_ready "George T2 on :3004 at ${SHA:0:8}"
#
# Each step's own output goes to the flow log. Step results are also kept in a state file, so a step run in a
# subshell (where its `exit` cannot end the script) still blocks READY. Exit codes: a failed step's own code;
# 2 = misuse (no of_begin, no command); 3 = of_ready refused (no step ran, or a step failed).

OF_NAME=""
OF_LOG=""
OF_SESSION_LOG=""
OF_STATE=""

_of_now() { date "+%H:%M:%S"; }

_of_say() {
    # one line to stdout, the flow log and (when given) the session log
    local line="$1"
    echo "$line"
    [ -n "$OF_LOG" ] && echo "$(_of_now) $line" >> "$OF_LOG"
    [ -n "$OF_SESSION_LOG" ] && echo "- $(date "+%H:%M") $line" >> "$OF_SESSION_LOG"
    return 0
}

of_begin() {
    # of_begin <flow-name> <log-file> [session-log]
    if [ $# -lt 2 ] || [ -z "$1" ] || [ -z "$2" ]; then
        echo "owner_flow: usage: of_begin <flow-name> <log-file> [session-log]" >&2
        exit 2
    fi
    OF_NAME="$1"; OF_LOG="$2"; OF_SESSION_LOG="${3:-}"
    mkdir -p "$(dirname "$OF_LOG")" || exit 2
    OF_STATE="$(mktemp "${TMPDIR:-/tmp}/owner-flow-${OF_NAME//[^A-Za-z0-9_.-]/_}.XXXXXX")" || exit 2
    echo "$(_of_now) ${OF_NAME}: begin (owner_flow: stops on the first non-zero step; ready only if every step passed)" >> "$OF_LOG"
    return 0
}

of_step() {
    # of_step <step-name> <command> [args...] — runs the command; non-zero -> STOP, exit with its code
    if [ -z "$OF_STATE" ]; then
        echo "owner_flow: of_step before of_begin" >&2
        exit 2
    fi
    if [ $# -lt 2 ] || [ -z "$1" ]; then
        echo "fail ${1:-unnamed} 2" >> "$OF_STATE"
        _of_say "${OF_NAME} STOPPED at ${1:-unnamed} (exit 2: no command given) - not ready"
        exit 2
    fi
    local name="$1"; shift
    local rc=0
    "$@" >> "$OF_LOG" 2>&1 || rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "fail $name $rc" >> "$OF_STATE"
        _of_say "${OF_NAME} STOPPED at ${name} (exit ${rc}) - not ready (see ${OF_LOG})"
        exit "$rc"
    fi
    echo "pass $name 0" >> "$OF_STATE"
    echo "$(_of_now) ${name} ok" >> "$OF_LOG"
    return 0
}

of_ready() {
    # of_ready "<message>" — prints "READY: <message>" only when >= 1 step ran and none failed; else exit 3
    if [ -z "$OF_STATE" ] || [ ! -f "$OF_STATE" ]; then
        echo "owner_flow: of_ready before of_begin - not ready" >&2
        exit 3
    fi
    local passed failed first
    passed=$(grep -c '^pass ' "$OF_STATE" || true)
    failed=$(grep -c '^fail ' "$OF_STATE" || true)
    if [ "$failed" -gt 0 ]; then
        first=$(grep -m1 '^fail ' "$OF_STATE" | cut -d' ' -f2-)
        _of_say "${OF_NAME} not ready: a step failed (${first% *}, exit ${first##* })"
        exit 3
    fi
    if [ "$passed" -lt 1 ]; then
        _of_say "${OF_NAME} not ready: no step ran"
        exit 3
    fi
    _of_say "${OF_NAME} READY: $* (${passed} step(s), every one exit 0)"
    rm -f "$OF_STATE"
    return 0
}
