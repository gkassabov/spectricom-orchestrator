"""Suite-wide isolation for ORCH-CAPACITY-1 (S7-CORE-21).

admission.py reads two things a test must never inherit from the machine it runs on: /proc/meminfo, and the
live routes in an orchestrator dir. Every test reads a meminfo with memory to spare. A test that calls
orchestrator.main() for `run` without asking about admission gets admit_run's yes. Those tests patch
run_batch and leave orchestrator.ORCH_DIR as it is; run from ~/spectricom-orchestrator, the real admit_run
would count the live routes there and claim beside them. tests/test_capacity.py opts out with
@pytest.mark.admission and sets up both itself.

ORCH-TONI-GUARDS-1 (S7-CORE-33): fire_toni adds `--settings executor/settings/<repo>.json` and scrubs the env, and
refuses when the active repo has no settings file. The tests that call the real fire_toni were written against the
unguarded fire and most name no repo, so every test fires with TONI_GUARDS=off (HEAD's fire, byte-for-byte) unless
it is marked @pytest.mark.guards, as tests/test_toni_guards.py is.

ORCH-EXECUTOR-AUTH-PROBE-1 (S7-CORE-51): the daemon and run_batch ask executor_auth.probe() whether the executor is
logged in, and the real probe calls the claude CLI. Every test sees a stubbed ok unless it is marked
@pytest.mark.executor_auth (tests/test_executor_auth.py stubs subprocess itself); EXECUTOR_AUTH_CHECKED and
EXECUTOR_AUTH_PROBE are always removed, so a value inherited from a daemon-spawned gate or a shell never reaches a test.

TESTS-OFF-LIVE-FOLDER-1 (S7-CORE-96): the modules that take their folder from the home folder (queue_daemon, admission,
rate_limiter, slack_notify) are imported here first, with HOME at an empty folder of this run: their constants never name
~/spectricom-orchestrator, so what is left when a test's own paths are undone is that empty folder, not the live one.
tests/live_guard.py stops whatever still reaches the live folder, and a daemon loop that outlives its test fails that test.
"""

import atexit
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))

import live_guard  # noqa: E402

SPARE = Path(tempfile.mkdtemp(prefix="orch-tests-"))          # this run's stand-in for the live folder
atexit.register(lambda me=os.getpid(): os.getpid() == me and shutil.rmtree(SPARE, ignore_errors=True))   # not in a fork
SPARE_ORCH = SPARE / "spectricom-orchestrator"
for _d in ("queue/done", "queue/failed", "state", "logs"):
    (SPARE_ORCH / _d).mkdir(parents=True)
shutil.copytree(ROOT / "config", SPARE_ORCH / "config")
os.environ["ORCH_TEST_RUN"] = str(os.getpid())                 # queue_daemon.TEST_RUN_VAR: a test's state is marked
os.environ[live_guard.FILE_VAR] = str(SPARE / "touched.txt")
os.environ["PYTHONPATH"] = os.pathsep.join([str(ROOT / "tests" / "guard_site"), *filter(None, [os.environ.get("PYTHONPATH")])])
live_guard.install()

_home = os.environ.get("HOME")
os.environ["HOME"] = str(SPARE)
try:
    import admission  # noqa: E402
    import executor_auth  # noqa: E402
    import queue_daemon  # noqa: E402
    import rate_limiter  # noqa: E402,F401
    import slack_notify  # noqa: E402,F401
finally:
    if _home is None:
        del os.environ["HOME"]
    else:
        os.environ["HOME"] = _home

PLENTY = "MemTotal:       67108864 kB\nMemAvailable:   67108864 kB\n"   # 64 GiB available


def pytest_configure(config):
    config.addinivalue_line("markers", "admission: the test sets up admission's meminfo and markers itself")
    config.addinivalue_line("markers", "guards: the test fires with ORCH-TONI-GUARDS-1's guards as configured")
    config.addinivalue_line("markers", "executor_auth: the test runs executor_auth.probe itself (subprocess stubbed)")
    config.addinivalue_line("markers", "self_merge: the test runs the daemon's DEMOTION-SELF-MERGE check (937)")


