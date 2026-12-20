# filename: tests/test_bug_census_next_source_1.py
"""BUG-CENSUS-NEXT-SOURCE-1 — when no blocker and no area has 3 buildable rows, `bug_census.py --bundle` says so
plainly and names the next source to sweep instead of printing a padded candidate (S7-CORE-91 Lane OE2).
  NS-1  backlog_source: the board's PROPOSED / BACKLOG rows (any case) and how many say "brief owed"
  NS-2  render_bundle "short": one line with the largest group, "no padded candidate", the next source and the hold
        words, then the areas — no row lines; a full bundle still lists its rows
  NS-3  CLI --bundle on a short census with a board: the next source names the board file and its counts
"""
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

HEAD = "| # | Item | Scope | Brief | State | Exec | Notes |\n|---|---|---|---|---|---|---|\n"


def krow(n, state, note="y"):
    return f"| {n} | `ROW-{n}` | scope | brief | {state} | x | {note} |"


BOARD = [krow(2101, "PROPOSED · brief owed"), krow(2102, "proposed"), krow(2103, "BACKLOG", "brief owed (Gemma)"),
         krow(2104, "MERGED"), krow(2105, "READY · brief owed")]


def test_ns1_backlog_source():
    s = bc.backlog_source(BOARD, "SCP_Kanban_v0-9.md")
    assert s.startswith('the Kanban backlog — 3 PROPOSED / BACKLOG row(s) in SCP_Kanban_v0-9.md, 2 saying "brief owed"')
    assert "kanban_census.py" in s and s.endswith("then the Roadmap rows")
    assert bc.backlog_source([], "K.md").startswith("the Kanban backlog — 0 PROPOSED / BACKLOG row(s)")


def _rows(n, area="medication-orders"):
    return [{"id": f"SCA-M-{i}", "sev": 3, "product": "sca", "line": i, "state": "OPEN", "text": "t",
             "area": area, "area_why": "x", "class_why": "y"} for i in range(n)]


def test_ns2_render_short():
    b = {"status": "short", "stem_class": "CLINICAL", "area": "medication-orders", "zeros": "00", "repo": "clinical-mp",
         "rows": _rows(2), "groups": [{"stem_class": "CLINICAL", "area": "medication-orders", "n": 2},
                                      {"stem_class": "DRK", "area": "visit-summary", "n": 1}],
         "next_source": "SRC"}
    out = bc.render_bundle(b)
    assert out.split("\n")[0] == ("next bundle: none full — short: no area has 3 buildable rows (largest CLINICAL/"
                                  "medication-orders 2) — no padded candidate; sweep next: SRC; or hold ~30 min "
                                  "(BUNDLE RULE)")
    assert out.split("\n")[1] == "areas: CLINICAL/medication-orders 2 · DRK/visit-summary 1"
    assert "SCA-M-0" not in out and len(out.split("\n")) == 2
    del b["next_source"]
    assert "sweep next: the Kanban backlog (python3 scripts/kanban_census.py)" in bc.render_bundle(b)
    full = dict(b, status="full", rows=_rows(3))
    assert "SCA-M-2" in bc.render_bundle(full)


def test_ns3_cli(tmp_path, capsys):
    k = tmp_path / "kanban"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-3.md").write_text("# SCA Bug Registry\n## v1-3 — rows (2026-12-19)\n"
                                                "- **NEW SCA-MED-A-1 (P3) → OPEN.** a medication row\n"
                                                "- **NEW SCA-WIDGET-ONE-1 (P3) → OPEN.** a widget\n")
    (k / "SCP_Kanban_v0-9.md").write_text("# Kanban\n" + HEAD + "\n".join(BOARD) + "\n")
    (tmp_path / "bug_areas.yaml").write_text(yaml.safe_dump({"areas": [
        {"name": "medication-orders", "pattern": r"\bmedication\b"}]}))
    (tmp_path / "repos.yaml").write_text(yaml.safe_dump({"repos": {}}))
    (tmp_path / "queue").mkdir()
    args = ["--product", "sca", "--no-git-check", "--kanban-dir", str(k), "--config", str(tmp_path / "repos.yaml"),
            "--areas-file", str(tmp_path / "bug_areas.yaml"), "--probes-file", str(tmp_path / "none.yaml"),
            "--queue-dir", str(tmp_path / "queue"), "--flake-ledger", str(tmp_path / "none.json"), "--bundle"]
    assert bc.main(args) == 0
    out = capsys.readouterr().out.split("\n")
    assert out[2].startswith("next bundle: none full — short: no area has 3 buildable rows")
    assert ('sweep next: the Kanban backlog — 3 PROPOSED / BACKLOG row(s) in SCP_Kanban_v0-9.md, 2 saying "brief owed"'
            in out[2])
    assert not any(l.startswith("  P3 SCA-") for l in out)
