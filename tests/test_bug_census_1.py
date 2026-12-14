# filename: tests/test_bug_census_1.py
"""BUG-CENSUS-1 — `scripts/bug_census.py` (L-822, the Bug Registry half): the open, buildable Bug Registry rows ranked by
severity, read-only, with an opt-in cache keyed by each registry file's name and every merge-target SHA. Scratch
registries, config and git repo under tmp_path.
  BC-1  the topmost state line wins: a close-out above an older NEW closes it
  BC-2  arrows: `→ OPEN → ROUTED` routed · `→ OPEN → to route …` open · `→ NEW FAILURES` is no state · fix in flight /
        Kanban N / a route stem routed
  BC-3  list forms: a bare separator takes the next ID's state · `**CLOSED:**` / `**Still open, unchanged:**` labels ·
        `<ID>/-103 CLOSED` after the ID
  BC-4  a table whose header has Status / Severity gives the ID its state and severity
  BC-5  rank: severity, then newest; no severity last; Yorsie rows carry their product
  BC-6  an open ID a merge-target commit names is listed apart, not buildable; --no-git-check keeps it buildable
  BC-7  --cache: miss then hit ("cached", same answer, the registry not re-read); a new registry version, a merge-target
        move and --refresh re-run it; without --cache no cache file
  BC-8  a garbage cache is a miss; an unwritable cache warns on stderr, still prints, exit 0; a missing registry exit 2
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

SCA = """# SCA Bug Registry
## v1-12 — queue daemon — close-out
- **SCA-OLD-FIXED-1 → FIXED** at `aaaa1111` (auto-close by queue daemon).
- **CLOSED:** SCA-LIST-A-1 (P2 — a thing, `bbbb2222`), SCA-LIST-B-1 (P1 — another)
- **Still open, unchanged:** SCA-STILL-OPEN-1 (worktree link) — not re-verified
## §0 · v1-11 — SCA-RANGE-1/-103 CLOSED `cccc3333`; NEW SCA-NEWEST-P2-1 (P2) → OPEN.
- **NEW SCA-ROUTED-1 (P2) → OPEN → ROUTED** Kanban 900.
- **NEW SCA-TOROUTE-1 (P1) → OPEN → to route as the next single lane.** Body.
- **NEW SCA-FAILWORD-1 (P3; red nightly; → FIXED):** nightly at `x` → NEW FAILURES 03:41.
- **NEW SCA-FLIGHT-1 (P1 SAFETY) → OPEN → fix in flight** route `0000sf2`.
- **SCA-KAN-1** (a thing) → ruled D-1 → OPEN → Kanban 254 (X-1).
- **NEW SCA-STEM-1 (P1 course never ends → 341b5a F13)**
- **NEW SCA-SEP-A-1 (P4)** · **NEW SCA-SEP-B-1 (P4)** + existing candidate SCA-SEP-C-1 → **OPEN → ROUTED** route hb8.
- **NEW SCA-NAMED-1 (P1) → OPEN.** Named by a merge below.
- **NEW SCA-NOSEV-1 → OPEN.** No severity given.
- **NEW SCA-HELD-1 (P2) → HOLD until RM-I-204.**
## v1-5 — older
- **NEW SCA-OLD-FIXED-1 (P1) → OPEN.** It was open once.
- **NEW SCA-LIST-A-1 (P2) → OPEN.**
- **NEW SCA-RANGE-1 (P1) → OPEN.**