def end_left_loops(wait_s: float = 15.0) -> list:
    """Every daemon loop still running in a thread is told to stop, its route ended; the names of those found."""
    left = []
    for t in threading.enumerate():
        d = getattr(getattr(t, "_target", None), "__self__", None)
        if not isinstance(d, queue_daemon.QueueDaemon):
            continue
        d.status = "stopped"
        for proc in (d.current_process, d.side_process):
            if proc is not None and proc.poll() is None:
                proc.kill()
        t.join(wait_s)
        left.append(t.name + (" (did not end)" if t.is_alive() else ""))
    return left


def _failed(lines: list) -> None:
    if lines:
        pytest.fail("the live orchestrator folder was reached — tests/live_guard.py stopped it (by this test, or by a thread "
                    "or process an earlier one left):\n" + "\n".join(lines), pytrace=False)


@pytest.fixture(autouse=True)
def _off_the_live_folder(monkeypatch):
    """[TESTS-OFF-LIVE-FOLDER-1] `monkeypatch` first: this ends before the test's own paths are undone."""
    n = len(live_guard.said())
    yield
    left = end_left_loops()
    _failed(live_guard.said(n))
    if left:
        pytest.fail("a daemon loop outlived this test (%s): with the test's paths undone it would go on with the module's own. "
                    "Stop it and join it in the test" % ", ".join(left), pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_pyfunc_call(pyfuncitem):
    n = len(live_guard.said())
    res = yield
    _failed(live_guard.said(n))
    return res


@pytest.fixture(autouse=True)
def _admission_isolated(request, tmp_path_factory, monkeypatch):
    if request.node.get_closest_marker("admission"):
        return
    meminfo = tmp_path_factory.mktemp("meminfo") / "meminfo"
    meminfo.write_text(PLENTY)
    monkeypatch.setattr(admission, "MEMINFO", meminfo)
    monkeypatch.setattr(admission, "admit_run",
                        lambda repo, batch, **kw: (True, f"admitted {repo} (tests: admission isolated by conftest)"))


@pytest.fixture(autouse=True)
def _toni_guards_off(request, monkeypatch):
    if request.node.get_closest_marker("guards"):
        return
    monkeypatch.setenv("TONI_GUARDS", "off")


@pytest.fixture(autouse=True)
def _executor_auth_ok(request, monkeypatch):
    monkeypatch.delenv(executor_auth.CHECKED_VAR, raising=False)
    monkeypatch.delenv(executor_auth.PROBE_VAR, raising=False)
    if request.node.get_closest_marker("executor_auth"):
        return
    monkeypatch.setattr(executor_auth, "probe", lambda *a, **k: executor_auth.AuthProbe(
        True, "ok", "logged in (tests: stubbed by conftest)", None))


@pytest.fixture(autouse=True)
def _self_merge_off(request, monkeypatch):
    """DEMOTION-SELF-MERGE-DETECT-1 (S7-CORE-62, route 937): before each fire the daemon reads the brief's repo's
    merge target and live checkout. A fire-loop test names a real repo from config/repos.yaml and must not judge
    the live checkout it happens to run beside: off unless the test is marked @pytest.mark.self_merge."""
    if request.node.get_closest_marker("self_merge"):
        monkeypatch.delenv("ORCH_SELF_MERGE", raising=False)
        return
    monkeypatch.setenv("ORCH_SELF_MERGE", "off")


@pytest.fixture(autouse=True)
def _ledger_isolated(tmp_path_factory, monkeypatch):
    """ORCH-LEDGER-CHAIN-1 (S7-CORE-57, route 623): every gate verdict, hold, merge, kill, unkill, override and
    release appends to logs/ledger.jsonl. No test may append to the ledger of the checkout it runs in (the live one,
    when the suite runs from ~/spectricom-orchestrator): every test writes to its own temporary ledger dir."""
    monkeypatch.setenv("SPECTRICOM_LEDGER_DIR", str(tmp_path_factory.mktemp("ledger")))
