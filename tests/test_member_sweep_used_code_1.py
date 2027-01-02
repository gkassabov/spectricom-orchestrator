# filename: tests/test_member_sweep_used_code_1.py
"""MEMBER-SWEEP-USED-CODE-1 (TF-5; George 2027-01-01 10:24 ET "Tf5 pl1 : yes") — the privacy sweep (every live test with a
patient's own login, rule #21) for a file that is on the patients' read path only because the read proxy imports it: it runs
whenever code that the proxy uses is changed, or when that cannot be told; is another part of the file changed alone, the
live files that directly import a changed file run.

  UC-1  the five gates of 2026-12-30 to 31 with 130 or more live files, by their own changes (tests/fixtures/
        member_sweep_used): OG1, OG2, RF1 changed how an order's reason is stored: no sweep; AR1 (gated twice) changed the
        care plan that a patient is given: sweep
  UC-2  a helper of the used function, a helper of the helper, a value it spreads, an import it uses, a top-level statement,
        an export line, a part that writes to what it uses, a shared `let`: sweep
  UC-3  another function, another import, a comment, the order of the parts: no sweep
  UC-4  what cannot be told is a sweep: another form of import, two names in one declaration, broken text, a new file,
        an unknown merge base, an error that nobody expected
  UC-5  a `when` path sweeps as ever, also beside a file whose used code is as it was; the switch and a repo without the key: as before
  UC-6  the shipped clinical-mp key
"""
import subprocess
from pathlib import Path

import pytest
import yaml

import orchestrator
import ts_used_code

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "member_sweep_used"
CMP = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]["clinical-mp"]
PROXY, REASONS = "server/fhir-proxy.ts", "src/lib/clinical/clinician-reasons.ts"
STEPS = "src/lib/clinical/care-plans/member-step-state.ts"
SWEPT = ["sit/integration/member-a.integration.test.ts", "sit/integration/member-b.integration.test.ts"]
NEAR, FAR = "sit/integration/reasons.integration.test.ts", "sit/integration/plain.integration.test.ts"
SITS = {SWEPT[0]: "import { m } from './member-sit-views';\n", SWEPT[1]: "const p = 'Spectricom Member';\n",
        NEAR: "import { storeReasons } from '../../src/lib/clinical/clinician-reasons';\n", FAR: "it('x', () => {});\n"}
PROXY_TEXT = ("import { stripClinicianReasons } from '../src/lib/clinical/clinician-reasons';\n"
              "import { projectCarePlanForMember } from '../src/lib/clinical/care-plans/member-step-state';\n")


class Tree:
    def __init__(self, root, monkeypatch):
        self.root = root
        for v in (orchestrator.SIT_MEMBER_READ_LINKS_VAR, orchestrator.SIT_MEMBER_READ_USED_VAR,
                  orchestrator.SIT_MEMBER_POLICY_LINKS_VAR, orchestrator.RELATED_HELPER_LINKS_VAR):
            monkeypatch.delenv(v, raising=False)
        monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", CMP)
        self.write({PROXY: PROXY_TEXT, REASONS: USED, STEPS: "export const projectCarePlanForMember = 1;\n", **SITS})
        for a in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@t"]):
            self.git(*a)
        self.commit()

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.root), *a], capture_output=True, text=True, check=True).stdout.strip()

    def write(self, files):
        for rel, text in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        self.base = self.git("rev-parse", "HEAD")

    def select(self, *changed, base=None):
        plan = orchestrator.SitPlan(files=list(SITS))
        return orchestrator._sit_related_files(self.root, plan, orchestrator.BranchDiff(base=base or self.base, tip="HEAD",
                                                                                        paths=tuple(changed)))


USED = """// what she may read
import { A_URL } from './urls';
import { other } from './other';

export const KEPT = 1;
const FIELDS = ['a', 'b'];
const ALL = [...FIELDS, 'c'];
let counter = 0;

function clean(x: string): string {
  return ALL.includes(x) ? '' : `${x}/`;
}

/** The proxy's. */
export function stripClinicianReasons(r: { url: string }): string {
  counter += 1;
  return r.url === A_URL ? clean(r.url) : r.url;
}

export async function storeReasons(x: string): Promise<string> {
  return other(x.replace(/[/'"`]/g, ''));
}
"""