| ID | What | Found | Severity | Status |
|---|---|---|---|---|
| SCA-TABLE-OPEN-1 | a table row | T2 | P2 | OPEN |
| SCA-TABLE-FIXED-1 | a fixed one | T2 | P1 | FIXED `dddd4444` |
"""
YOR = """## Version: v1.3
- **Still open, unchanged:** BUG-S7CORE22-Y02 (route worktree link) — not re-verified
- **BUG-S7CORE22-Y01 (P1 security) → CLOSED.** done
"""


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "HOME": str(d), "PATH": "/usr/bin:/bin"})


@pytest.fixture
def world(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-12.md").write_text(SCA, encoding="utf-8")
    (k / "SCA_Bug_Registry_v1-11.md").write_text("# old\n- **NEW SCA-ONLY-OLD-1 (P0) → OPEN.**\n", encoding="utf-8")
    (k / "Yorsie_Bug_Registry_v1-3.md").write_text(YOR, encoding="utf-8")
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "f").write_text("1")
    _git(r, "add", "f")
    _git(r, "commit", "-q", "-m", "SCA-NAMED-1 slice 1 (a measure)")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k),
                                   "repos": {"clinical-mp": {"project_dir": str(r), "merge_target": "main"}}}))
    return {"k": k, "repo": r, "cfg": cfg, "cache": tmp_path / "state" / "bug-census-cache.json", "tmp": tmp_path}


def _run(w, *extra, capsys=None):
    rc = bc.main(["--kanban-dir", str(w["k"]), "--config", str(w["cfg"]), *extra])
    out = capsys.readouterr() if capsys else None
    return rc, out


def _states():
    recs = bc.parse(SCA)
    return {i: (r["state"], r["cls"], r["sev"]) for i, r in recs.items()}


def test_bc1_topmost_state_wins():
    s = _states()
    assert s["SCA-OLD-FIXED-1"][1] == "closed"
    assert s["SCA-LIST-A-1"][1] == "closed"
    assert s["SCA-RANGE-1"][1] == "closed"
    assert "SCA-ONLY-OLD-1" not in s          # only the newest registry version is read by main(); parse sees SCA only


def test_bc2_arrows():
    s = _states()
    assert s["SCA-ROUTED-1"][1] == "routed"
    assert s["SCA-TOROUTE-1"][:2] == ("OPEN", "open")
    assert s["SCA-FAILWORD-1"][1] == "closed"   # "→ FIXED" in its head, "→ NEW FAILURES" is no state
    assert s["SCA-FLIGHT-1"][1] == "routed"
    assert s["SCA-KAN-1"][1] == "routed"
    assert s["SCA-STEM-1"][1] == "routed"
    assert s["SCA-HELD-1"][1] == "held"


def test_bc3_list_forms():
    s = _states()
    for i in ("SCA-SEP-A-1", "SCA-SEP-B-1", "SCA-SEP-C-1"):
        assert s[i][1] == "routed", i
    assert s["SCA-LIST-B-1"][1] == "closed"
    assert s["SCA-STILL-OPEN-1"][:2] == ("OPEN", "open")
    assert s["SCA-NEWEST-P2-1"][:2] == ("OPEN", "open")


def test_bc4_table_rows():
    s = _states()
    assert s["SCA-TABLE-OPEN-1"] == ("OPEN", "open", 2)
    assert s["SCA-TABLE-FIXED-1"][1] == "closed"


def test_bc5_rank_and_products(world, capsys):
    rc, out = _run(world, "--json", "--no-git-check", capsys=capsys)
    assert rc == 0
    d = json.loads(out.out)
    ids = [r["id"] for r in d["buildable"]]
    assert ids.index("SCA-TOROUTE-1") < ids.index("SCA-NEWEST-P2-1") < ids.index("SCA-NOSEV-1")
    assert ids[-1] == "SCA-NOSEV-1"
    assert ids.index("SCA-NEWEST-P2-1") < ids.index("SCA-TABLE-OPEN-1")   # same P2: the newer (higher) line first
    y = [r for r in d["buildable"] if r["id"] == "BUG-S7CORE22-Y02"]
    assert y and y[0]["product"] == "yorsie"
    assert "BUG-S7CORE22-Y01" not in ids and "SCA-ONLY-OLD-1" not in ids
    assert d["files"] == ["SCA_Bug_Registry_v1-12.md", "Yorsie_Bug_Registry_v1-3.md"]


def test_bc6_named_in_a_merge(world, capsys):
    rc, out = _run(world, "--json", capsys=capsys)
    d = json.loads(out.out)
    assert "SCA-NAMED-1" not in [r["id"] for r in d["buildable"]]
    named = {r["id"]: r["named"] for r in d["named"]}
    assert named["SCA-NAMED-1"].startswith("clinical-mp ")
    rc, out = _run(world, "--json", "--no-git-check", capsys=capsys)
    assert "SCA-NAMED-1" in [r["id"] for r in json.loads(out.out)["buildable"]]
    rc, out = _run(world, capsys=capsys)
    assert "named in a merged commit" in out.out and "SCA-NAMED-1" in out.out
    assert out.out.splitlines()[0].startswith("bug census of SCA_Bug_Registry_v1-12.md + Yorsie_Bug_Registry_v1-3.md")


def test_bc7_cache(world, capsys):
    c = ["--cache", "--cache-file", str(world["cache"])]
    rc, first = _run(world, *c, capsys=capsys)
    assert rc == 0 and "cached" not in first.out and world["cache"].is_file()
    (world["k"] / "SCA_Bug_Registry_v1-12.md").write_text("garbage that would change the answer\n")
    rc, hit = _run(world, *c, capsys=capsys)
    assert hit.out.splitlines()[0].startswith("cached ")
    assert hit.out.split("\n", 1)[1].strip() == first.out.strip()         # not re-read
    rc, ref = _run(world, *c, "--refresh", capsys=capsys)
    assert "cached" not in ref.out.splitlines()[0] and "SCA-TOROUTE-1" not in ref.out
    (world["k"] / "SCA_Bug_Registry_v1-12.md").write_text(SCA, encoding="utf-8")
    rc, _ = _run(world, *c, "--refresh", capsys=capsys)
    (world["k"] / "SCA_Bug_Registry_v1-13.md").write_text(
        "## v1-13\n- **SCA-TOROUTE-1 → FIXED** at `eeee5555`\n" + SCA, encoding="utf-8")
    rc, bump = _run(world, *c, capsys=capsys)
    assert not bump.out.startswith("cached") and "SCA-TOROUTE-1" not in bump.out
    rc, hit2 = _run(world, *c, capsys=capsys)
    assert hit2.out.startswith("cached")
    (world["repo"] / "f").write_text("2")
    _git(world["repo"], "commit", "-q", "-am", "an unrelated commit")
    rc, moved = _run(world, *c, capsys=capsys)
    assert not moved.out.startswith("cached")
    n = world["tmp"] / "other.json"
    rc, plain = _run(world, capsys=capsys)
    assert "cached" not in plain.out and not n.exists()


def test_bc8_cache_failures_and_missing_registry(world, capsys):
    world["cache"].parent.mkdir(parents=True)
    world["cache"].write_text("{not json")
    rc, out = _run(world, "--cache", "--cache-file", str(world["cache"]), capsys=capsys)
    assert rc == 0 and not out.out.startswith("cached")
    assert json.loads(world["cache"].read_text())["entries"]
    bad = world["tmp"] / "afile"
    bad.write_text("x")
    rc, out = _run(world, "--cache", "--cache-file", str(bad / "c.json"), capsys=capsys)
    assert rc == 0 and "bug census of" in out.out and "⚠ bug census cache not written" in out.err
    for p in world["k"].glob("Yorsie_Bug_Registry_v1-*.md"):
        p.unlink()
    rc, out = _run(world, capsys=capsys)
    assert rc == 2 and "no Yorsie_Bug_Registry_v1-*.md" in out.err
    rc, out = _run(world, "--product", "sca", "--no-git-check", capsys=capsys)
    assert rc == 0 and "Yorsie" not in out.out.splitlines()[0]
