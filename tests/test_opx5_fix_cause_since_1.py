"""[OPX5-FIX-CAUSE-1] [OPX5-SINCE-LOCAL-1] S7-CORE-89 Lane E4 (L-882 and the S7-CORE-89 EOS gather; George 2026-12-19
11:11 ET "agree with all recs", D-S7CORE89-05). The S7-CORE-88 row named 00psv4d for the red at 773f21a8 (RMV1's
header carries the red gate's sha = psv4d's merge, MFT1's merge sha and the predecessor; the latest matched route won)
where RMV1's own measured cause was MFT1; and a zone-less `--since 2026-12-18T23:17:00` read as UTC gave CFR 0/16 and
the old S7-CORE-88 red instead of 0/11. Temp git repos, temp orchestrator dirs and temp logs only (the fixtures of
tests/test_opx5_declared_fix_refusals_1.py).
  FC-1  "fix of <route> `<sha>`" on a header line names the culprit before every other header sha (the S88 shape)
  FC-2  with no such phrase, the brief's first Cause line names it (a branch commit sha counts, as before)
  FC-3  the "fix of" shas are tried before the Cause line; within a list the first sha naming a route wins
  FC-4  cause shas naming no window route (or a route merged after the fix): every header sha, latest route, as before
  FC-5  OPX5_FIX_CAUSE=off: the old reading (the S88 shape names the later route); no declaring header: nothing
  TZ-1  a zone-less --since / --until is the box's local time, said on stderr; an offset or Z is read as written
  TZ-2  OPX5_SINCE_TZ=utc reads it as UTC, the old reading, said
  TZ-3  main(): a zone-less --since prints the same row as the same time with the box's offset (the S89 gather case)
"""
import io
import os
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import opx5  # noqa: E402
from tests.test_opx5_declared_fix_refusals_1 import T0, cells, done, fire, merged, merged_branch, orch  # noqa: E402,F401

UTC = timezone.utc


def s88(od, repo):
    """MFT1 merged (a branch), then PSV4D merged; the red gate ran at PSV4D's merge sha; RMV1 fixed it."""
    feat, mft1 = merged_branch(od, repo, "00mft1-a-1", T0)
    psv4d = merged(od, repo, "00psv4d-b-1", T0 + timedelta(hours=2))
    merged(od, repo, "00rmv1-c-1", T0 + timedelta(hours=5))
    return feat, mft1, psv4d


def test_fc1_fix_of_on_a_header_line_names_the_culprit(orch):
    od, repo = orch
    feat, mft1, psv4d = s88(od, repo)
    done(od, "00rmv1-c-1", f"## Red-on-main fix: sit/x.test.ts\n## Micro-fire trigger: P0 — red at {psv4d[:8]}\n"
                           f"## Kanban: row 2011 (red-main fix of MFT1 `{mft1[:8]}`)\n"
                           f"## Predecessor: main at or after `{psv4d[:7]}`")
    assert cells(od)[2].startswith("CFR 1/3 (demo 1/3; change failures: 00mft1-a-1 (red on main (declared by "
                                   "00rmv1-c-1) → 00rmv1-c-1);")


def test_fc2_the_cause_line_names_it(orch):
    od, repo = orch
    feat, mft1, psv4d = s88(od, repo)
    done(od, "00rmv1-c-1", f"## Red-on-main fix: sit/x.test.ts\n## Predecessor: main at or after `{psv4d[:8]}`\n\n"
                           f"## CRITICAL CONTEXT\n- **Measured:** red at `{psv4d[:8]}`\n"
                           f"- **Cause:** MFT1 (`{feat[:8]}`, merged `{mft1[:8]}`) withholds the note")
    assert "change failures: 00mft1-a-1 (red on main (declared by 00rmv1-c-1)" in cells(od)[2]
    done(od, "00rmv1-c-1", f"## Red-on-main fix: x\n## Predecessor: `{psv4d[:8]}`\n\n**Cause (measured, Lane RED):** "
                           f"MFT1 (`{feat[:8]}`) changed the read")
    assert "change failures: 00mft1-a-1 (" in cells(od)[2]


def test_fc3_order(orch):
    od, repo = orch
    feat, mft1, psv4d = s88(od, repo)
    done(od, "00rmv1-c-1", f"## Red-on-main fix: x\n## Kanban: (red-main fix of PSV4D `{psv4d[:8]}`)\n\n"
                           f"- **Cause:** MFT1 `{mft1[:8]}`")
    assert "change failures: 00psv4d-b-1 (" in cells(od)[2]
    done(od, "00rmv1-c-1", f"## Red-on-main fix: x\n\n- Cause: `deadbee1`, then `{mft1[:8]}`, then `{psv4d[:8]}`")
    assert "change failures: 00mft1-a-1 (" in cells(od)[2]


