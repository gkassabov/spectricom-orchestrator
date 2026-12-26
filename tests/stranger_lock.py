# filename: tests/stranger_lock.py
"""A lock file held by a stranger: a process of its own that is no ancestor of the run under test (S7-CORE-99 Lane OR101).

Since SLOT-SELF-LOCK-1 (Kanban 2640) scripts/heavy_leg.py goes on under a lock that one of its own ancestors holds. A test that
holds the lock itself and then starts a run is such an ancestor, so its run would not wait. A test that says what ANOTHER's lock
does takes it through here. The holder ends, and the lock with it, at free() or with the test process."""
import subprocess
import sys

_HOLD = ("import fcntl, os, sys; fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644); fcntl.flock(fd, fcntl.LOCK_EX); "
         "print('held', flush=True); sys.stdin.read()")


class Stranger:
    def __init__(self, lock):
        self.p = subprocess.Popen([sys.executable, "-c", _HOLD, str(lock)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        if self.p.stdout.readline() != "held\n":
            self.free()
            raise AssertionError("the stranger does not hold %s" % lock)

    def free(self) -> None:
        """The lock is free when this returns. Twice is once."""
        if not self.p.stdin.closed:
            self.p.stdin.close()
        self.p.wait(10)
        self.p.stdout.close()