@pytest.fixture
def tree(tmp_path, monkeypatch):
    return Tree(tmp_path, monkeypatch)


def sweeps(tree, files, how):
    both = set(SWEPT) <= set(files)
    assert both or not set(SWEPT) & set(files), "all of the sweep or none of it"
    assert ("member-token SIT(s) for a member read-path change" in how) == both and ("no member-token sweep" in how) == (not both)
    return both


# ═══ UC-1 ═══
@pytest.mark.parametrize("build,path,base,swept", [
    ("OG1", REASONS, "clinician-reasons.48682ed3", False), ("OG2", REASONS, "clinician-reasons.a00c9d69", False),
    ("RF1", REASONS, "clinician-reasons.a00c9d69", False), ("AR1R", STEPS, "member-step-state.e6263326", True)])
def test_uc1_the_gates_of_this_session(tree, build, path, base, swept):
    tree.write({path: (FIX / f"{base}.ts.txt").read_text(encoding="utf-8")})
    tree.commit()
    subprocess.run(["git", "-C", str(tree.root), "apply", str(FIX / f"{build}.diff")], check=True)
    files, how = tree.select(path, "src/lib/other.ts")
    assert sweeps(tree, files, how) is swept, how
    if swept:
        assert "used through projectCarePlanForMember" in how and "rule #21, never capped" in how
    else:
        assert files == [NEAR] and "+ 1 that directly import a changed file" in how


# ═══ UC-2 ═══ · UC-3 ═══
def swap(a, b):
    assert USED.count(a) == 1, a
    return USED.replace(a, b)


@pytest.mark.parametrize("after", [
    swap("r.url === A_URL", "r.url !== A_URL"), swap("? '' : `${x}/`", "? x : `${x}/`"), swap("`${x}/`", "`${x}//`"),
    swap("['a', 'b']", "['a']"), swap("import { A_URL } from './urls'", "import { B_URL as A_URL } from './urls'"),
    USED + "register(KEPT);\n", USED + "export { other } from './other';\n", USED + "import './effect';\n",
    swap("  return other(", "  ALL.push(x);\n  return other("), swap("  return other(", "  counter = 5;\n  return other("),
    swap("  return other(", "  FIELDS[0] = x;\n  return other("),
], ids=["itself", "helper", "in-a-template", "spread-by-a-helper", "its-import", "top-level", "export-line", "effect-import",
        "pushes-into-it", "shared-let", "writes-into-it"])
def test_uc2_used_code_sweeps(tree, after):
    tree.write({REASONS: after})
    files, how = tree.select(REASONS)
    assert sweeps(tree, files, how), how


@pytest.mark.parametrize("after", [
    swap("x.replace(/[/'\"`]/g, '')", "x.trim()"), swap("import { other } from './other'", "import { other } from './another'"),
    swap("// what she may read", "// what she may not read"), swap("  counter += 1;\n", "  counter += 1; // once a call\n"),
    swap("export const KEPT = 1;\n", "") + "\nexport const KEPT = 1;\n", USED + "\nexport const NEW = [ALL.length, `${KEPT}`];\n"],
    ids=["another-function", "another-import", "comment", "comment-in-it", "moved", "reads-it"])
def test_uc3_another_part_does_not(tree, after):
    tree.write({REASONS: after})
    files, how = tree.select(REASONS)
    assert not sweeps(tree, files, how) and files == [NEAR], how


# ═══ UC-4 ═══
@pytest.mark.parametrize("proxy", [
    "import * as R from '../src/lib/clinical/clinician-reasons';\n", "import R from '../src/lib/clinical/clinician-reasons';\n",
    "import type { X } from '../src/lib/clinical/clinician-reasons';\n", "import '../src/lib/clinical/clinician-reasons';\n",
    "export { stripClinicianReasons } from '../src/lib/clinical/clinician-reasons';\n",
    "const r = await import('../src/lib/clinical/clinician-reasons');\n",
    PROXY_TEXT + "const late = () => import('../src/lib/clinical/clinician-reasons');\n",
    "import { notThere } from '../src/lib/clinical/clinician-reasons';\n"],
    ids=["whole", "default", "types", "effect", "passed-on", "at-run", "both", "unknown-name"])
