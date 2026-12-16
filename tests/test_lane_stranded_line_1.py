"""[LANE-STRANDED-LINE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-16-1; George 2026-12-16 09:42 ET "agree with the rest of
the recs") — Lane L3's SAFETY route FL4 stopped at `finish_route.py --dry` 12-15 18:3x and was never enqueued; the queue
sat empty ~7¾ h and no record said a route was waiting. RA-3 (only adds a record and a line; nothing is enqueued).
finish_route.py on a fake world (no leg, git, prefire, Kanban or queue call is real); queue_daemon on tmp_path.
  LS-1  a real run appends `started`, `minted rows …`, `enqueued` to <session>/finish-stages.jsonl and one session-log
        line per stage; lane = the `lane*` folder of the work dir
  LS-2  --dry appends `dry started`, `dry PASS`; a red appends `red at step <n>` (`dry red at step 1`)
  LS-3  FINISH_STAGES=off writes neither; an unwritable stage log is one line, never a red
  LS-4  stranded_scan: the last stage per (lane, brief) short of `enqueued`, older than 2 h, brief nowhere in queue/;
        a finished one, a young one, one now in queue/done/ and a file older than 72 h are not listed
  LS-5  the nightly pre-step (_full_gate_step, before the full gate) writes state/stranded-lanes.json and says it
  LS-6  status line 1 LEADS with "⚠ stranded: <lane> <stem> at <stage> since <t>" (+N more); a brief since queued
        drops out; --json stranded; ORCH_STRANDED=off ⇒ none
  LS-7  `queue_daemon.py stranded` prints and exits 1 when any, 0 when none; the file names agree
"""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import finish_route as fr  # noqa: E402
import queue_daemon  # noqa: E402

