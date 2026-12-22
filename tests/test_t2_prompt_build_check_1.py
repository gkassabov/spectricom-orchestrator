"""[T2-PROMPT-BUILD-CHECK-1] retro S7-CORE-78 fix 2, George 2026-12-10 15:55 ET "G1-5 Aligned" (G-1); D-S7CORE78-03.

12-09: four T2 hand-overs blocked in one afternoon (≈ 3.5 George-hours) — the prompt named a visit type, medicines and
regimens the build did not have. scripts/t2_prompt_check.py exits 0 only when every thing the prompt names is in the
build source (at the build's commit) and the dev store; "ready" is said only on exit 0.
  T-1  every entry found + everything named covered ⇒ exit 0, READY
  T-2  a label / visit type / medicine / regimen not in the build source ⇒ exit 1 (the J2 case: estradiol not built)
  T-3  a store fact / count / plan / login that does not hold ⇒ exit 1
  T-4  coverage: a quoted text, a <Type>/<id>, an email, a medicine-looking phrase or "visit type" that no entry
       covers ⇒ exit 1
  T-5  not judged ⇒ exit 2, never 0: no BUILD CHECK section, a ref that is no commit, a store in another project
       (nothing read), --no-store with store entries
  T-6  read-only: the source is read at the ref (never the working tree); the store gets one token POST, then GET only
A temp git repo stands in for clinical-mp; a fake store answers the FHIR reads. No network.
"""
import io
import json
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import t2_prompt_check as t2  # noqa: E402

LENA = "1308c5e1-aaaa-bbbb-cccc-0123456789ab"
PLAN = "HRT — menopausal hormone therapy (female, 12-month)"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def src(tmp_path):
    repo = tmp_path / "cmp"
    files = {"src/lib/encounter/encounter-type.ts":
             "  { code: 'longevity-initial', display: 'Longevity initial consultation', bookedWithIntake: true },\n",
             "src/components/Home.tsx": "<h1>Good {part}, Dr. {name}</h1>\n<button>Start visit</button>\n",
             "src/lib/orders/medication-regimens.ts": "export const MHT = ['micronized progesterone 200 mg'];\n",
             "src/lib/__tests__/only-in-a-test.test.ts": "it('Estradiol patch', () => {});\n"}
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    (repo / "src/components/Home.tsx").write_text("<button>Only in the working tree</button>\n")   # never read
    return t2.Source(repo, git(repo, "rev-parse", "HEAD"))


class FakeStore:
    def __init__(self, project=t2.DEV_PROJECT):
        self._project, self.paths = project, []
        self.data = {f"Patient/{LENA}": {"resourceType": "Patient", "id": LENA, "name": [{"family": "Hartwell"}],
                                         "extension": [{"valueString": "sulfa drugs (rash)"}]}}

    def project(self):
        return self._project

    def get(self, path):
        self.paths.append(path)
        if path in self.data:
            return self.data[path]
        rtype, _, q = path.partition("?")
        qs = dict(urllib.parse.parse_qsl(q))
        if rtype == "PlanDefinition":
            ok = qs.get("title:contains", "").lower() in PLAN.lower()
            return {"entry": [{"resource": {"title": PLAN}}] if ok else []}
        if rtype == "Practitioner":
            return {"total": 1 if qs.get("email") == "sit-chen-park@spectricom.local" else 0}
        if rtype == "MedicationRequest":
            return {"total": 0}
        return None


GOOD = f"""# T2 prompt

## A · Before the run
2. Lena Hartwell on dev: Patient/{LENA}. Plan "{PLAN}".

## BUILD CHECK
- label: "Good …, Dr. …"
- label: "Start visit" | "Begin visit"
- visit-type: "Longevity initial consultation"
- regimen: "micronized progesterone 200 mg"
- plan: "{PLAN}"
- fact: Patient/{LENA} name.0.family = "Hartwell"
- fact: Patient/{LENA} contains "sulfa"
- count: MedicationRequest?subject=Patient/{LENA}&status=active == 0
- login: sit-chen-park@spectricom.local
- typed: "Starting menopausal hormone therapy today."

=====
Sign in as sit-chen-park@spectricom.local. Quote the "Good …, Dr. …" line. Press "Start visit"; if the app asks for a
visit type, choose "Longevity initial consultation". Order micronized progesterone 200 mg at bedtime. Type
"Starting menopausal hormone therapy today."
=====
"""


class TestT1Ready:
    def test_every_entry_found_and_everything_covered_is_exit_0(self, src):
        code, lines = t2.check(GOOD, src, FakeStore())
        assert code == 0, "\n".join(lines)
        assert lines[-1].startswith("READY — every named thing is in the build and the dev store")
        vt = next(l for l in lines if l.startswith("✅ visit-type"))
        assert "bookedWithIntake: true" in vt, "the visit type's source line is shown: its gates are visible"


class TestT2Source:
    def test_a_medicine_the_build_does_not_have_is_exit_1(self, src):
        text = GOOD.replace('- typed:', '- medicine: "estradiol patch"\n- typed:')
        code, lines = t2.check(text, src, FakeStore())
        assert code == 1 and any(l.startswith("❌ medicine 'estradiol patch' — not in the build source") for l in lines)
        assert lines[-1].startswith("NOT READY — 1 missing or uncovered; do not say ready")

    def test_a_test_file_is_not_the_build(self, src):
        code, _ = t2.check(GOOD.replace('- typed:', '- medicine: "Estradiol patch"\n- typed:'), src, FakeStore())
        assert code == 1

    def test_the_working_tree_is_never_read(self, src):
        code, lines = t2.check(GOOD.replace('"Begin visit"', '"Only in the working tree"')
                               .replace('"Start visit" |', '"Nope" |'), src, FakeStore())
        assert code == 1 and any(l.startswith("❌ label 'Nope' | 'Only in the working tree'") for l in lines)

    def test_a_wrong_visit_type_is_exit_1(self, src):
        code, _ = t2.check(GOOD.replace('visit-type: "Longevity initial consultation"',
                                        'visit-type: "Longevity follow-up"')
                           .replace('choose "Longevity initial consultation"', 'choose "Longevity follow-up"'),
                           src, FakeStore())
        assert code == 1


