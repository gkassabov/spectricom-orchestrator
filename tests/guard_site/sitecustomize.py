"""[TESTS-OFF-LIVE-FOLDER-1] Loaded by every Python a test starts (tests/conftest.py puts this folder on PYTHONPATH): the guard of
tests/live_guard.py there too. Outside a test run (no ORCH_TEST_RUN) it does nothing."""
import os
import sys

if os.environ.get("ORCH_TEST_RUN"):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
    try:
        import live_guard
        live_guard.install()
    finally:
        del sys.path[0]