SHA = "ab" * 32
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: {ROW1}
## DRY RUN (pasted)
- patch sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}
"""
ROW = "| NEW | `X-1` (test; sha {SHA8}) | what | `b` | READY (dry {LEG:green}) | m | t |\n"


class Fake(fr.Env):
    def __init__(self):
        self.t = 1_000_000.0
        self.bump = 0.0
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "git": (0, "c" * 40 + "\n"),
                  "apply-check": (0, ""), "autofill": (1, "· DRAFT ✅\nNOT ready — 1 item(s) left"),
                  "draft": (0, "=== b: DRAFT ✅ ready to mint — 0 problems"),
                  "mint": self.mint, "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}')}

    def mint(self, argv):
        self.bump = self.t
        return 0, "ok SCP_Kanban_v0-9: row(s) 1700 minted READY after the highest row"

    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        h = self.h[kind]
        rc, out = h(argv) if callable(h) else h
        if log:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(out)
        return rc, out

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def status(self, orch):
        return {}

    def enqueued(self, orch):
        return {}

    def newest_bump(self, kdir):
        return self.bump

    def is_file(self, path):
        return True

    def exists(self, path):
        return False


@pytest.fixture
def sess(tmp_path, monkeypatch):
    monkeypatch.delenv(fr.STAGES_VAR, raising=False)
    s = tmp_path / "_eos" / "s7corex"
    lane = s / "laneL3" / "fl4"
    (s / "briefs").mkdir(parents=True)
    lane.mkdir(parents=True)
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (lane / "draft.md").write_text(DRAFT)
    (lane / "row-1.txt").write_text(ROW)
    (lane / "ran.txt").write_text("tests/test_a.py\n")
    spec = {"brief": "0000000fl4-cssrs-roomer-save-1.md", "draft": str(lane / "draft.md"),
            "rows": [str(lane / "row-1.txt")], "patch": "~/_eos/sx/patches/own.patch",
            "briefs_dir": str(s / "briefs"), "by": "S7-CORE-X Lane L3 (route fl4)", "work": str(lane / "finish"),
            "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"), "kanban_dir": str(tmp_path / "k"),
            "ran": str(lane / "ran.txt"),
            "legs": [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"},
                     {"name": "pinset", "cmd": "true"}]}
    (lane / "spec.json").write_text(json.dumps(spec))
    return s, lane


def go(lane, env, dry=False):
    out = []
    spec = fr.load_spec(lane / "spec.json")
    rc = fr.Finisher(spec, env, dry=dry, say=out.append).run()
    return rc, "\n".join(out)


def legs_ok(env):
    env.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s")
    return env


def stages(s):
    return [json.loads(l) for l in (s / fr.STAGES_NAME).read_text().splitlines()]


def test_ls1_real_run_records_each_stage(sess):
    s, lane = sess
    rc, out = go(lane, legs_ok(Fake()))
    assert rc == 0, out
    got = stages(s)
    assert [e["stage"] for e in got] == ["started", "minted rows 1700", "enqueued"]
    assert {e["lane"] for e in got} == {"laneL3"} and {e["brief"] for e in got} == {"0000000fl4-cssrs-roomer-save-1.md"}
    log = (s / "session-log.md").read_text().splitlines()
    assert len(log) == 3 and log[-1].endswith("ET finish_route laneL3 0000000fl4-cssrs-roomer-save-1: enqueued")


def test_ls2_dry_and_red(sess):
    s, lane = sess
    assert go(lane, legs_ok(Fake()), dry=True)[0] == 0
    assert [e["stage"] for e in stages(s)] == ["dry started", "dry PASS"]
    env = Fake()
    env.h["leg"] = (0, "5 passed")                     # the RED leg passes: a step-1 red
    assert go(lane, env, dry=True)[0] == 1
    assert stages(s)[-1]["stage"] == "dry red at step 1"


def test_ls3_off_and_unwritable(sess, monkeypatch):
    s, lane = sess
    monkeypatch.setenv(fr.STAGES_VAR, "off")
    assert go(lane, legs_ok(Fake()), dry=True)[0] == 0
    assert not (s / fr.STAGES_NAME).exists() and not (s / "session-log.md").exists()
    monkeypatch.delenv(fr.STAGES_VAR)
    spec = json.loads((lane / "spec.json").read_text())
    spec["stage_log"] = str(s / "no-such-dir" / "x.jsonl")
    (lane / "spec.json").write_text(json.dumps(spec))
    rc, out = go(lane, legs_ok(Fake()), dry=True)
    assert rc == 0 and "· stage dry started not recorded" in out


@pytest.fixture
def qd(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    queue = orch / "queue"
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"cmp": {"project_dir": str(tmp_path), "full_gate_nightly": "02:30"}}}))
    for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", queue), ("QUEUE_DONE", queue / "done"),
                      ("QUEUE_FAILED", queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                      ("REPOS_CONFIG", cfg), ("LOG_DIR", tmp_path / "logs")):
        monkeypatch.setattr(queue_daemon, name, val)
    monkeypatch.delenv(queue_daemon.STRANDED_VAR, raising=False)
    (queue / "done").mkdir(parents=True)
    return tmp_path


NOW = datetime(2026, 12, 16, 2, 30)


def seed(root, entries, session="s7corex"):
    d = root / "_eos" / session
    d.mkdir(parents=True, exist_ok=True)
    f = d / queue_daemon.FINISH_STAGES_NAME
    f.write_text("".join(json.dumps(e) + "\n" for e in entries))
    os.utime(f, (NOW.timestamp(), NOW.timestamp()))
    return f


def e(lane, brief, stage, at):
    return {"at": at.isoformat(timespec="seconds"), "lane": lane, "brief": brief, "stage": stage}


def test_ls4_scan(qd):
    t = NOW - timedelta(hours=8)
    seed(qd, [e("laneL3", "0000000fl4-x.md", "dry started", t), e("laneL3", "0000000fl4-x.md", "dry PASS", t),
              e("laneA", "00000a1-y.md", "dry PASS", t), e("laneA", "00000a1-y.md", "enqueued", t),
              e("laneB", "00b1-z.md", "dry PASS", NOW - timedelta(minutes=50)),
              e("laneC", "00c1-done.md", "minted rows 1", t), e("laneD", "00d1-q.md", "dry PASS", t)])
    (qd / "orch" / "queue" / "done" / "00c1-done.md").write_text("x")
    (qd / "orch" / "queue" / "00d1-q.md").write_text("x")
    old = seed(qd, [e("laneZ", "00z-old.md", "dry PASS", NOW - timedelta(days=5))], session="s7corew")
    os.utime(old, (NOW.timestamp() - 4 * 86400, NOW.timestamp() - 4 * 86400))
    got = queue_daemon.stranded_scan(NOW)
    assert [(x["lane"], x["brief"], x["stage"]) for x in got] == [("laneL3", "0000000fl4-x.md", "dry PASS")]
    assert got[0]["session"] == "s7corex"


def test_ls5_nightly_prestep(qd, monkeypatch, capsys):
    seed(qd, [e("laneL3", "0000000fl4-x.md", "dry PASS", datetime.now() - timedelta(hours=8))])
    monkeypatch.setenv(queue_daemon.NIGHTLY_MISSED_VAR, "off")
    monkeypatch.setattr(queue_daemon, "owner_push", lambda kind, text, key=None: "pushed")
    monkeypatch.setattr(queue_daemon, "FULL_GATE_CLOCK", lambda: datetime.now().replace(hour=3, minute=0))
    monkeypatch.setattr(queue_daemon.admission, "admit", lambda repo, batch=None, **kw: (True, "admitted"))
    d = queue_daemon.QueueDaemon()
    d.is_daemon, d.status = True, "running"
    ran = []
    d._run_full_gate = lambda repo, hhmm: ran.append(repo) or 0
    os.utime(qd / "_eos" / "s7corex" / queue_daemon.FINISH_STAGES_NAME)
    assert d._full_gate_step() is True and ran == ["cmp"]
    rec = json.loads((qd / "orch" / "state" / queue_daemon.STRANDED_NAME).read_text())
    assert [x["brief"] for x in rec["stranded"]] == ["0000000fl4-x.md"]
    assert "🌙 stranded routes: 1 — laneL3 0000000fl4-x at dry PASS since" in capsys.readouterr().out


def test_ls6_status_leads(qd, capsys, monkeypatch):
    rec = {"at": "2026-12-16T02:30:00", "stranded": [
        {"session": "s", "lane": "laneL3", "brief": "0000000fl4-x.md", "stage": "dry PASS", "at": "2026-12-15T18:31:00"},
        {"session": "s", "lane": "laneA", "brief": "00a-y.md", "stage": "dry red at step 1", "at": "2026-12-15T19:00:00"}]}
    (qd / "orch" / "state" / queue_daemon.STRANDED_NAME).write_text(json.dumps(rec))
    queue_daemon.QUEUE_STATE.write_text(json.dumps({"daemon_status": "running", "pid": os.getpid()}))
    assert queue_daemon.main(["status"]) == 0
    line1 = capsys.readouterr().out.splitlines()[0]
    assert line1.startswith("⚠ stranded: laneL3 0000000fl4-x at dry PASS since 12-15 18:31 (+1 more"), line1
    (qd / "orch" / "queue" / "done" / "0000000fl4-x.md").write_text("x")
    assert queue_daemon.main(["status", "--json"]) == 0
    assert [x["brief"] for x in json.loads(capsys.readouterr().out)["stranded"]] == ["00a-y.md"]
    monkeypatch.setenv(queue_daemon.STRANDED_VAR, "off")
    assert queue_daemon.main(["status"]) == 0
    assert capsys.readouterr().out.startswith("daemon_status=running")


def test_ls7_cli_and_names(qd, capsys):
    assert queue_daemon.FINISH_STAGES_NAME == fr.STAGES_NAME
    assert queue_daemon.main(["stranded"]) == 0 and "no stranded route" in capsys.readouterr().out
    seed(qd, [e("laneL3", "0000000fl4-x.md", "dry PASS", datetime.now() - timedelta(hours=3))])
    os.utime(qd / "_eos" / "s7corex" / queue_daemon.FINISH_STAGES_NAME)
    assert queue_daemon.main(["stranded"]) == 1
    assert capsys.readouterr().out.startswith("⚠ stranded: laneL3 0000000fl4-x at dry PASS since")
