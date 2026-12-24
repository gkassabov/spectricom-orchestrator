"""[TESTS-OFF-LIVE-FOLDER-1] No test writes into the live orchestrator folder or reads its queue (S7-CORE-96 Lane OQ).

2026-12-23 20:23:22 ET: test_queue_gate_log.py::test_cancel_current left its daemon loop running; when the test's paths were
undone the loop went on with queue_daemon's own constants, ~/spectricom-orchestrator, and wrote the live queue-state.json.
Repeated on a copy, the same loop fired the next queued brief for real.

`install()` adds one audit hook (sys.addaudithook) to this process. It stops, before it happens:
  · every write, create, rename, delete, chmod or mkdir below the live folder, whichever folder pytest runs in;
  · every read of the live queue: queue-state.json, queue/, the queue's control, pause and heartbeat files, KILL;
  · the start of `orchestrator.py run` or `full-gate` in the live folder, through a shell too.
The operation raises LiveFolderTouched (a BaseException: the daemon's `except Exception: pass` does not swallow it, and a loop
in a thread ends there) and one line goes to ORCH_TEST_GUARD_FILE; tests/conftest.py fails the test that is running.
tests/guard_site/sitecustomize.py installs the same hook in every Python a test starts with this environment.
Not seen: a write by a program that is not Python (a shell's `>`, git), or by a Python started with an environment of its own;
for those HOME under tmp_path stays the rule.
The live folder is the account's home folder from the password file, never $HOME, which tests move. ORCH_TEST_LIVE_DIRS adds
folders (a test of the guard); nothing takes the live one away.
"""

import os
import pwd
import re
import sys

EXTRA_VAR = "ORCH_TEST_LIVE_DIRS"
FILE_VAR = "ORCH_TEST_GUARD_FILE"
QUEUE_READS = ("queue-state.json", "queue", "KILL", "state/queue-control.json", "state/queue-paused.json",
               "state/queue-state-own.json", "state/daemon-heartbeat.json")
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
# audit event → the positions of its paths (and of the dir_fd that goes with each, None when it has none)
WRITES = {"os.rename": ((0, 2), (1, 3)), "os.remove": ((0, 1),), "os.rmdir": ((0, 1),), "os.mkdir": ((0, 2),),
          "os.link": ((1, 3),), "os.symlink": ((1, 2),), "os.truncate": ((0, None),), "os.chmod": ((0, 2),),
          "os.chown": ((0, 3),), "os.utime": ((0, 3),), "sqlite3.connect": ((0, None),)}
_FIRES = re.compile(r"orchestrator\.py['\"]?\s+(run|full-gate)\b")
_installed = False


class LiveFolderTouched(BaseException):
    """A test reached the live orchestrator folder."""


def live_dirs() -> tuple:
    dirs = [os.path.join(pwd.getpwuid(os.getuid()).pw_dir, "spectricom-orchestrator")]
    dirs += [d for d in os.environ.get(EXTRA_VAR, "").split(os.pathsep) if d]
    return tuple(dict.fromkeys([p for d in dirs for p in (os.path.abspath(d), os.path.realpath(d))]))


def _full(path, dir_fd=None) -> str:
    """The absolute path with every link above its last part followed; '' for a file descriptor or no path."""
    if isinstance(path, int) or path is None:
        return ""
    p = os.fsdecode(path)
    if not os.path.isabs(p):
        base = "/proc/self/fd/%d" % dir_fd if isinstance(dir_fd, int) and dir_fd >= 0 else os.getcwd()
        p = os.path.join(os.path.realpath(base), p)
    p = os.path.normpath(p) if ".." not in p.split("/") else os.path.realpath(p)
    return os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))


def _below(path: str, live: tuple):
    """The part of `path` below a live folder ('' for the folder itself), None when it is not there."""
    for d in live:
        if path == d:
            return ""
        if path.startswith(d + os.sep):
            return path[len(d) + 1:]
    return None


def _cache(rel: str) -> bool:
    return any(part in ("__pycache__", ".pytest_cache") for part in rel.split(os.sep))


def verdict(event: str, args: tuple, live: tuple):
    """What this operation would do to the live folder, or None."""
    if event == "open":
        path, _mode, flags = (tuple(args) + (None, None, None))[:3]
        full = _full(path)
        hits = [r for r in (_below(p, live) for p in {full, os.path.realpath(full)} if p) if r is not None]
        if not hits or all(_cache(r) for r in hits):
            return None
        if isinstance(flags, int) and flags & WRITE_FLAGS:
            return "write to %s" % full
        return "read of %s" % full if any(r == q or r.startswith(q + "/") for r in hits for q in QUEUE_READS) else None
    if event in ("os.listdir", "os.scandir"):
        rel = _below(_full(args[0] if args and args[0] is not None else "."), live)
        return "listing of the live %s" % rel if rel is not None and (rel == "queue" or rel.startswith("queue/")) else None
    if event in WRITES:
        for at, fd_at in WRITES[event]:
            if at < len(args):
                full = _full(args[at], args[fd_at] if fd_at is not None and fd_at < len(args) else None)
                rel = _below(full, live) if full else None
                if rel is not None and not _cache(rel):
                    return "%s of %s" % (event, full)
        return None
    if event == "subprocess.Popen":
        _exe, argv, cwd = (tuple(args) + (None, None, None))[:3]
        words = argv if isinstance(argv, (str, bytes)) else " ".join(os.fsdecode(a) for a in argv or ())
        words = os.fsdecode(words)
        there = any(re.search(re.escape(d) + r"(?![\w.-])", words) for d in live) or (
            cwd is not None and _below(_full(cwd), live) is not None)
        return "start of the live orchestrator: %s" % words[:160] if there and _FIRES.search(words) else None
    return None


def _record(what: str) -> None:
    f = os.environ.get(FILE_VAR)
    if f:
        with open(f, "a", encoding="utf-8") as out:
            out.write("%s · pid %d · %s\n" % (what, os.getpid(), os.environ.get("PYTEST_CURRENT_TEST", "no test")))


def install() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    live = live_dirs()

    def hook(event, args):
        if event != "open" and event not in WRITES and event not in ("os.listdir", "os.scandir", "subprocess.Popen"):
            return
        try:
            what = verdict(event, args, live)
        except (OSError, ValueError, TypeError):         # a path that cannot be read: the operation itself will say so
            return
        if what:
            _record(what)
            raise LiveFolderTouched("a test reached the live orchestrator folder: %s — tests use tmp_path only "
                                    "(tests/live_guard.py)" % what)
    sys.addaudithook(hook)


def said(since: int = 0) -> list:
    """The recorded lines from `since` on."""
    try:
        with open(os.environ[FILE_VAR], encoding="utf-8") as f:
            return f.read().splitlines()[since:]
    except (KeyError, OSError):
        return []
