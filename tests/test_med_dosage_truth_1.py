"""[MED-DOSAGE-TRUTH-1] retro S7-CORE-78 fix 3, George 2026-12-10 15:55 ET "G1-5 Aligned" (G-1).

The SAF-1 escape (12-09): the shared Sig parser stored "twice weekly" as once weekly and "mg/24 hr" as a dose; the
route's tests asserted that the order existed and its text, never the stored dosage. prefire now refuses a brief whose
ALLOWED FILES touch prescribing unless a '## Med-dosage truth test:' line names a test asserting the STORED
doseAndRate + timing + route against the Sig.
  M-1  a prescribing path (a listed glob) with no line ⇒ "MED ❌ MED-DOSAGE-TRUTH", naming the path
  M-2  a named test on the merge target naming doseAndRate, timing, route and the Sig ⇒ passes; one missing ⇒ refused
  M-3  a named test the brief's patch adds is read from the patch's added lines
  M-4  a file that writes MedicationRequest dosage at the merge target is prescribing with no glob naming it
  M-5  not judged: rows below from_row, another repo, test-only routes, PREFIRE_MED_DOSAGE=off (said)
  M-6  fails closed: an unreadable data file refuses a clinical-mp brief; a named path that is not a test, or that is
       nowhere, is refused
  M-7  the shipped data file: from_row 1410 and the code-derived writers (sig-parser, PrescribeWidget, regimens)
A temp git repo stands in for clinical-mp (its `main`); config/repos.yaml, the Kanban and HOME are tmp_path.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

TRUTH = ("it('stores the Sig as said', () => {\n  const mr = write(sig('estradiol 0.0375 mg/24 hr patch twice weekly'));\n"
         "  expect(mr.dosageInstruction[0].doseAndRate[0].rateQuantity.value).toBe(0.0375);\n"
         "  expect(mr.dosageInstruction[0].timing.repeat).toEqual({ frequency: 2, period: 1, periodUnit: 'wk' });\n"
         "  expect(mr.dosageInstruction[0].route.text).toBe('to the skin');\n});\n")
NO_ROUTE = TRUTH.replace("route", "rte")
WRITER = "export async function save(m) { return m.createResource<MedicationRequest>({ resourceType: 'MedicationRequest' }); }\n"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def med(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    files = {"src/lib/clinical/sig-parser.ts": "export const parseSig = 1;\n",
             "src/lib/orders/new-writer.ts": WRITER,
             "src/lib/other/plain.ts": "export const x = 1;\n",
             "src/lib/clinical/__tests__/truth.test.ts": TRUTH,
             "src/lib/clinical/__tests__/no-route.test.ts": NO_ROUTE}
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"
    (tmp_path / "canon").mkdir()
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(tmp_path / "canon"),
                                   "repos": {"clinical-mp": {"project_dir": str(repo), "merge_target": "main"}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_MED_DOSAGE", raising=False)
    data = json.loads((ROOT / "prefire_med_dosage_paths.json").read_text())
    data["prescribing"] = {"clinical-mp": ["src/lib/clinical/sig-parser.ts"]}
    data_file = tmp_path / "med.json"
    data_file.write_text(json.dumps(data))
    monkeypatch.setattr(prefire, "MED_PATHS", data_file)
    (tmp_path / "_eos").mkdir()

    def brief(allowed, line=None, row=1410, repo_name="clinical-mp", extra=""):
        p = tmp_path / f"b{row}.md"
        p.write_text(f"#!queue model=m effort=high repo={repo_name}\n\n# X\n\n## Kanban: SCP_Kanban row {row}\n"
                     + (f"## Med-dosage truth test: {line}\n" if line else "") + extra
                     + "\n## ALLOWED FILES\n" + "".join(f"- `{a}`\n" for a in allowed) + "\n## RULE #8\nNone.\n")
        return p
    brief.tmp, brief.data_file = tmp_path, data_file
    return brief


class TestM1NoLine:
    def test_a_prescribing_path_with_no_line_is_refused_with_the_rule_id(self, med):
        out = prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"]))
        assert len(out) == 1 and out[0].startswith("MED ❌ MED-DOSAGE-TRUTH — ALLOWED FILES touch prescribing "
                                                   "(src/lib/clinical/sig-parser.ts)"), out
        assert "STORED doseAndRate + timing + route against the Sig" in out[0]

    def test_the_refusal_reaches_check_and_report(self, med, capsys):
        b = med(["src/lib/clinical/sig-parser.ts"])
        assert any(f.startswith("MED ❌ MED-DOSAGE-TRUTH") for f in prefire.check(b))
        assert prefire.report(b) is False
        assert "MED ❌ MED-DOSAGE-TRUTH" in capsys.readouterr().out


class TestM2OnTarget:
    def test_a_test_naming_all_four_on_main_passes(self, med):
        b = med(["src/lib/clinical/sig-parser.ts", "src/lib/clinical/__tests__/truth.test.ts"],
                line="`src/lib/clinical/__tests__/truth.test.ts`")
        assert prefire.med_dosage_problems(b) == []
        assert prefire.med_dosage_summary(b).startswith("MED-DOSAGE-TRUTH — prescribing paths src/lib/clinical/sig")

    def test_a_test_with_no_route_is_refused_naming_what_it_misses(self, med):
        out = prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"],
                                              line="src/lib/clinical/__tests__/no-route.test.ts"))
        assert len(out) == 1 and "never names route" in out[0] and "the merge target" in out[0], out

    def test_every_named_test_is_judged(self, med):
        out = prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"], line=(
            "src/lib/clinical/__tests__/truth.test.ts, src/lib/clinical/__tests__/no-route.test.ts")))
        assert len(out) == 1 and "no-route.test.ts" in out[0]


class TestM3Patch:
    def test_a_new_test_is_read_from_the_patch_the_brief_names(self, med):
        patch = med.tmp / "_eos" / "r.patch"
        body = "".join("+" + l + "\n" for l in TRUTH.splitlines())
        patch.write_text("diff --git a/src/lib/clinical/__tests__/new-truth.test.ts b/src/lib/clinical/__tests__/"
                         "new-truth.test.ts\nnew file mode 100644\n--- /dev/null\n+++ b/src/lib/clinical/__tests__/"
                         f"new-truth.test.ts\n@@ -0,0 +1,{len(TRUTH.splitlines())} @@\n{body}")
        b = med(["src/lib/clinical/sig-parser.ts", "src/lib/clinical/__tests__/new-truth.test.ts"],
                line="src/lib/clinical/__tests__/new-truth.test.ts", extra="## G-LINES patch: `~/_eos/r.patch`\n")
        assert prefire.med_dosage_problems(b) == []
        patch.write_text(patch.read_text().replace("route", "rte"))
        out = prefire.med_dosage_problems(b)
        assert len(out) == 1 and "the lines this route's patch adds" in out[0] and "never names route" in out[0]


class TestM4WriterMarker:
    def test_a_medication_request_writer_on_main_is_prescribing_without_a_glob(self, med):
        out = prefire.med_dosage_problems(med(["src/lib/orders/new-writer.ts"]))
        assert len(out) == 1 and "src/lib/orders/new-writer.ts (writes MedicationRequest dosage" in out[0], out

    def test_a_plain_file_is_not(self, med):
        assert prefire.med_dosage_problems(med(["src/lib/other/plain.ts", "src/lib/other/new-file.ts"])) == []


class TestM5NotJudged:
    def test_rows_below_from_row_are_grandfathered(self, med):
        assert prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"], row=1409)) == []

    def test_another_repo_is_not_judged(self, med):
        assert prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"], repo_name="orchestrator")) == []

    def test_a_tests_only_route_is_not_judged(self, med):
        assert prefire.med_dosage_problems(med(["src/lib/clinical/__tests__/truth.test.ts"])) == []

    def test_the_kill_switch_skips_it_and_report_says_so(self, med, monkeypatch, capsys):
        monkeypatch.setenv("PREFIRE_MED_DOSAGE", "off")
        b = med(["src/lib/clinical/sig-parser.ts"])
        assert prefire.med_dosage_problems(b) == []
        prefire.report(b)
        assert "PREFIRE_MED_DOSAGE=off — MED (MED-DOSAGE-TRUTH" in capsys.readouterr().out


class TestM6FailsClosed:
    def test_an_unreadable_data_file_refuses_a_clinical_mp_brief(self, med):
        med.data_file.write_text("{not json")
        out = prefire.med_dosage_problems(med(["src/lib/other/plain.ts"]))
        assert len(out) == 1 and "fails closed" in out[0]
        assert prefire.med_dosage_problems(med(["x.py"], repo_name="orchestrator")) == []

    def test_a_named_path_that_is_not_a_test_is_refused(self, med):
        out = prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"], line="src/lib/other/plain.ts"))
        assert len(out) == 1 and "is not a test file" in out[0]

    def test_a_named_test_that_is_nowhere_is_refused(self, med):
        out = prefire.med_dosage_problems(med(["src/lib/clinical/sig-parser.ts"],
                                              line="src/lib/clinical/__tests__/missing.test.ts"))
        assert len(out) == 1 and "neither added by a patch the brief names nor on clinical-mp's merge target" in out[0]


class TestM7ShippedData:
    def test_the_shipped_file_names_the_code_derived_writers_and_from_row(self):
        data = json.loads((ROOT / "prefire_med_dosage_paths.json").read_text())
        assert data["from_row"] == 1410
        globs = data["prescribing"]["clinical-mp"]
        for p in ("src/lib/clinical/sig-parser.ts", "src/components/medications/PrescribeWidget.tsx",
                  "src/lib/orders/medication-regimens.ts", "src/lib/clinical/med-reconciliation/actions.ts"):
            assert p in globs, p
        assert data["required_terms"] == ["doseAndRate", "timing", "route", "sig"]
