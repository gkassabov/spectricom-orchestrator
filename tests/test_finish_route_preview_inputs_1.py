"""[FINISH-PREVIEW-INPUTS-1] S7-CORE-88 Lane OR (RA-3: only adds a check). PSV4D 12-18: step 0 at 13:50 and 14:09
listed "INPUTS ❌ '~/_eos/s7core87/dry/psv4df' does not exist" as a line for the legs to cover; the legs ran ~70 min
and step 4 went red on it at 15:20. A fake world (no real leg, prefire, kanban_write or queue_daemon).
  PI-1  an INPUTS path missing in ANOTHER session's ~/_eos folder is a step-0 red, annotated; no leg runs
  PI-2  a missing path in the route's own session stays a leg line (a leg may write it); the route finishes
  PI-3  a spec leg naming that other session's folder keeps the line a leg line
  PI-4  the same tail under the route's own session is named in the red
  PI-5  FINISH_PREVIEW_INPUTS=off keeps every INPUTS line a leg line, said
  PI-6  foreign_input: other classes, sha lines, non-~/_eos paths, /home/<user>/_eos paths
  PI-7  replay: PSV4D's two real step-0 INPUTS lines against a s7core88 route are reds
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import finish_route as fr  # noqa: E402

SHA = "cd" * 32
DRAFT = """#!queue repo=orchestrator model=claude-opus-5-5
# Toni Batch — TEST
## Repo: orchestrator
## Kanban: {ROW1}
## DRY RUN (pasted)
- patch `~/_eos/sx/patches/own.patch` sha256 `{SHA}` at `{BASE7}`
- GREEN: {LEG:green}

