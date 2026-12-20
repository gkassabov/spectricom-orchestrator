# filename: tests/test_lane_bootstrap_1.py
"""LANE-BOOTSTRAP-1 — `scripts/lane_bootstrap.py` (D-S7CORE90-03; L-899): one call sets up an authoring lane's folder
from scripts/lane_templates/ and cuts its dry copies. A scratch git repo, repos.yaml and ~/_eos root under tmp_path; the
scripts' heavy_leg / queue_daemon / finish_route are never run.
  LB-1  every script, route.json and lane-log.md written; scripts executable, no placeholder left, `bash -n` clean;
        dry + base copies at the merge target ("main <sha>"), base.txt and route.json base = that sha
  LB-2  names: `S7-CORE-91` → s7core91, `lane-QX` → lane-QX, dry/qx + dry/qxbase; route.json's finisher fields
  LB-3  a re-run overwrites nothing ("kept")
  LB-4  a STOP marker refuses with nothing written (exit 20); an unknown repo or a bad name exit 2
  LB-5  kind: a package.json makes the node leg.sh (vitest, run_leg), else the python one (pytest); --kind overrides
  LB-6  log.sh writes the lane log and the session log ("Lane QX —"); bootstrap wrote the first lines
  LB-7  patch.sh saves the dry copy's changes and new files, never a linked node_modules / .env
  LB-8  setup.sh failing is exit 1 after the scripts are written, said
  LB-9  finish.sh: STOP marker exit 20; a third full attempt is refused (exit 23) before finish_route runs
  LB-10 every template's placeholders have a value; fill() refuses an unknown one
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lane_bootstrap as lb  # noqa: E402

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True,
                          env={**os.environ, **ENV}).stdout.strip()


@pytest.fixture
def world(tmp_path):
    r = tmp_path / "repo"
    (r / "scripts").mkdir(parents=True)
    (r / "scripts" / "a.py").write_text("X = 1\n")
    _git(r, "init", "-q", "-b", "main")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "c1")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"demo": {"project_dir": str(r), "merge_target": "main"}}}))
    root = tmp_path / "eos"
    out = []
    kw = dict(root=root, config=cfg, heavy_lock=str(tmp_path / "heavy.lock"), orch_dir=tmp_path / "orch",
              say=out.append)
    return {"repo": r, "cfg": cfg, "root": root, "out": out, "kw": kw, "sha": _git(r, "rev-parse", "main")}


def lane(w, name="QX"):
    return w["root"] / "s7core91" / f"lane-{name}"


def test_lb1_writes_everything(world):
    assert lb.bootstrap("s7core91", "QX", "demo", stem="orch-qx-thing-bundle-1", **world["kw"]) == 0
    d = lane(world)
    for n in lb.SCRIPTS:
        f = d / n
        assert f.exists() and os.access(f, os.X_OK), n
        assert "@@" not in f.read_text(), n
        assert subprocess.run(["bash", "-n", str(f)]).returncode == 0, n
    s = world["root"] / "s7core91"
    for c in (s / "dry" / "qx", s / "dry" / "qxbase"):
        assert (c / "scripts" / "a.py").read_text() == "X = 1\n"
        assert _git(c, "log", "-1", "--format=%s") == f"main {world['sha']}"
    assert (d / "base.txt").read_text().strip() == world["sha"]
    spec = json.loads((d / "route.json").read_text())
    assert spec["base"] == world["sha"] and spec["brief"] == "orch-qx-thing-bundle-1.md"
    assert spec["patch"] == str(s / "patches" / "orch-qx-thing-bundle-1.patch")
    assert [x["name"] for x in spec["legs"]] == ["compile", "red", "green", "pinset"]
    assert spec["legs"][1]["expect"] == "fail"
    assert (d / "lane-log.md").exists()
    assert "made: log.sh, launch.sh, legrun.sh, setup.sh, leg.sh, patch.sh, rebase.sh, finish.sh, route.json" in \
        "\n".join(world["out"])


def test_lb2_names_and_spec(world):
    assert lb.session_name("S7-CORE-91") == "s7core91" and lb.lane_name("lane-QX") == "QX"
    assert lb.bootstrap("S7-CORE-91", "lane-QX", "demo", copies=False, **world["kw"]) == 0
    d = lane(world)
    spec = json.loads((d / "route.json").read_text())
    s = str(world["root"] / "s7core91")
    assert spec["rows"] == [f"{d}/row-{i}.txt" for i in (1, 2, 3)]
    assert spec["briefs_dir"] == f"{s}/briefs" and spec["stop_markers"] == [f"{s}/STOP"]
    assert spec["stage_log"] == f"{s}/finish-stages.jsonl" and spec["lane"] == "lane-QX"
    assert spec["brief"] == "qx-bundle-1.md" and spec["base"] == world["sha"] and spec["preview"] is True
    assert spec["pin_leg"]["cwd"] == f"{s}/dry/qx" and "{FILES}" in spec["pin_leg"]["cmd"]
    assert spec["orch_dir"] == str(world["kw"]["orch_dir"])
    assert f"{s}/dry/qxbase" in (d / "setup.sh").read_text()


def test_lb3_rerun_keeps(world):
    assert lb.bootstrap("s7core91", "QX", "demo", copies=False, **world["kw"]) == 0
    leg = lane(world) / "leg.sh"
    leg.write_text("# mine\n")
    world["out"].clear()
    assert lb.bootstrap("s7core91", "QX", "demo", copies=False, **world["kw"]) == 0
    assert leg.read_text() == "# mine\n"
    assert "made: nothing · kept (exists): log.sh, launch.sh, legrun.sh, setup.sh, leg.sh, patch.sh, rebase.sh, " \
           "finish.sh, route.json" in "\n".join(world["out"])


def test_lb4_refusals(world):
    s = world["root"] / "s7core91"
    s.mkdir(parents=True)
    (s / "STOP").write_text("")
    assert lb.bootstrap("s7core91", "QX", "demo", **world["kw"]) == lb.EXIT_STOP
    assert not lane(world).exists()
    (s / "STOP").unlink()
    assert lb.bootstrap("s7core91", "QX", "nope", **world["kw"]) == lb.EXIT_USAGE
    assert lb.bootstrap("s7core91", "Q X;", "demo", **world["kw"]) == lb.EXIT_USAGE
    assert lb.bootstrap("s7core91", "QX", "demo", rows=7, **world["kw"]) == lb.EXIT_USAGE
    assert not lane(world).exists()


def test_lb5_kind(world):
    assert lb.bootstrap("s7core91", "PY", "demo", copies=False, **world["kw"]) == 0
    assert "python3 -m pytest" in (lane(world, "PY") / "leg.sh").read_text()
    assert "run_leg" not in json.loads((lane(world, "PY") / "route.json").read_text())
    (world["repo"] / "package.json").write_text("{}")
    assert lb.bootstrap("s7core91", "ND", "demo", copies=False, **world["kw"]) == 0
    assert "vitest run" in (lane(world, "ND") / "leg.sh").read_text()
    assert "run_leg" in json.loads((lane(world, "ND") / "route.json").read_text())
    assert lb.bootstrap("s7core91", "KP", "demo", copies=False, kind="python", **world["kw"]) == 0
    assert "python3 -m pytest" in (lane(world, "KP") / "leg.sh").read_text()


def test_lb6_log(world):
    assert lb.bootstrap("s7core91", "QX", "demo", copies=False, **world["kw"]) == 0
    d = lane(world)
    sl = world["root"] / "s7core91" / "session-log.md"
    assert "Lane QX — bootstrapped" in sl.read_text()
    assert "bootstrap (lane_bootstrap.py): demo python" in (d / "lane-log.md").read_text()
    p = subprocess.run(["bash", str(d / "log.sh"), "step one done"], capture_output=True, text=True)
    assert p.returncode == 0 and "step one done" in p.stdout
    assert (d / "lane-log.md").read_text().strip().endswith("— step one done")
    assert sl.read_text().strip().split("\n")[-1].endswith("ET Lane QX — step one done")


def test_lb7_patch(world):
    (world["repo"] / "node_modules").mkdir()
    (world["repo"] / ".env").write_text("SECRET=1\n")
    assert lb.bootstrap("s7core91", "QX", "demo", **world["kw"]) == 0
    dry = world["root"] / "s7core91" / "dry" / "qx"
    assert (dry / "node_modules").is_symlink() and (dry / ".env").is_symlink()
    (dry / "scripts" / "a.py").write_text("X = 2\n")
    (dry / "scripts" / "b.py").write_text("Y = 1\n")
    p = subprocess.run(["bash", str(lane(world) / "patch.sh")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    patch = (world["root"] / "s7core91" / "patches" / "qx-bundle-1.patch").read_text()
    assert "scripts/a.py" in patch and "scripts/b.py" in patch
    assert "node_modules" not in patch and ".env" not in patch and "SECRET" not in patch


def test_lb8_setup_fails(world, tmp_path):
    bad = tmp_path / "bad.yaml"
    (tmp_path / "notgit").mkdir()
    bad.write_text(yaml.safe_dump({"repos": {"demo": {"project_dir": str(tmp_path / "notgit")}}}))
    kw = dict(world["kw"], config=bad)
    assert lb.bootstrap("s7core91", "QX", "demo", **kw) == lb.EXIT_SETUP
    assert (lane(world) / "finish.sh").exists()
    assert any(x.startswith("✗ setup.sh exit") for x in world["out"])


def test_lb9_finish_guards(world):
    assert lb.bootstrap("s7core91", "QX", "demo", copies=False, **world["kw"]) == 0
    d = lane(world)
    (d / "finish.attempts").write_text("2026-12-19 10:00:00 EST start\nrc=1\n2026-12-19 11:00:00 EST start\nrc=1\n")
    p = subprocess.run(["bash", str(d / "finish.sh"), "full"], capture_output=True, text=True)
    if p.returncode == 22:
        pytest.skip("nightly window — finish.sh does not start")
    assert p.returncode == 23 and "two full attempts already" in p.stdout
    assert (d / "finish.attempts").read_text().count(" start") == 2
    (world["root"] / "s7core91" / "STOP").write_text("")
    p = subprocess.run(["bash", str(d / "finish.sh"), "dry"], capture_output=True, text=True)
    assert p.returncode == 20 and "STOP marker present" in p.stdout


def test_lb10_placeholders(world):
    v = lb.values("s7core91", "QX", "demo", {"project_dir": "/x"}, Path("/r"), "python", "/l", None)
    for t in sorted(lb.TEMPLATES.glob("*.tmpl")):
        assert "@@" not in lb.fill(t.read_text(), v), t.name
    with pytest.raises(KeyError):
        lb.fill("a @@NOPE@@ b", v)
