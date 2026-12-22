"""The two tester prompts of 2026-12-22 and the synthetic records they name, copied read-only (no live store in a test)."""
import json
import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import t2_prompt_check as t2  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "t2_prompts_20261222"
PILOT_PROMPT, DEV_PROMPT = FIX / "pilot-c94588ce.md", FIX / "dev-507b5bbc.md"
PILOT_BUILD = "c94588ce0018e81bd85f0c37e8bd8685c7cc1d1b"
DEV_BUILD = "507b5bbcdcc1654c6cf7e633700be349efde6dc0"
BIRKELAND = "Patient/abfdd5da-ab36-434d-828f-74501aae2e04"
BIRKELAND_VISIT = "Encounter/05ea2bbd-e28a-4329-b0f6-11f11f432d98"
CALDER, BRENNAN = "Patient/c0d3dd09-08a6-4571-ae9f-ffa77ccca307", "Patient/eb345032-29c4-485c-bafe-ad8ee7a1ff23"


class Records:
    """A store that answers GETs from copied records: <Type>/<id>, and <Type>?subject= / ?email= / ?identifier= searches."""

    def __init__(self, name: str, label=None):
        self.data = json.loads((FIX / name).read_text(encoding="utf-8"))
        self.paths = []
        if label:
            self.label = label

    def project(self):
        return t2.DEV_PROJECT

    def get(self, path):
        self.paths.append(path)
        rtype, _, q = path.partition("?")
        if not q:
            return self.data.get(path)
        qs = dict(urllib.parse.parse_qsl(q))
        if "email" in qs or "identifier" in qs:
            return {"total": 0}
        rows = [r for r in self.data.values() if r["resourceType"] == rtype
                and (r.get("subject") or {}).get("reference") == qs.get("subject")]
        rows.sort(key=lambda r: r.get("effectiveDateTime") or "", reverse=True)
        return {"total": len(rows), "entry": [{"resource": r} for r in rows]}


def judge(prompt: Path, store, build: str, text=None, base=None):
    """(exit code, report lines) with both new rules on; no build source (labels are 1413's own tests)."""
    return t2.check(text or prompt.read_text(encoding="utf-8"), None, store, values_rule=True,
                    walk={"build": build, "base": base or FIX})


def refusals(lines, *words):
    return [ln for ln in lines if ln.startswith("❌") and all(re.search(re.escape(w), ln) for w in words)]
