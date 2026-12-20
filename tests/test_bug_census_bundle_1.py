# filename: tests/test_bug_census_bundle_1.py
"""BUG-CENSUS-BUNDLE-1 — `scripts/bug_census.py --bundle` (D-S7CORE90-03; L-899): the buildable rows grouped by stem
class and feature area, and the next bundle candidate printed with its evidence. Scratch registries, config and areas
files under tmp_path; no git read (--no-git-check), no board read.
  BB-1  area: the first configured pattern, else the ID's first word that is not a source tag, else misc
  BB-2  stem class: a configured pattern, else SAFETY for a P0, else CLINICAL (YORSIE for a Yorsie row)
  BB-3  a full group (3+ rows of one area) is picked; rows by severity; zeros / repo from stem_classes
  BB-4  at most 6 rows
  BB-5  a blocker (SAFETY class or a P0/P1 row) goes first, even alone
  BB-6  no full group: the largest is "short" with the fold / hold words; nothing buildable: "none"
  BB-7  stem_classes: repos.yaml values, else the defaults
  BB-8  load_areas: a missing file is empty; an unknown class or a bad pattern is an error, read as empty
  BB-9  CLI: --bundle prints the counts and the bundle block; --json carries "bundle"; without --bundle no bundle line
"""
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bug_census as bc  # noqa: E402

AREAS = {"areas": [{"name": "medication-orders", "pattern": r"\bMedicationRequest\b|\bmedication\b|\bprescrib"}],
         "classes": [{"class": "DRK", "pattern": r"^SCA-T3-"}, {"class": "ORCH", "pattern": r"\bprefire\b"}]}


def reg(*rows):
    return "# SCA Bug Registry\n## v1-3 — rows (2026-12-19)\n" + "".join(f"- **NEW {i} ({s}) → OPEN.** {t}\n"
                                                                     for i, s, t in rows)


MED3 = [("SCA-MED-A-1", "P3", "the MedicationRequest sig is wrong"), ("SCA-MED-B-1", "P2", "a medication dose row"),
        ("SCA-MED-C-1", "P4", "prescribing note")]


def areas_cfg(tmp_path, d=AREAS):
    p = tmp_path / "bug_areas.yaml"
    p.write_text(yaml.safe_dump(d))
    return bc.load_areas(p)


def pick(text, areas, product="sca"):
    c = bc.census([(product, "SCA_Bug_Registry_v1-3.md", text)])
    return c, bc.bundle(c, areas, bc.stem_classes(None))


def rec(i, text="", sev=3, product="sca"):
    return {"id": i, "text": text, "sev": sev, "product": product, "line": 1}


def test_bb1_area(tmp_path):
    a = areas_cfg(tmp_path)["areas"]
    assert bc.area_of(rec("SCA-X-1", "a MedicationRequest row"), a) == ("medication-orders", '"MedicationRequest"')
    assert bc.area_of(rec("SCA-WIDGET-ONE-1", "nothing"), a) == ("widget", "ID word")
    assert bc.area_of(rec("SCA-T1-T2DRIVER-PW-1"), a) == ("t2driver", "ID word")
    assert bc.area_of(rec("SCA-T3-266-F2"), a) == ("misc", "no area word")
    assert bc.area_of(rec("BUG-S7CORE9-GROQ-KEY-1"), []) == ("groq", "ID word")


def test_bb2_class(tmp_path):
    k = areas_cfg(tmp_path)["classes"]
    assert bc.class_of(rec("SCA-T3-SUMMARY-1"), k) == ("DRK", '"SCA-T3-"')
    assert bc.class_of(rec("SCA-X-1", "the prefire check"), k) == ("ORCH", '"prefire"')
    assert bc.class_of(rec("SCA-X-1", "", sev=0), k) == ("SAFETY", "P0")
    assert bc.class_of(rec("SCA-X-1"), k) == ("CLINICAL", "default")
    assert bc.class_of(rec("BUG-Y-1", product="yorsie"), k) == ("YORSIE", "default")


def test_bb3_full_group(tmp_path):
    c, b = pick(reg(*MED3, ("SCA-WIDGET-ONE-1", "P3", "a widget"), ("SCA-T3-SUMMARY-1", "P3", "T3 F4 summary")),
                areas_cfg(tmp_path))
    assert (b["status"], b["stem_class"], b["area"], b["zeros"], b["repo"]) == \
        ("full", "CLINICAL", "medication-orders", "00", "clinical-mp")
    assert [r["id"] for r in b["rows"]] == ["SCA-MED-B-1", "SCA-MED-A-1", "SCA-MED-C-1"]
    assert {(g["stem_class"], g["area"], g["n"]) for g in b["groups"]} == \
        {("CLINICAL", "medication-orders", 3), ("CLINICAL", "widget", 1), ("DRK", "summary", 1)}
    out = bc.render_bundle(b)
    assert out.startswith("next bundle: CLINICAL `00` → clinical-mp · area medication-orders · 3 row(s) (full")
    assert "SCA-MED-B-1" in out and 'area "medication" · class default' in out
    assert "other areas: DRK/summary 1 · CLINICAL/widget 1" in out


