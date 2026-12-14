"""[PILOT-REFRESH-OWNER-PRECOND-1] scripts/pilot_refresh.py — a named owner precondition holds every refresh.
L-821: the 12-14 03:45 scheduled refresh ran to 1199e4ce ahead of two owner steps (the pilot backfill check,
practice-agents-on), failed T1 at booking and rolled back unseen for ~4.5 h. The lab, fake host and helpers are
tests/test_pilot_refresh_1.py's (tmp_path only — never the live pilot, units, queue or state).

  PO-1  no preconditions file → the guards are what they were; an on-demand run builds and switches
  PO-2  `precondition open NAME --why W` → state file holds it; `run` → exit 3, nothing built, the detail names it
  PO-3  a scheduled run with tonight's nightly PASS and the cadence met → still exit 3 while one is open
  PO-4  `plan` lists the open precondition as a guard and exits 3
  PO-5  `precondition close NAME` → the next run builds and switches
  PO-6  two open, one closed → still refused, naming the other
  PO-7  an unreadable preconditions file → refused (fail closed), and open / close change nothing
  PO-8  usage: open without --why, close of a name not open, open without a name → exit 2, file unchanged
  PO-9  `precondition list` and `status --json` name what is open
"""
import json

import pytest

from tests.test_pilot_refresh_1 import NEW, NOW, OLD, FakeHost, builds, lab, nightly, run, state  # noqa: F401

pytest.importorskip("yaml")


def pc_file(lab):
    return lab["orch"] / "state" / "pilot-owner-preconditions.json"


def open_pc(lab, name="pilot-backfill-check", why="read the dry-run output first"):
    assert run(lab, FakeHost(lab), "precondition", "open", name, "--why", why) == 0


def test_po1_no_file_runs(lab):
    assert not pc_file(lab).exists()
    h = FakeHost(lab)
    assert run(lab, h, "run") == 0 and builds(h)
    assert pr_sha(lab) == NEW


def pr_sha(lab):
    import pilot_refresh as pr
    return pr.current_sha(lab["cfg"])


def test_po2_open_refuses_on_demand(lab):
    open_pc(lab)
    d = json.loads(pc_file(lab).read_text())
    assert [i["name"] for i in d["open"]] == ["pilot-backfill-check"] and d["open"][0]["owner"] == "George"
    h = FakeHost(lab)
    assert run(lab, h, "run") == 3 and not builds(h)
    assert "owner precondition open: pilot-backfill-check" in state(lab)["last"]["detail"]
    assert pr_sha(lab) == OLD


def test_po3_open_refuses_scheduled(lab):
    nightly(lab)
    open_pc(lab, "practice-agents-on", "shadow mode first (HX-9)")
    h = FakeHost(lab)
    assert run(lab, h, "run", "--scheduled") == 3 and not builds(h)
    assert "practice-agents-on" in state(lab)["last"]["detail"]


def test_po4_plan_shows_guard(lab, capsys):
    open_pc(lab)
    assert run(lab, FakeHost(lab), "plan") == 3
    assert "plan: guard — owner precondition open: pilot-backfill-check" in capsys.readouterr().out


def test_po5_close_lets_run(lab):
    open_pc(lab)
    assert run(lab, FakeHost(lab), "precondition", "close", "pilot-backfill-check") == 0
    assert json.loads(pc_file(lab).read_text()) == {"open": []}
    h = FakeHost(lab)
    assert run(lab, h, "run") == 0 and builds(h) and pr_sha(lab) == NEW


def test_po6_two_open_one_closed(lab):
    open_pc(lab, "a-one", "x")
    open_pc(lab, "b-two", "y")
    assert run(lab, FakeHost(lab), "precondition", "close", "a-one") == 0
    h = FakeHost(lab)
    assert run(lab, h, "run") == 3 and not builds(h)
    det = state(lab)["last"]["detail"]
    assert "b-two" in det and "a-one" not in det


def test_po7_unreadable_file_fails_closed(lab):
    pc_file(lab).write_text("{not json")
    h = FakeHost(lab)
    assert run(lab, h, "run") == 3 and not builds(h)
    assert "unreadable" in state(lab)["last"]["detail"]
    assert run(lab, FakeHost(lab), "precondition", "open", "x", "--why", "y") == 1
    assert run(lab, FakeHost(lab), "precondition", "close", "x") == 1
    assert pc_file(lab).read_text() == "{not json"


def test_po8_usage(lab):
    assert run(lab, FakeHost(lab), "precondition", "open", "x") == 2
    assert not pc_file(lab).exists()
    open_pc(lab)
    before = pc_file(lab).read_text()
    assert run(lab, FakeHost(lab), "precondition", "close", "nope") == 2
    assert run(lab, FakeHost(lab), "precondition", "open", "--why", "w") == 2
    assert pc_file(lab).read_text() == before


def test_po9_list_and_status(lab, capsys):
    assert run(lab, FakeHost(lab), "precondition", "list") == 0
    assert "no owner precondition open" in capsys.readouterr().out
    open_pc(lab)
    capsys.readouterr()
    assert run(lab, FakeHost(lab), "precondition", "list") == 0
    assert "pilot-backfill-check" in capsys.readouterr().out
    assert run(lab, FakeHost(lab), "status", "--json") == 0
    s = json.loads(capsys.readouterr().out)
    assert [i["name"] for i in s["preconditions"]] == ["pilot-backfill-check"]
