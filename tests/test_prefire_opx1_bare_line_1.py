# filename: tests/test_prefire_opx1_bare_line_1.py
"""[PREFIRE-OPX1-BARE-LINE-1] Kanban 1312 — OPX-1's refusal of a bare 'none' / 'n/a' Operability line names the fix
(">= 3 words of reason after none/n/a"), not only the rule. Recurring authoring miss: 1299 and 1302 were each refused
at prefire on "Telemetry: none new." before their first fire.
  B1 "Telemetry: none new." → refused, the line names the label, the answer and the FIX.
  B2 a bare 'n/a' on another label → the same FIX.
  B3 a missing section or an empty line (no none/n/a) → no FIX text (it would not be the fix); a reasoned 'none' passes.
"""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prefire  # noqa: E402

FIVE = ("## Operability & safety\n"
        "- **Telemetry:** each new assertion prints one line per brief in prefire output and the fire log.\n"
        "- **Failure mode + degraded path:** an unreadable input fails closed, said on the line.\n"
        "- **Rollback / kill switch:** `PREFIRE_OPEX=off`; revert = one commit.\n"
        "- **Agent permissions (Rule of Two):** n/a — deterministic code, no agent runtime change.\n"
        "- **PHI & protected paths:** none — reads brief text and canon file names only.\n\n")
FIX = "FIX: write >= 3 words of reason after none/n/a on that line"


@pytest.fixture(autouse=True)
def canon(tmp_path, monkeypatch):
    d = tmp_path / "canon"
    d.mkdir()
    (d / "SCP_Kanban_v0-1.md").write_text("| # | Item | State |\n|---|---|---|\n| 1312 | x | READY |\n")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(d), "repos": {}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.delenv("PREFIRE_OPEX", raising=False)


def opx1(tmp_path, opex: str) -> prefire.OpexVerdict:
    p = tmp_path / "b.md"
    p.write_text("# X-1 — fixture\n\n## Kanban: SCP_Kanban row 1312\n\n" + opex + "## STOP\n(a) x.\n", encoding="utf-8")
    return prefire.check_operability(p)


def test_B1_bare_telemetry_none_new_names_the_fix(tmp_path):
    v = opx1(tmp_path, FIVE.replace("each new assertion prints one line per brief in prefire output and the fire log.",
                                    "none new."))
    assert not v.ok
    assert "Telemetry: 'none new.' with no reason (≥ 3 words after it)" in v.line
    assert FIX in v.line and "'none new.' alone is one word, not a reason" in v.line


def test_B2_bare_na_on_another_label_names_the_fix(tmp_path):
    v = opx1(tmp_path, FIVE.replace("n/a — deterministic code, no agent runtime change.", "n/a"))
    assert not v.ok and "Agent permissions: 'n/a' with no reason" in v.line and FIX in v.line


def test_B3_no_fix_text_where_it_is_not_the_fix_and_a_reasoned_none_passes(tmp_path):
    assert FIX not in opx1(tmp_path, "").line
    assert FIX not in opx1(tmp_path, FIVE.replace("- **Telemetry:**", "- **Telemetry:** \n- **Other:**")).line
    assert opx1(tmp_path, FIVE).ok