def test_bb4_at_most_six(tmp_path):
    rows = [(f"SCA-MED-N{i}-1", "P3", f"medication row {i}") for i in range(8)]
    _, b = pick(reg(*rows), areas_cfg(tmp_path))
    assert b["status"] == "full" and len(b["rows"]) == 6


def test_bb5_blocker_first(tmp_path):
    _, b = pick(reg(*MED3, ("SCA-LOGIN-BROKEN-1", "P1", "sign-in fails")), areas_cfg(tmp_path))
    assert (b["status"], b["area"], [r["id"] for r in b["rows"]]) == ("blocker", "login", ["SCA-LOGIN-BROKEN-1"])
    assert "blocker:" in bc.render_bundle(b)
    _, b = pick(reg(*MED3, ("SCA-ACK-GAP-1", "P3", "SAFETY a critical ack is lost")),
                areas_cfg(tmp_path, {"areas": AREAS["areas"], "classes": [{"class": "SAFETY", "pattern": r"\bSAFETY\b"}]}))
    assert (b["status"], b["stem_class"], b["zeros"]) == ("blocker", "SAFETY", "0000000")


def test_bb6_short_and_none(tmp_path):
    _, b = pick(reg(*MED3[:2], ("SCA-WIDGET-ONE-1", "P3", "a widget")), areas_cfg(tmp_path))
    assert (b["status"], b["area"], len(b["rows"])) == ("short", "medication-orders", 2)
    out = bc.render_bundle(b)
    assert "short: no area has 3 buildable rows" in out and "hold ~30 min" in out
    _, b = pick("# SCA Bug Registry\n- **SCA-DONE-1 → CLOSED.** done\n", areas_cfg(tmp_path))
    assert b["status"] == "none" and b["rows"] == []
    assert bc.render_bundle(b).startswith("next bundle: none")


def test_bb7_stem_classes(tmp_path):
    p = tmp_path / "repos.yaml"
    p.write_text(yaml.safe_dump({"stem_classes": {"ORCH": {"zeros": "00000", "repos": ["orchestrator"]},
                                                  "CLINICAL": {"zeros": "000", "repos": ["clin2", "x"]}}}))
    z = bc.stem_classes(p)
    assert z["ORCH"] == ("00000", "orchestrator") and z["CLINICAL"] == ("000", "clin2")
    assert z["L"] == ("000000", "clinical-mp")
    assert bc.stem_classes(tmp_path / "missing.yaml") == bc.stem_classes(None)
    assert bc.stem_classes(None)["SAFETY"] == ("0000000", "clinical-mp")


def test_bb8_load_areas_errors(tmp_path):
    assert bc.load_areas(tmp_path / "none.yaml") == {"areas": [], "classes": [], "error": None}
    bad = areas_cfg(tmp_path, {"classes": [{"class": "NOPE", "pattern": "x"}]})
    assert bad["areas"] == [] and bad["classes"] == [] and "unknown stem class NOPE" in bad["error"]
    bad = areas_cfg(tmp_path, {"areas": [{"name": "x", "pattern": "("}]})
    assert bad["areas"] == [] and bad["error"]


def _world(tmp_path):
    k = tmp_path / "kanban"
    k.mkdir()
    (k / "SCA_Bug_Registry_v1-3.md").write_text(reg(*MED3, ("SCA-WIDGET-ONE-1", "P3", "a widget")))
    (tmp_path / "bug_areas.yaml").write_text(yaml.safe_dump(AREAS))
    (tmp_path / "repos.yaml").write_text(yaml.safe_dump({"repos": {}, "stem_classes": {
        "CLINICAL": {"zeros": "00", "repos": ["clinical-mp"]}}}))
    (tmp_path / "queue").mkdir()
    return ["--product", "sca", "--no-git-check", "--no-board-check", "--kanban-dir", str(k),
            "--config", str(tmp_path / "repos.yaml"), "--areas-file", str(tmp_path / "bug_areas.yaml"),
            "--probes-file", str(tmp_path / "none.yaml"), "--queue-dir", str(tmp_path / "queue")]


def test_bb9_cli(tmp_path, capsys):
    args = _world(tmp_path)
    assert bc.main(args) == 0
    plain = capsys.readouterr().out
    assert "next bundle" not in plain and plain.startswith("bug census of SCA_Bug_Registry_v1-3.md")
    assert bc.main(args + ["--bundle"]) == 0
    out = capsys.readouterr().out.split("\n")
    assert out[0] == plain.split("\n")[0] and out[1] == plain.split("\n")[1]
    assert out[2].startswith("next bundle: CLINICAL `00` → clinical-mp · area medication-orders · 3 row(s)")
    assert bc.main(args + ["--bundle", "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["bundle"]["status"] == "full" and [r["id"] for r in d["bundle"]["rows"]][0] == "SCA-MED-B-1"
    assert d["queued"] == []
    assert bc.main(args + ["--json"]) == 0
    assert "bundle" not in json.loads(capsys.readouterr().out)
