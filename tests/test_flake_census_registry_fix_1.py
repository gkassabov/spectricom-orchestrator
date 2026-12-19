"""[FLAKE-CENSUS-REGISTRY-FIX-1] S7-CORE-89 Lane OC2 — rule #17 / D-S7CORE83-08 "twice-seen since the file's last fix
commit": a flake's fix is often a product commit, not a change to its test file (SCA_Bug_Registry v1-731 line 131:
SCA-FLAKY-SMALL-FIXES-15-DRAFT-INPUTS-2 FIXED at `cbbd43e9`, useEncounterCompose.ts, after both sightings — still listed
TWICE-SEEN). With --since-fix the census reads the newest SCA_Bug_Registry in the config's kanban_dir (or
--registry-dir): per test file, the topmost SCA-FLAKY row naming it (by path, or by the ID spelling its name); when that
row is closed at a commit later than the file's last change, counting starts there.
  RF-1  registry_rows: a path-named closed row and an ID-only row (the line-131 form) both give (ID, sha)
  RF-2  a newer open / routed row for the file wins over an older FIXED one → nothing
  RF-3  main --since-fix: sightings before the registry's fix commit drop (TWICE-SEEN → 1 run), the since line names
        the row; FLAKE_CENSUS_REGISTRY=off → today's count; --json carries registry_fix
  RF-4  a registry fix older than the file's own last change → the file's change counts (registry unused)
  RF-5  no kanban_dir → said, nothing read; a commit git cannot read → skipped and said; constants match bug_census
All on tmp_path (registry, archive, repo); the live registry, archive and repos are never read.
"""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import flake_census as fc  # noqa: E402
import bug_census  # noqa: E402
from tests.test_flake_census_1 import B, unit, world  # noqa: E402
from tests.test_flake_census_since_fix_1 import git, project, yaml_for  # noqa: E402

ROW_FIXED = ("- **NEW SCA-FLAKY-B-2 (P4, test reliability; rule #17) → FIXED at `{sha}`** — the 2 sightings since HB-7's "
             "`88723f13` (12-13 full gate; 12-14 route `00bt1`: `expected {{ visitNotes: false }}`) are the stale state "
             "ref fixed in `prod.ts` at `{sha}` 12-14; both sightings precede it. No harness change.")
ROW_PATH = ("- **NEW SCA-FLAKY-AI-CAP-1 (P4, test reliability; rule #17) → FIXED at `{sha}`** — `src/x/ai-cap.test.tsx`, "
            "9 route sightings; every archived line `TypeError: …`.")
ROW_OPEN = "- **NEW SCA-FLAKY-B-3 (P4, OPEN; test reliability; rule #17)** — 2 sightings since HB-4: `Error: Test timed out`."
ROW_ROUTED = "- **NEW SCA-FLAKY-B-3 (P4, OPEN; test reliability; rule #17) → ROUTED HARNESS-FLAKES-BUNDLE-30 (`00hb30`)** — x"


def registry(tmp_path, *rows, n=7):
    d = tmp_path / "canon"
    d.mkdir(exist_ok=True)
    (d / f"SCA_Bug_Registry_v1-{n}.md").write_text(
        "# SCA Bug Registry\n\n## v1-%d — S7-CORE-89 test (2026-12-15 10:00 ET)\n" % n + "\n".join(rows) + "\n")
    return d


