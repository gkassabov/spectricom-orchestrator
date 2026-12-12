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
#
# [OWNER-FLOW-CRED-SHRED-1] (D-S7CORE75-03 credential delete-after-use, ruled George 2026-12-07 09:51 ET, beside #18;
# LESSONS L-715: a credential file George typed for one sign-in stayed on disk after its step.) A step that uses an
# owner credential file names it first:
#   of_cred ~/_eos/sNN/owner.cred           # must be a regular file; nothing is read or printed from it
#   of_step O-1-sign-in npx tsx … --cred ~/_eos/sNN/owner.cred
# The NEXT of_step shreds every named credential file right after its command returns — pass or fail, before the
# STOP — and logs "credential <name> shredded after <step> (pass|fail)" (the file name only, never its content).
# A credential still on disk when the script exits (no step ran, an early exit) is shredded by an EXIT trap;
# of_ready refuses (exit 3) while one is still waiting for its step. Exit 4 = a credential file could not be removed.
#
# [REAL-CLINICIAN-GUARD-1] (backlog 1496; rule #22, LESSONS L-755; weekly retro 12-04→12-11 §13 GUARDS-CLOSE, George
# 2026-12-11 "agree with recom", RA-3: only adds a check.) An owner-flow step never acts as a real clinician account:
# a step whose command line or environment names one of OF_REAL_CLINICIANS stops the flow BEFORE it runs, with
# exit 5 and the id named; later steps never run and READY is never printed. The list is
# scripts/real_clinician_guard.py REAL_CLINICIAN_IDS (a test holds the two equal); no off switch.

OF_NAME=""
OF_LOG=""
OF_SESSION_LOG=""
OF_STATE=""
OF_CREDS=()
OF_REAL_CLINICIANS=(824403cc ab0def82)   # [REAL-CLINICIAN-GUARD-1] = real_clinician_guard.py REAL_CLINICIAN_IDS

_of_now() { date "+%H:%M:%S"; }

_of_say() {
    # one line to stdout, the flow log and (when given) the session log
    local line="$1"
    echo "$line"
    [ -n "$OF_LOG" ] && echo "$(_of_now) $line" >> "$OF_LOG"
    [ -n "$OF_SESSION_LOG" ] && echo "- $(date "+%H:%M") $line" >> "$OF_SESSION_LOG"
    return 0
}

_of_shred_one() {
    # _of_shred_one <path> — remove one credential file; shred(1) when present, else zero-fill then rm. 0 = gone.
    local f="$1"
    [ -e "$f" ] || return 0
    if command -v shred >/dev/null 2>&1; then
        shred -u -z -n 1 -- "$f" 2>/dev/null
    else
        local size
        size=$(wc -c < "$f" 2>/dev/null || echo 0)
        dd if=/dev/zero of="$f" bs=1 count="$size" conv=notrunc 2>/dev/null
        rm -f -- "$f"
    fi
    [ ! -e "$f" ]
}

_of_shred_creds() {
    # _of_shred_creds <why> — shred every named credential; 0 when all are gone, 4 when one stays on disk
    local why="$1" f rc=0
    for f in "${OF_CREDS[@]}"; do
        if _of_shred_one "$f"; then
            _of_say "credential $(basename -- "$f") shredded ${why}"
        else
            _of_say "credential $(basename -- "$f") NOT removed ${why} - remove it by hand now (exit 4)"
            rc=4
        fi
    done
    OF_CREDS=()
    return "$rc"
}

_of_cred_exit() {
    # EXIT trap: a credential still waiting for its step is shredded however the script ends
    local rc=$?
    if [ "${#OF_CREDS[@]}" -gt 0 ]; then
        _of_shred_creds "at exit (its step never ran)" || [ "$rc" -ne 0 ] || rc=4
    fi
    exit "$rc"
}

_of_real_clinician() {
    # _of_real_clinician <command> [args...] — prints "<id> (in …)" for the first real clinician id named; else nothing
    local id a envtext
    envtext="$(env)"
    for id in "${OF_REAL_CLINICIANS[@]}"; do
        for a in "$@"; do
            case "${a,,}" in *"$id"*) echo "$id (in the step's command)"; return 0 ;; esac
        done
        case "${envtext,,}" in *"$id"*) echo "$id (in the environment)"; return 0 ;; esac
    done
    return 0
}

of_cred() {
    # of_cred <path> [<path>...] — the next of_step uses these credential files; they are shredded right after it
    if [ -z "$OF_STATE" ]; then
        echo "owner_flow: of_cred before of_begin" >&2
        exit 2
    fi
    if [ $# -lt 1 ]; then
        _of_say "${OF_NAME} STOPPED at of_cred (exit 2: no credential file named) - not ready"
        exit 2
    fi
    local f
    for f in "$@"; do
        if [ ! -f "$f" ] || [ -L "$f" ]; then
            _of_say "${OF_NAME} STOPPED at of_cred (exit 2: $(basename -- "$f") is not a regular file) - not ready"
            exit 2
        fi
        OF_CREDS+=("$f")
    done
    trap _of_cred_exit EXIT
    echo "$(_of_now) credential(s) named for the next step: ${#OF_CREDS[@]}" >> "$OF_LOG"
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
    local rc=0 real
    real="$(_of_real_clinician "$@")"   # [REAL-CLINICIAN-GUARD-1] before the step runs; its credential is shredded at exit
    if [ -n "$real" ]; then
        echo "fail $name 5" >> "$OF_STATE"
        _of_say "${OF_NAME} STOPPED at ${name} (exit 5: names real clinician account ${real} - REAL-CLINICIAN-GUARD, rule #22; never run) - not ready"
        exit 5
    fi
    "$@" >> "$OF_LOG" 2>&1 || rc=$?
    if [ "${#OF_CREDS[@]}" -gt 0 ]; then   # [OWNER-FLOW-CRED-SHRED-1] pass or fail, before the verdict
        local how="pass"; [ "$rc" -ne 0 ] && how="fail"
        if ! _of_shred_creds "after ${name} (${how})"; then
            echo "fail $name 4" >> "$OF_STATE"
            _of_say "${OF_NAME} STOPPED at ${name} (exit 4: credential not removed) - not ready"
            exit 4
        fi
    fi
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
    if [ "${#OF_CREDS[@]}" -gt 0 ]; then   # [OWNER-FLOW-CRED-SHRED-1] a named credential no step used
        _of_say "${OF_NAME} not ready: a credential file was named but no step used it"
        exit 3   # the EXIT trap shreds it
    fi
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