def test_fc4_cause_naming_no_window_route_falls_back(orch):
    od, repo = orch
    feat, mft1, psv4d = s88(od, repo)
    later = merged(od, repo, "00later-d-1", T0 + timedelta(hours=7))
    done(od, "00rmv1-c-1", f"## Red-on-main fix: x\n## Kanban: (red-main fix of X `deadbee1`)\n"
                           f"## Predecessor: `{mft1[:8]}` and `{psv4d[:8]}`\n\n- **Cause:** `{later[:8]}`")
    assert cells(od)[2].startswith("CFR 1/4 (demo 1/4; change failures: 00psv4d-b-1 (red on main (declared by "
                                   "00rmv1-c-1) → 00rmv1-c-1);")


def test_fc5_switch_off_and_no_declaring_header(orch, monkeypatch):
    od, repo = orch
    feat, mft1, psv4d = s88(od, repo)
    head = (f"## Red-on-main fix: sit/x.test.ts\n## Micro-fire trigger: P0 — red at {psv4d[:8]}\n"
            f"## Kanban: row 2011 (red-main fix of MFT1 `{mft1[:8]}`)\n## Predecessor: `{psv4d[:7]}`")
    done(od, "00rmv1-c-1", head)
    monkeypatch.setenv(opx5.FIX_CAUSE_VAR, "off")
    assert "change failures: 00psv4d-b-1 (red on main (declared by 00rmv1-c-1)" in cells(od)[2]
    monkeypatch.delenv(opx5.FIX_CAUSE_VAR)
    done(od, "00rmv1-c-1", head.replace("## Red-on-main fix: sit/x.test.ts\n", "") + f"\n\n- **Cause:** `{mft1[:8]}`")
    assert cells(od)[2].startswith("CFR 0/3 (demo 0/3; change failures: none;")


@pytest.fixture
def ny(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    monkeypatch.delenv(opx5.SINCE_TZ_VAR, raising=False)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _cli(text, flag="--since"):
    err = io.StringIO()
    with redirect_stderr(err):
        t = opx5.cli_time(text, flag)
    return t, err.getvalue()


def test_tz1_local_unless_written(ny):
    t, err = _cli("2026-12-18T23:17:00")
    assert t == datetime(2026, 12, 19, 4, 17, tzinfo=UTC)
    assert err == ("opx5: --since 2026-12-18T23:17:00 has no zone — read as the box's local time "
                   "2026-12-18T23:17:00-05:00 (OPX5-SINCE-LOCAL-1; write the offset to be explicit)\n")
    assert _cli("2026-12-18T23:17:00-05:00") == (datetime(2026, 12, 19, 4, 17, tzinfo=UTC), "")
    assert _cli("2026-12-19T04:17:00Z", "--until") == (datetime(2026, 12, 19, 4, 17, tzinfo=UTC), "")
    assert _cli("2026-07-01T12:00:00")[0] == datetime(2026, 7, 1, 16, 0, tzinfo=UTC)          # summer: -04:00


def test_tz2_utc_switch(ny, monkeypatch):
    monkeypatch.setenv(opx5.SINCE_TZ_VAR, "utc")
    t, err = _cli("2026-12-18T23:17:00", "--until")
    assert t == datetime(2026, 12, 18, 23, 17, tzinfo=UTC)
    assert err == "opx5: --until 2026-12-18T23:17:00 has no zone — read as UTC (OPX5_SINCE_TZ=utc)\n"


def test_tz3_main_zone_less_equals_the_local_offset(orch, ny, tmp_path):
    od, repo = orch
    local = timezone(timedelta(hours=-5))
    # fire() writes the log's Started / Finished as the given time's own wall clock, zone-less: the box's (ET) here
    merged(od, repo, "00old-a-1", datetime(2026, 12, 18, 20, 0, tzinfo=local))           # before 23:17 ET
    merged(od, repo, "00new-b-1", datetime(2026, 12, 19, 1, 0, tzinfo=local))            # after 23:17 ET
    outs = []
    for since in ("2026-12-18T23:17:00", "2026-12-18T23:17:00-05:00"):
        buf, err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf), redirect_stderr(err):
            rc = opx5.main(["--session", "S7-CORE-X", "--since", since, "--until", "2026-12-19T11:00:00-05:00",
                            "--orch-dir", str(od), "--stages", str(tmp_path / "none.jsonl")])
        assert rc == 0, err.getvalue()
        outs.append(buf.getvalue())
    assert outs[0] == outs[1] and "CFR 0/1 (demo 0/1;" in outs[0], outs
    os.environ[opx5.SINCE_TZ_VAR] = "utc"
    try:
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            opx5.main(["--session", "S7-CORE-X", "--since", "2026-12-18T23:17:00", "--until",
                       "2026-12-19T11:00:00-05:00", "--orch-dir", str(od), "--stages", str(tmp_path / "none.jsonl")])
    finally:
        os.environ.pop(opx5.SINCE_TZ_VAR, None)
    assert "CFR 0/2 (demo 0/2;" in buf.getvalue()                                        # the old reading: 18:17 ET