def product_fix(repo, at="2026-12-14T16:53:00"):
    (repo / "src" / "prod.ts").write_text("fixed\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "product fix", date=at)
    return git(repo, "rev-parse", "main")


def run(w, argv, env=None, monkeypatch=None):
    out = io.StringIO()
    rc = fc.main(argv, archive=w[0], logs_dir=w[1], repos_yaml=w[2], out=out)
    return rc, out.getvalue()


SIGHTS = [unit("2026-12-11T10:00:00", "r1", [B]), unit("2026-12-12T10:00:00", "r2", [B]),
          unit("2026-12-15T10:00:00", "r3", [B])]


def test_rf1_rows_by_path_and_by_id():
    text = "\n".join([ROW_FIXED.format(sha="cbbd43e9"), ROW_PATH.format(sha="865f7eea")])
    got = fc.registry_rows(text, [B, "src/x/ai-cap.test.tsx", "src/none.test.ts"])
    assert got == {B: ("SCA-FLAKY-B-2", "cbbd43e9"), "src/x/ai-cap.test.tsx": ("SCA-FLAKY-AI-CAP-1", "865f7eea")}
    assert fc.stem_key("src/components/x/__tests__/small-fixes-15-draft-inputs.test.tsx") == "SMALL-FIXES-15-DRAFT-INPUTS"
    assert fc.stem_key("src/m/AdjustDoseModal.override.test.tsx") == "ADJUSTDOSEMODAL-OVERRIDE"
    assert fc.id_key("SCA-FLAKY-SMALL-FIXES-15-DRAFT-INPUTS-2") == "SMALL-FIXES-15-DRAFT-INPUTS"
    assert fc.id_key("SCA-FLAKY-NAV-OVERFLOW-1-1") == "NAV-OVERFLOW-1"


def test_rf2_newer_open_row_wins():
    for top in (ROW_OPEN, ROW_ROUTED):
        text = "\n".join([top, ROW_FIXED.format(sha="cbbd43e9")])     # registry is newest-first
        assert fc.registry_rows(text, [B]) == {}
    assert fc.registry_rows("\n".join([ROW_FIXED.format(sha="cbbd43e9"), ROW_OPEN]), [B]) == {
        B: ("SCA-FLAKY-B-2", "cbbd43e9")}


def test_rf3_counts_from_the_registry_fix(tmp_path, monkeypatch):
    repo = project(tmp_path)                                 # b's own last change 2026-12-10
    sha = product_fix(repo)
    reg = registry(tmp_path, ROW_FIXED.format(sha=sha[:8]))
    w = world(tmp_path, units=SIGHTS, yaml_text=yaml_for(repo))
    rc, out = run(w, ["--since-fix", "--registry-dir", str(reg)])
    lines = out.splitlines()
    i = next(k for k, x in enumerate(lines) if B in x)
    assert rc == 0 and lines[i].split()[0] == "1" and not lines[i].endswith("TWICE-SEEN")
    assert lines[i + 1].strip() == f"since: its Bug Registry fix SCA-FLAKY-B-2 {sha[:7]} 2026-12-14T16:53"
    assert "registry: SCA_Bug_Registry_v1-7.md — 1 test file(s) with a closed SCA-FLAKY row at a commit" in out
    assert "1 of them from a later Bug Registry fix" in out
    rc, out = run(w, ["--since-fix", "--registry-dir", str(reg), "--json"])
    d = json.loads(out)
    assert d["registry_fix"] == {f"clinical-mp:{B}": "SCA-FLAKY-B-2"}
    assert d["since_fix"][f"clinical-mp:{B}"][0] == sha and d["report"]["clinical-mp"][B]["runs"] == 1
    monkeypatch.setenv(fc.REGISTRY_VAR, "off")
    rc, out = run(w, ["--since-fix", "--registry-dir", str(reg)])
    row = [x for x in out.splitlines() if B in x][0]
    assert row.split()[0] == "3" and row.endswith("TWICE-SEEN") and "FLAKE_CENSUS_REGISTRY=off" in out


def test_rf4_older_registry_fix_loses_to_the_file_change(tmp_path):
    repo = project(tmp_path)
    sha = git(repo, "rev-list", "--max-parents=0", "main")   # the 11-01 first commit
    reg = registry(tmp_path, ROW_FIXED.format(sha=sha[:8]))
    w = world(tmp_path, units=SIGHTS, yaml_text=yaml_for(repo))
    rc, out = run(w, ["--since-fix", "--registry-dir", str(reg)])
    lines = out.splitlines()
    i = next(k for k, x in enumerate(lines) if B in x)
    assert lines[i].split()[0] == "3" and lines[i + 1].strip().startswith("since: its last change ")
    assert "from a later Bug Registry fix" not in out


def test_rf5_no_dir_unreadable_commit_and_constants(tmp_path):
    repo = project(tmp_path)
    w = world(tmp_path, units=SIGHTS, yaml_text=yaml_for(repo))
    rc, out = run(w, ["--since-fix"])                         # yaml_for names no kanban_dir
    assert rc == 0 and "registry: the config names no kanban_dir" in out
    reg = registry(tmp_path, ROW_FIXED.format(sha="deadbeef"))
    rc, out = run(w, ["--since-fix", "--registry-dir", str(reg)])
    assert "1 commit(s) git cannot read — skipped" in out
    assert [x for x in out.splitlines() if B in x][0].endswith("TWICE-SEEN")
    yml = tmp_path / "with-dir.yaml"
    yml.write_text(f"kanban_dir: {reg}\n" + yaml_for(repo))
    assert fc.default_registry_dir(yml) == reg and fc.default_registry_dir(tmp_path / "none.yaml") is None
    assert fc.REGISTRY_FAMILY == bug_census.FAMILIES["sca"] and fc.FLAKY_PREFIX == bug_census.FLAKY_PREFIX
