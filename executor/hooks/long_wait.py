#!/usr/bin/env python3
# filename: executor/hooks/long_wait.py
"""[ORCH-ROUTE-TIME-1] T-4 (Kanban 698, D-S7CORE54-03): the executor's long-wait guard — a PreToolUse hook, matcher
"Bash", the third entry in every executor/settings/<repo>.json after the npm guard.

Route 604-682 slept 41.9 min waiting for a clock (`sleep $s` to just past midnight). A route never waits for a clock:
at a command position this refuses `sleep` whose operands add up to 300 s or more (s/m/h/d suffixes and decimals
read as GNU sleep reads them; `inf` / `infinity` refused), and `sleep` with any operand that is not a literal
(`$…`, `$(…)`, `` `…` ``) — its length is not known until it runs. An operand that is not a duration is refused too
(it cannot be shown to be short). `timeout N <cmd>` is not a wait; the command it runs is judged.

One shell parser decides what is a command: npm_frozen.py's, imported from this file's own directory (the real file
behind a symlink) — heredoc bodies, quoted strings and commit messages are data; `bash -c '…'`, `eval '…'`, a script
fed to a shell and a body fed to a shell are judged, to npm_frozen.MAX_DEPTH. Text the parser cannot read is scanned
at its command positions only.

Exit 2 + one `🛡 long wait:` stderr line = the CLI blocks the call and shows the line to the model. Exit 0, silent =
no objection. Fails closed: unreadable input, a missing parser or any crash denies. TONI_LONG_WAIT=off (any case) in
the hook's environment allows everything.

[PATTERN-KILL-DENY-1] (L-563, rule #27) The same walk refuses a pattern kill: `pkill` / `killall`, or one call that both
finds PIDs by name (`pgrep` / `pidof`) and runs `kill` — one `🛡 pattern kill:` line. `kill <pid>` stays allowed.
TONI_PATTERN_KILL=off turns that half off; TONI_LONG_WAIT=off turns the whole hook off, as before.

[LANE-GREP-HOOK-1] (Kanban 1380; retro S7-CORE-77 P7; SESSION-BOOT rule -19 (d), L-753 / L-728) The same walk
refuses a read-only search over the whole workspace: a recursive grep / rg (heavy_leg's _grep_paths reading, the one
owner since 1311) or a `find` whose searched path — none = the working directory — is $HOME, ~/_eos or `/`. A
subdirectory or a file is allowed, and so is a repo root (`grep -rn x .` in the route's tree is a normal executor
read; heavy_leg refuses it in its legs only). One `🛡 wide grep:` line, and one NDJSON line with source "wide-grep"
appended to <state dir>/logs/opx/denials.ndjson (best effort, as kill_switch.sh does; scripts/opx5.py counts them in
OPX-5 cell 4). TONI_WIDE_GREP=off turns this half off. If heavy_leg cannot be loaded, a grep is denied (fails
closed) and every other command is judged as before.

[SECRET-READ-GUARD-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-2; George 2026-12-16 09:42 ET "agree with the rest of
the recs"; RA-3): 12-15 15:3x a redaction slip printed the dev-admin password line of .medplum-admin-credentials.local
into a chat transcript. The same walk refuses a shell read — cat, grep / egrep / fgrep / rg, sed (not -i), head, tail,
less, more — whose FILE operand's name matches `.env*`, `*credentials*` or `*.secret*`, unless the call pipes into the
masker (`| bash …/scripts/mask_secrets.sh`). grep / rg / sed's first operand is their pattern / script, not a file
(unless -e / -f gave it). One `🛡 secret read: refused raw read of <file>` line and one NDJSON line, source
"secret-read", in the denial log. Also for an agent's desktop-commander tools when this file is wired as their hook:
`*start_process` / `*interact_with_process` (the command, this half only) and `*read_file` / `*read_multiple_files`
(the path). TONI_SECRET_READ=off turns this half off. Residual: a recursive grep over a folder holding such a file,
and an interpreter reading it (`python3 -c open(…)`), are not caught.

Reads only stdin, its env and a script file passed to a shell (npm_frozen's reader); writes only the wide-grep denial
line. Standard library only. Residual (said in the brief): a loop of short literal sleeps, or a sleep inside another interpreter
(`python3 -c "time.sleep(…)"`), is not caught.
"""

import json
import os
import re
import sys

OFF_VAR = "TONI_LONG_WAIT"
LIMIT_S = 300.0
CMD_CHARS = 120
_TAIL = " — a route never waits for a clock; use fake timers or say so in the handback"
MSG_WAIT = "🛡 long wait: %s" + _TAIL
MSG_INPUT = ("🛡 long wait: the hook could not read its input — the Bash call is denied (fails closed). Stop and say "
             "so in the handback.")