class TestT3Store:
    @pytest.mark.parametrize("old,new", [
        ('name.0.family = "Hartwell"', 'name.0.family = "Marsh"'),
        ('contains "sulfa"', 'contains "penicillin"'),
        ("&status=active == 0", "&status=active >= 2"),
        ("login: sit-chen-park@spectricom.local", "login: nobody@spectricom.local"),
    ])
    def test_a_store_entry_that_does_not_hold_is_exit_1(self, src, old, new):
        text = GOOD.replace(old, new).replace("Sign in as sit-chen-park@spectricom.local.",
                                              "Sign in as nobody@spectricom.local." if "nobody" in new else
                                              "Sign in as sit-chen-park@spectricom.local.")
        code, lines = t2.check(text, src, FakeStore())
        assert code == 1, "\n".join(lines)

    def test_a_plan_that_is_not_there_is_exit_1(self, src):
        code, lines = t2.check(GOOD.replace(f'- plan: "{PLAN}"', '- plan: "HRT — male TRT"'), src, FakeStore())
        assert code == 1 and any(l.startswith("❌ plan HRT — male TRT") for l in lines)


class TestT4Coverage:
    @pytest.mark.parametrize("extra,what", [
        ('Then press "Sign the note".', 'quoted "Sign the note"'),
        ("Open CarePlan/abcdef12.", "reference CarePlan/abcdef12"),
        ("Ask ma-pilot@spectricom.local.", "email ma-pilot@spectricom.local"),
        ("She takes melatonin 3 mg.", "medicine-like 'She takes melatonin 3 mg'"),
    ])
    def test_a_named_thing_no_entry_covers_is_exit_1(self, src, extra, what):
        code, lines = t2.check(GOOD.replace("=====\n\"Starting", "=====\n\"Starting").replace(
            "therapy today.\"\n=====", "therapy today.\" " + extra + "\n====="), src, FakeStore())
        assert code == 1 and any(what in l for l in lines if l.startswith("❌ named in the prompt")), "\n".join(lines)

    def test_visit_type_words_need_a_visit_type_entry(self, src):
        code, lines = t2.check(GOOD.replace('- visit-type: "Longevity initial consultation"\n', '- label: '
                                            '"Longevity initial consultation"\n'), src, FakeStore())
        assert code == 1 and any('"visit type" with no visit-type entry' in l for l in lines)


class TestT5NotJudged:
    def test_no_build_check_section_is_exit_2(self, src):
        code, lines = t2.check("# T2\n=====\nDo things.\n=====\n", src, FakeStore())
        assert code == 2 and "no `## BUILD CHECK` section" in lines[0]

    def test_no_store_with_store_entries_is_exit_2_never_0(self, src):
        code, lines = t2.check(GOOD, src, None)
        assert code == 2 and lines[-1].startswith("NOT JUDGED")

    def test_a_ref_that_is_no_commit_is_exit_2(self, src, tmp_path, capsys):
        p = tmp_path / "p.md"
        p.write_text(GOOD)
        assert t2.main([str(p), "--source", str(src.path), "--ref", "deadbeef", "--no-store"]) == 2
        assert "is not a commit" in capsys.readouterr().out

    def test_a_store_in_another_project_is_refused_and_nothing_is_read(self, src, tmp_path, capsys):
        p = tmp_path / "p.md"
        p.write_text(GOOD)
        fake = FakeStore(project="b1d4ae5e-pilot")
        assert t2.main([str(p), "--source", str(src.path), "--ref", src.ref],
                       store_factory=lambda *a: fake) == 2
        assert "not the dev project" in capsys.readouterr().out and fake.paths == []

    def test_the_cli_passes_with_the_dev_project(self, src, tmp_path, capsys, monkeypatch):
        monkeypatch.setenv("T2_PROMPT_WALK", "off")          # TP1-G1: this test judges the older rules only
        p = tmp_path / "p.md"
        p.write_text(GOOD)
        assert t2.main([str(p), "--source", str(src.path), "--ref", src.ref, "--json"],
                       store_factory=lambda *a: FakeStore()) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["exit"] == 0 and out["lines"][-1].startswith("READY")

    def test_the_build_ref_comes_from_build_info(self, src, tmp_path):
        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        assert t2.build_sha("http://x:3004", opener=lambda url, timeout=0: R(json.dumps(
            {"sha": src.ref}).encode())) == src.ref
        assert t2.build_sha("http://x:3004", opener=lambda url, timeout=0: (_ for _ in ()).throw(OSError())) is None


class TestT6ReadOnly:
    def test_the_store_posts_only_the_token_and_gets_the_rest(self):
        seen = []

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=0):
            seen.append((req.get_method(), req.full_url))
            if req.full_url.endswith("oauth2/token"):
                return R(b'{"access_token": "t"}')
            if req.full_url.endswith("auth/me"):
                return R(json.dumps({"project": {"reference": "Project/" + t2.DEV_PROJECT}}).encode())
            return R(b'{"resourceType": "Patient"}')
        s = t2.Store("http://localhost:8103", "cid", "sec", opener=opener)
        assert s.project() == t2.DEV_PROJECT
        s.get("Patient/x")
        assert [m for m, u in seen] == ["POST", "GET", "GET"] and seen[0][1].endswith("oauth2/token")