def test_uc4_another_form_of_import(tree, proxy):
    tree.write({PROXY: proxy})
    tree.commit()
    tree.write({REASONS: swap("x.replace(/[/'\"`]/g, '')", "x.trim()")})
    files, how = tree.select(REASONS)
    assert sweeps(tree, files, how) and "it cannot be told" in how, how


@pytest.mark.parametrize("more", ["const a = 1, b = 2;\n", "let a, b;\n", "const a = 1; const b = 2;\n", "function f() {\n", "const s = 'x;\n",
                                  "/* no end\n"], ids=["two-names", "two-lets", "one-line", "open", "string", "comment"])
def test_uc4_a_text_that_cannot_be_read(tree, more):
    tree.write({REASONS: USED + more})
    files, how = tree.select(REASONS)
    assert sweeps(tree, files, how) and "it cannot be told" in how, how


def test_uc4_a_new_file_and_an_unknown_base(tree):
    tree.write({REASONS: swap("x.replace(/[/'\"`]/g, '')", "x.trim()")})
    files, how = tree.select(REASONS, base="0" * 40)
    assert sweeps(tree, files, how) and "is not at 0000000" in how
    hit, said = orchestrator._sit_member_read_links(tree.root, list(SITS), {REASONS}, set())
    assert hit == set(SWEPT) and "the merge base is not known" in said


@pytest.mark.parametrize("where", [(ts_used_code, "used"), (ts_used_code, "wanted"), (ts_used_code, "statements"),
                                   (orchestrator, "_member_read_used"), (orchestrator, "_member_read_judged"),
                                   (orchestrator, "_direct_importers")], ids=lambda w: w[1])
def test_uc4_an_error_that_nobody_expected_sweeps(tree, monkeypatch, where):
    """An error in the judging is no answer: the sweep runs (the outer guard alone would have added nothing)."""
    tree.write({REASONS: swap("x.replace(/[/'\"`]/g, '')", "x.trim()")})
    assert orchestrator._sit_member_read_links(tree.root, list(SITS), {REASONS}, set(), tree.base)[0] == {NEAR}

    def odd(*a, **k):
        raise ZeroDivisionError("odd")
    monkeypatch.setattr(*where, odd)
    added, how = orchestrator._sit_member_read_links(tree.root, list(SITS), {REASONS}, set(), tree.base)
    assert added == set(SWEPT) and "it cannot be told: ZeroDivisionError: odd" in how


# ═══ UC-5 ═══ · UC-6 ═══
@pytest.mark.parametrize("path", [PROXY, "server/allowlist.ts", "server/member-guard.ts", "src/lib/release/member-access-policy.ts",
                                  "src/lib/fhir/member-free-text.ts", "docs/portal-read-map.md"])
def test_uc5_the_read_path_itself_sweeps_as_ever(tree, path):
    tree.write({REASONS: swap("x.replace(/[/'\"`]/g, '')", "x.trim()"), path: PROXY_TEXT + "// changed\n"})
    files, how = tree.select(REASONS, path)
    assert sweeps(tree, files, how)


def test_uc5_the_switch_and_the_key(tree, monkeypatch):
    tree.write({REASONS: swap("x.replace(/[/'\"`]/g, '')", "x.trim()")})
    assert not sweeps(tree, *tree.select(REASONS))
    monkeypatch.setenv(orchestrator.SIT_MEMBER_READ_USED_VAR, "off")
    assert sweeps(tree, *tree.select(REASONS))
    monkeypatch.delenv(orchestrator.SIT_MEMBER_READ_USED_VAR)
    links = {k: v for k, v in CMP["sit_member_read_links"].items() if k != "from_used_only"}
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {**CMP, "sit_member_read_links": links})
    assert sweeps(tree, *tree.select(REASONS))


def test_uc6_the_shipped_key():
    assert CMP["sit_member_read_links"]["from_used_only"] is True and CMP["sit_member_read_links"]["from"] == [PROXY]
    assert ts_used_code.used(["stripClinicianReasons"], USED, USED) == (False, "no code changed")