MSG_CRASH = ("🛡 long wait: the hook failed (%s) — the Bash call is denied (fails closed). Stop and say so in the "
             "handback.")
# [PATTERN-KILL-DENY-1] (L-563, rule #27): a process is stopped by the PID / PGID recorded when it started, never by a
# name or pattern match — `pkill -f` / `pgrep -f … | xargs kill` matched a lane's own shell and took its runner with it.
# Refused: `pkill` / `killall` at a command position, and one Bash call that both finds PIDs by name (`pgrep` / `pidof`)
# and runs `kill` (a pipe into `xargs kill`, `kill $(pgrep …)`, a loop). `kill <pid>` / `kill -- -<pgid>` stay allowed;
# `pgrep` alone (to look) stays allowed. TONI_PATTERN_KILL=off (any case) turns this half off.
KILL_OFF_VAR = "TONI_PATTERN_KILL"
PATTERN_KILLERS = ("pkill", "killall")
PID_FINDERS = ("pgrep", "pidof")
MSG_KILL = ("🛡 pattern kill: %s — stop a process by the PID / PGID you recorded when it started (rule #27, L-563), "
            "never by a name or pattern; run `pgrep` alone to look, then `kill <pid>` in its own call")
# [LANE-GREP-HOOK-1] (1380) rule -19 (d): no read-only search over $HOME, ~/_eos or `/`.
GREP_OFF_VAR = "TONI_WIDE_GREP"
GREPS = ("grep", "egrep", "fgrep", "rg")
FINDS = ("find",)
MSG_GREP = ("🛡 wide grep: `%s` searches %s — rule -19 (d): search a named subdirectory or file, never ~/_eos, $HOME "
            "or / (inside the repo: `git grep` or a path under it)")
MSG_GREP_READER = ("🛡 wide grep: heavy_leg's grep reader could not be loaded (%s) — the grep is denied (fails closed). "
                   "Stop and say so in the handback.")
DENIAL_SOURCE = "wide-grep"
# [SECRET-READ-GUARD-1] DR-2026-12-16-2: no raw read of a credential file; read it through the masker.
SECRET_OFF_VAR = "TONI_SECRET_READ"
SECRET_READERS = ("cat", "grep", "egrep", "fgrep", "rg", "sed", "head", "tail", "less", "more")
_SECRET_NAME = re.compile(r"^\.env|credentials|\.secret", re.IGNORECASE)
_MASKED = re.compile(r"\|\s*(?:(?:bash|sh)\s+)?[^\s|;&]*mask_secrets\.sh\b")
_SECRET_VALUE_OPTS = {"grep": ("-A", "-B", "-C", "-m", "--max-count", "-d", "-D"), "egrep": ("-A", "-B", "-C", "-m"),
                      "fgrep": ("-A", "-B", "-C", "-m"), "rg": ("-A", "-B", "-C", "-m", "-g", "-t", "-T", "--glob"),
                      "head": ("-n", "-c"), "tail": ("-n", "-c", "--pid", "-s")}
_PATTERN_OPTS = ("-e", "-f", "--regexp", "--file", "--expression")
MSG_SECRET = ("🛡 secret read: refused raw read of %s — a credential file is never printed raw: pipe it through the "
              "masker (`… | bash ~/spectricom-orchestrator/scripts/mask_secrets.sh`); a slip is told to George at once "
              "and the credential rotated")
SECRET_SOURCE = "secret-read"
_SECRET = {"on": True, "only": False}
_GREP = {"on": True, "home": None}
_FIND_VALUE_OPTS = ("-D",)
_FIND_STOP = ("(", ")", "!", ",")
_DURATION = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?([smhd]?)")
_UNIT_S = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
_SLEEP_OPTS = ("--help", "--version")