## STOP
(a) x
"""
ROW = "| NEW | `X-1` (test; sha {SHA8}) | what | `~/_eos/sx/briefs/00000t2-x.md` | READY (dry {LEG:green}) | m | t |\n"
CLEAN = "=== b: DRAFT ✅ ready to mint — 0 problems; 1 expected before mint (A1 1)"


def inputs_report(*paths):
    lines = ["  • INPUTS ❌ — '%s' (line 91) does not exist (retro fix 6, L-404)" % p for p in paths]
    return "=== b: DRAFT ⛔ %d problem(s) — INPUTS %d\n%s\n" % (len(paths), len(paths), "\n".join(lines))


class Fake(fr.Env):
    def __init__(self):
        self.t = 2_000_000.0
        self.calls = []
        self.bump = 0.0
        self.h = {"leg": (0, "5 passed in 0.1s"), "sha": (0, SHA + "  own.patch"), "git": (0, "e" * 40 + "\n"),
                  "apply-check": (0, ""), "autofill": (1, "· DRAFT ✅\nNOT ready — 1 item(s) left"),
                  "draft": (0, CLEAN), "preview": (0, CLEAN), "mint": self.mint,
                  "prefire-enqueue": (0, "ALL PASS"), "enqueue": (0, '{"ok": true}'),
                  "drywhen-due": (0, json.dumps({"due": [], "problems": [], "errors": []}))}
        self.minted = 0

    def mint(self, argv):
        self.bump = self.t
        self.minted += 1
        return 0, "ok SCP_Kanban_v0-9: row(s) 1900 minted READY after the highest row"

    def run(self, kind, argv, cwd=None, timeout=None, log=None):
        self.calls.append((kind, argv, self.t))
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
        return {"current_batch": None}

    def enqueued(self, orch):
        return {}

    def newest_bump(self, kdir):
        return self.bump

    def is_file(self, path):
        return True

    def exists(self, path):
        return False

    def kinds(self):
        return [k for k, _, _ in self.calls]


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.delenv("FINISH_PREVIEW", raising=False)
    monkeypatch.delenv("FINISH_PREVIEW_INPUTS", raising=False)
    monkeypatch.setenv("FINISH_STAGES", "off")
    (tmp_path / "orch" / "queue" / "done").mkdir(parents=True)
    (tmp_path / "briefs").mkdir()
    (tmp_path / "draft.md").write_text(DRAFT)
    (tmp_path / "row-1.txt").write_text(ROW)
    (tmp_path / "ran.txt").write_text("tests/test_a.py\n")
    spec = {"brief": "00000t2-x.md", "draft": str(tmp_path / "draft.md"), "rows": [str(tmp_path / "row-1.txt")],
            "patch": "~/_eos/sx/patches/own.patch", "briefs_dir": str(tmp_path / "briefs"), "by": "test",
            "work": str(tmp_path / "work"), "orch_dir": str(tmp_path / "orch"), "repo_dir": str(tmp_path / "repo"),
            "kanban_dir": str(tmp_path / "k"), "ran": str(tmp_path / "ran.txt"), "preview": True,
            "legs": [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"},
                     {"name": "pinset", "cmd": "true"}]}
    (tmp_path / "spec.json").write_text(json.dumps(spec))
    env = Fake()
    env.h["leg"] = lambda argv: (1, "3 failed in 0.1s") if argv[2] == "false" else (0, "5 passed in 0.1s")
    return tmp_path, env


def go(tmp_path, env, **spec_over):
    s = json.loads((tmp_path / "spec.json").read_text())
    s.update(spec_over)
    (tmp_path / "spec.json").write_text(json.dumps(s))
    out = []
    spec = fr.load_spec(tmp_path / "spec.json")
    rc = fr.Finisher(spec, env, say=out.append).run()
    return rc, "\n".join(out)


def test_pi1_other_session_missing_input_is_a_step0_red(w):
    tmp, env = w
    env.h["preview"] = (1, inputs_report("~/_eos/s7core87/dry/psv4df"))
    rc, out = go(tmp, env)
    assert rc == 1, out
    assert "leg" not in env.kinds() and env.minted == 0
    assert "✗ step 0 preview: 1 problem(s) in the brief's own words no leg can fix — INPUTS 1" in out
    assert "    • INPUTS ❌ — '~/_eos/s7core87/dry/psv4df' (line 91) does not exist" in out
    assert "does not exist — session s7core87's folder, not this route's %s: no leg writes there" % tmp.name in out
    assert "must cover" not in out


def test_pi2_own_session_missing_input_stays_a_leg_line(w):
    tmp, env = w
    env.h["preview"] = (1, inputs_report("~/_eos/%s/lane-X/legs/pinset.sum" % tmp.name))
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "step 0 preview: the legs and autofill must cover 1 line(s) — INPUTS 1" in out
    assert "leg" in env.kinds() and env.minted == 1


def test_pi3_a_leg_naming_that_session_keeps_it_a_leg_line(w):
    tmp, env = w
    env.h["preview"] = (1, inputs_report("~/_eos/s7core87/dry/psv4df"))
    legs = [{"name": "red", "cmd": "false", "expect": "fail"}, {"name": "green", "cmd": "true"},
            {"name": "pinset", "cmd": "bash ~/_eos/s7core87/lane-P/leg.sh pinset"}]
    rc, out = go(tmp, env, legs=legs)
    assert "must cover 1 line(s) — INPUTS 1" in out
    assert "✗ step 0" not in out


def test_pi4_same_tail_in_own_session_is_named(w):
    tmp, env = w
    (tmp / "dry" / "psv4df").mkdir(parents=True)
    env.h["preview"] = (1, inputs_report("~/_eos/s7core87/dry/psv4df"))
    rc, out = go(tmp, env)
    assert rc == 1, out
    assert "; cite ~/_eos/%s/dry/psv4df (it exists)" % tmp.name in out


def test_pi5_off_switch(w, monkeypatch):
    tmp, env = w
    monkeypatch.setenv("FINISH_PREVIEW_INPUTS", "off")
    env.h["preview"] = (1, inputs_report("~/_eos/s7core87/dry/psv4df"))
    rc, out = go(tmp, env)
    assert rc == 0, out
    assert "FINISH_PREVIEW_INPUTS=off — INPUTS lines stay leg lines, said" in out
    assert "must cover 1 line(s) — INPUTS 1" in out


def test_pi6_foreign_input_helper(tmp_path):
    s = str(tmp_path / "s7core88")
    line = "INPUTS ❌ — '%s' (line 3) does not exist (retro fix 6, L-404)"
    assert fr.foreign_input(line % "~/_eos/s7core87/x", s)
    assert fr.foreign_input(line % "/home/someone/_eos/s7core87/x", s)
    assert fr.foreign_input(line % "~/_eos/s7core88/x", s) is None
    assert fr.foreign_input(line % "/tmp/x", s) is None
    assert fr.foreign_input("INPUTS ❌ — sha256 abcd… (line 3) does not match x", s) is None
    assert fr.foreign_input("PIN ❌ PREFIRE-PIN-GREP — '~/_eos/s7core87/x' (line 3) does not exist", s) is None
    assert fr.foreign_input(line % "~/_eos/s7core87/x", s, leg_text="bash ~/_eos/s7core87/l.sh") is None
    assert fr.foreign_input(line % "~/_eos/s7core87/x", s, leg_text="/home/u/_eos/s7core87/l.sh") is None
    got = fr.foreign_input(line % "~/_eos/s7core87/dry/a", s, exists=lambda p: p == s + "/dry/a")
    assert got.endswith("; cite ~/_eos/s7core88/dry/a (it exists)")


def test_pi7_replay_psv4d_step0_lines():
    # the two lines of ~/_eos/s7core88/lane-PT/psv4/psv4d/preview.out (14:09), the route's briefs_dir in s7core88,
    # its legs ran lane-PT/psv4/legD.sh in s7core88
    lines = ["INPUTS ❌ — '~/_eos/s7core87/dry/psv4df' (line 91) does not exist (retro fix 6, L-404)",
             "INPUTS ❌ — '~/_eos/s7core87/dry/psv4dfbase' (line 91) does not exist (retro fix 6, L-404)"]
    legs = json.dumps([{"name": "pinset", "cmd": "bash /home/gkassa/_eos/s7core88/lane-PT/psv4/legD.sh pinset"}])
    for line in lines:
        got = fr.foreign_input(line, "/home/gkassa/_eos/s7core88", legs, exists=lambda p: False)
        assert got and "session s7core87's folder, not this route's s7core88" in got and len(got) < 240