def _parser():
    here = os.path.dirname(os.path.realpath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import npm_frozen   # noqa: E402  the one shell parser (split_commands and the command walk)
    return npm_frozen


def _short(words) -> str:
    s = " ".join(" ".join(words).split()) if not isinstance(words, str) else " ".join(words.split())
    return s if len(s) <= CMD_CHARS else s[:CMD_CHARS - 1] + "…"


def sleep_seconds(args: list):
    """The seconds a `sleep <args>` waits, or None when that cannot be known (a non-literal or non-duration operand,
    or infinity)."""
    total = 0.0
    for a in args:
        if a in _SLEEP_OPTS or a == "--":
            continue
        if "$" in a or "`" in a or "…" in a:
            return None
        if a.lower() in ("inf", "infinity"):
            return None
        m = _DURATION.fullmatch(a)
        if not m:
            return None
        try:
            v = float(a[:-1] if m.group(1) else a) * _UNIT_S[m.group(1)]
        except (ValueError, OverflowError):
            return None
        if v != v or v == float("inf"):
            return None
        total += v
    return total


def _grep_paths_reader():
    """heavy_leg._grep_paths (scripts/heavy_leg.py beside this checkout's executor/hooks), the one reader of what a
    recursive grep / rg searches."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    scripts = os.path.join(root, "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import heavy_leg   # noqa: E402
    return heavy_leg._grep_paths


def find_paths(words: list) -> list:
    """The start paths of a `find` (none = the working directory): the words after its -H/-L/-P/-D/-O options and
    before the first expression word."""
    out, i = [], 1
    while i < len(words) and words[i] in ("-H", "-L", "-P") or (i < len(words) and words[i][:2] == "-O"):
        i += 1
    while i < len(words) and words[i] in _FIND_VALUE_OPTS:
        i += 2
    while i < len(words) and not words[i].startswith("-") and words[i] not in _FIND_STOP:
        out.append(words[i])
        i += 1
    return out


def _where(raw: str, d):
    """RAW as an absolute real path (~ and $HOME read), or None when it cannot be known (another variable, a
    substitution, or a relative path with no known directory)."""
    home = _GREP["home"]
    if raw == "~" or raw.startswith("~/"):
        raw = home + raw[1:]
    raw = raw.replace("${HOME}", home).replace("$HOME", home)
    if "$" in raw or "`" in raw or raw.startswith("~"):
        return None
    if not os.path.isabs(raw):
        if not d:
            return None
        raw = os.path.join(d, raw)
    return os.path.realpath(raw)


def wide_search(words: list, d):
    """[LANE-GREP-HOOK-1] The refusal line when WORDS (a grep / rg / find from its command word on) searches $HOME,
    ~/_eos or `/`, else None."""
    if not _GREP["on"] or not _GREP["home"] or not words:
        return None
    name = os.path.basename(words[0])
    if name in FINDS:
        paths = find_paths(words)
    elif name in GREPS:
        try:
            paths = _grep_paths_reader()(list(words))
        except Exception as e:                       # the reader is gone or broken: a grep fails closed
            return MSG_GREP_READER % type(e).__name__
        if paths is None:
            return None
    else:
        return None
    home = os.path.realpath(_GREP["home"])
    wide = {home, os.path.realpath(os.path.join(home, "_eos")), "/"}
    for raw in paths or ["."]:
        p = _where(raw, d)
        if p is not None and p in wide:
            return MSG_GREP % (_short(words), p)
    return None


def secret_files(words: list) -> list:
    """[SECRET-READ-GUARD-1] the file operands of a reader command (words from its command word on) whose name matches
    .env* / *credentials* / *.secret*."""
    name, args = os.path.basename(words[0]), list(words[1:])
    if name == "sed" and any(a == "-i" or a.startswith("-i") or a.startswith("--in-place") for a in args):
        return []                                   # an in-place edit prints nothing
    has_pattern = name not in ("grep", "egrep", "fgrep", "rg", "sed")
    files, opts, i = [], True, 0
    while i < len(args):
        a = args[i]
        if opts and a == "--":
            opts, i = False, i + 1
            continue
        if opts and a.startswith("-") and a != "-":
            if a in _PATTERN_OPTS:
                has_pattern, i = True, i + 2
                continue
            if a.split("=", 1)[0] in _PATTERN_OPTS and "=" in a:
                has_pattern = True
            elif a in _SECRET_VALUE_OPTS.get(name, ()):
                i += 2
                continue
            i += 1
            continue
        if not has_pattern:
            has_pattern, i = True, i + 1
            continue
        files.append(a)
        i += 1
    return [f for f in files if _SECRET_NAME.search(os.path.basename(f.rstrip("/")))]


def secret_read(words: list):
    """[SECRET-READ-GUARD-1] the refusal line for a raw read of a credential file, else None."""
    if not _SECRET["on"] or not words or os.path.basename(words[0]) not in SECRET_READERS:
        return None
    hits = secret_files(words)
    return MSG_SECRET % ", ".join(hits) if hits else None


def judge_words(nf, words: list, d, depth: int):
    k, words = nf.command_index(list(words))
    if k is None:
        return None, d
    name, args = os.path.basename(words[k]), words[k + 1:]
    if name in ("cd", "pushd"):   # [LANE-GREP-HOOK-1] `cd ~/…` followed to this env's HOME (npm_frozen's rule, 979)
        return None, nf._cd(d, args, {"HOME": _GREP["home"] or ""})
    if name == "popd":
        return None, None
    if name in SECRET_READERS:                   # [SECRET-READ-GUARD-1]
        m = secret_read(words[k:])
        if m:
            return m, d
    if _SECRET["only"] and name not in ("eval",) and name not in nf.SHELLS and name not in nf.SOURCES:
        return None, d
    if name in GREPS or name in FINDS:
        return wide_search(words[k:], d), d
    if name == "sleep":
        secs = sleep_seconds(args)
        return (MSG_WAIT % _short(words[k:]) if secs is None or secs >= LIMIT_S else None), d
    if name == "eval":
        return judge_text(nf, " ".join(args), d, depth + 1), d
    if name in nf.SHELLS or name in nf.SOURCES:   # npm_frozen.judge_simple's shell walk, verbatim in shape
        i, has_c = 0, False
        while name in nf.SHELLS and i < len(args) and args[i][:1] in "-+" and args[i] not in ("-", "--"):
            if args[i] in nf._SHELL_VALUE_OPTS:
                i += 2
                continue
            if not args[i].startswith("--") and "c" in args[i][1:]:
                has_c = True
            i += 1
        if i < len(args) and args[i] == "--":
            i += 1
        if i < len(args):
            if has_c:
                return judge_text(nf, args[i], d, depth + 1), d
            script = nf._read_script(d, args[i])
            if script is not None:
                return judge_text(nf, script, d, depth + 1), d
    return None, d


_KILL_ON = [True]


def _command_words(nf, items: list, depth: int) -> list:
    """Every simple command's words from its command word on, through Sub groups and Text the shell runs."""
    out = []
    for it in items:
        if isinstance(it, nf.Sub):
            out += _command_words(nf, it, depth)
        elif isinstance(it, nf.Text):
            if depth < nf.MAX_DEPTH:
                try:
                    out += _command_words(nf, nf.split_commands(str(it)), depth + 1)
                except nf.Unreadable:
                    out += [w for w in _fallback_words(nf, str(it))]
        else:
            k, words = nf.command_index(list(it))
            if k is not None:
                out.append(words[k:])
    return out


def _fallback_words(nf, text: str) -> list:
    out = []
    for seg in nf._CMD_POS.split(nf._drop_bodies_roughly(text)):
        words = [w.strip("\"'\\") for w in seg.split()]
        k, words = nf.command_index(words)
        if k is not None:
            out.append(words[k:])
    return out


def pattern_kill(cmds: list):
    """[PATTERN-KILL-DENY-1] The refusal line for a pattern kill among these simple commands, else None."""
    if not _KILL_ON[0]:
        return None
    named = [(os.path.basename(w[0]), w) for w in cmds if w]
    for name, w in named:
        if name in PATTERN_KILLERS:
            return MSG_KILL % _short(w)
    finders = [w for name, w in named if name in PID_FINDERS]
    kills = [w for name, w in named if name == "kill"]
    if finders and kills:
        return MSG_KILL % _short(finders[0] + ["…"] + kills[0])
    return None


def judge(nf, items: list, d, depth: int):
    for it in items:
        if isinstance(it, nf.Sub):
            m = judge(nf, it, d, depth)
        elif isinstance(it, nf.Text):
            m = judge_text(nf, str(it), d, depth + 1)
        else:
            m, d = judge_words(nf, it, d, depth)
        if m:
            return m
    return None


def fallback(nf, text: str):
    """Text the parser cannot read: `sleep` at a command position (npm_frozen's positions) is judged on its words;
    so is a pattern kill (PATTERN-KILL-DENY-1)."""
    m = pattern_kill(_fallback_words(nf, text))
    if m:
        return m
    for w in _fallback_words(nf, text):            # [SECRET-READ-GUARD-1]
        m = secret_read(w)
        if m:
            return m
    if _SECRET["only"]:
        return None
    for w in _fallback_words(nf, text):            # [LANE-GREP-HOOK-1] absolute, ~ and $HOME paths only
        m = wide_search(w, None)
        if m:
            return m
    for seg in nf._CMD_POS.split(nf._drop_bodies_roughly(text)):
        words = [w.strip("\"'\\") for w in seg.split()]
        k, words = nf.command_index(words)
        if k is not None and os.path.basename(words[k]) == "sleep":
            secs = sleep_seconds(words[k + 1:])
            if secs is None or secs >= LIMIT_S:
                return MSG_WAIT % _short(seg)
    return None


def judge_text(nf, text: str, d, depth: int):
    if depth > nf.MAX_DEPTH:
        return fallback(nf, text)
    try:
        items = nf.split_commands(text)
    except nf.Unreadable:
        return fallback(nf, text)
    return pattern_kill(_command_words(nf, items, depth)) or judge(nf, items, d, depth)


def _deny(err, msg: str) -> int:
    line = msg + "\n"
    if hasattr(err, "buffer"):
        err.buffer.write(line.encode("utf-8"))
        err.flush()
    else:
        err.write(line)
    return 2


def log_denial(env, msg: str, cwd: str, source: str = DENIAL_SOURCE, tool: str = "Bash") -> None:
    """[LANE-GREP-HOOK-1] One NDJSON line (source wide-grep) in <state dir>/logs/opx/denials.ndjson — the kill hook's
    state dir rule. Best effort: a failure to log never changes the verdict."""
    try:
        sdir = env.get("TONI_GUARDS_HOME") or os.path.join(env.get("HOME") or "", "spectricom-orchestrator")
        if not sdir or not os.path.isdir(sdir):
            return
        logdir = os.path.join(sdir, "logs", "opx")
        os.makedirs(logdir, exist_ok=True)
        import time
        line = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "source": source,
                "tool": tool, "cwd": cwd, "detail": msg[:200]}
        with open(os.path.join(logdir, "denials.ndjson"), "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass


def main(stdin=None, env=None, err=None) -> int:
    env = os.environ if env is None else env
    err = sys.stderr if err is None else err
    try:
        if "".join(env.get(OFF_VAR, "").split()).lower() == "off":
            return 0
        _KILL_ON[0] = "".join(env.get(KILL_OFF_VAR, "").split()).lower() != "off"
        _GREP["on"] = "".join(env.get(GREP_OFF_VAR, "").split()).lower() != "off"
        _GREP["home"] = env.get("HOME") or None
        raw = stdin.read() if stdin is not None else sys.stdin.buffer.read().decode("utf-8", "replace")
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return _deny(err, MSG_INPUT)
        _SECRET["on"] = "".join(env.get(SECRET_OFF_VAR, "").split()).lower() != "off"
        _SECRET["only"] = False
        tool = data.get("tool_name", "Bash")
        ti = data.get("tool_input")
        cwd = data.get("cwd")
        cwd = os.path.abspath(cwd) if isinstance(cwd, str) and cwd else os.getcwd()
        if tool != "Bash":                          # [SECRET-READ-GUARD-1] an agent's desktop-commander tools
            return _secret_tool(env, err, str(tool), ti if isinstance(ti, dict) else {}, cwd)
        cmd = ti.get("command") if isinstance(ti, dict) else None
        if not isinstance(cmd, str):
            return _deny(err, MSG_INPUT)
        if _MASKED.search(cmd):
            _SECRET["on"] = False
        nf = _parser()
        msg = judge_text(nf, cmd, cwd, 0)
        if msg and msg.startswith("🛡 wide grep:"):
            log_denial(env, msg, cwd)
        if msg and msg.startswith("🛡 secret read:"):
            log_denial(env, msg, cwd, SECRET_SOURCE)
        return _deny(err, msg) if msg else 0
    except Exception as e:                             # any crash denies, as npm_frozen.py does
        return _deny(err, MSG_CRASH % type(e).__name__)


def _secret_tool(env, err, tool: str, ti: dict, cwd: str) -> int:
    """[SECRET-READ-GUARD-1] a non-Bash tool: an agent's desktop-commander process / read tools get the secret half
    only; every other tool is allowed (exit 0), as before."""
    if not _SECRET["on"]:
        return 0
    short = tool.rsplit("__", 1)[-1]
    msg = None
    if short in ("start_process", "interact_with_process"):
        cmd = ti.get("command") if short == "start_process" else ti.get("input")
        if isinstance(cmd, str) and not _MASKED.search(cmd):
            _SECRET["only"], _KILL_ON[0] = True, False
            msg = judge_text(_parser(), cmd, cwd, 0)
    elif short in ("read_file", "read_multiple_files"):
        paths = [ti.get("path")] if short == "read_file" else list(ti.get("paths") or [])
        hits = [p for p in paths if isinstance(p, str) and _SECRET_NAME.search(os.path.basename(p.rstrip("/")))]
        msg = MSG_SECRET % ", ".join(hits) if hits else None
    if not msg:
        return 0
    log_denial(env, msg, cwd, SECRET_SOURCE, tool)
    return _deny(err, msg)


if __name__ == "__main__":
    sys.exit(main())
