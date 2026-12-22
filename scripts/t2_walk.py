#!/usr/bin/env python3
# filename: scripts/t2_walk.py
"""[T2-WALK-1] Walk a tester prompt's steps on a TWIN of its patient before George gets it; write the proof the checker reads.

Why (George 2026-12-22 13:12 ET, S7-CORE-93: "you've messed up the last multiple T prompts - why? can't you improve and
be less slopy?"): on 12-22 two prompts sent the tester to a "General plan" box that a visit with a booked reason does not
have, and to "pick the first diagnosis it offers" where none was offered. The words were in the build; nobody had looked at
the screen. Minutes, not a rehearsal (George 2026-12-09): only the prompt's own press / choose / type steps.

  python3 scripts/t2_walk.py <prompt.md> --plan [--patient Patient/<id>] > steps.json      the prompt's steps, in order
  python3 scripts/t2_walk.py <prompt.md> --twin Patient/<id> --steps steps.json [--app http://localhost:3004]
                             [--patient Patient/<id>] [--no-write]

The author fills in the navigation between the steps. steps.json is one list, done in order; an item is either
  {"step": "A5 General plan", "value": "words to type"}   a step of the prompt (key = check id + its name). The walk finds
        the control BY THE PROMPT'S WORDS on the screen in front of it, then presses / fills / selects it. Also:
        "near": "ApoB" (the row or card), "nth": 1, "sel": "<css>" (a step the prompt names in words only: "the first
        diagnosis it offers"), "names": ["Discontinue"] (the same), "ms": wait after it, "look": true (find it, do not
        press it), "if_shown": true (an "if …" step: looked for, and recorded "not shown" when its condition never arose)
  {"op": "goto", "path": "/Patient/{twin}/encounter/{visit}"}   or any op of scripts/pilot_t1_driver.mjs (click, waittext,
        press, wait, reload, …); {twin} and {visit} are the twin's patient and visit ids

It writes <prompt>.<twin 8>.walk.json (the record) and, in the prompt's BUILD CHECK, one `- walk-proof:` and one
`- walked:` line per step found (--no-write prints them). scripts/t2_prompt_check.py refuses the prompt without them.

Writes only on the twin. Refused before the browser starts: a twin that is a patient of the prompt, that carries no
synthetic run tag, whose provider is not a synthetic clinician, or that names Dr K's accounts; another GP, visit type,
booked reason or start status than the prompt's patient, other problems or medicines; an app that is neither :3004 nor the pilot; the pilot while FREEZE-PILOT
exists. While it runs: the browser lets no write out that names another patient, a page of any other patient stops it, and on a settings page (/admin, /settings) controls are looked
at, never pressed (a setting covers the practice, not the twin). The browser is pilot_t1's own (its driver, its synthetic
login); the password is never printed.
Exit: 0 every step of the prompt for that patient found · 1 a step not found, or left out · 2 refused or unusable, nothing walked.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import t2_prompt_check as t2  # noqa: E402

EXIT_OK, EXIT_MISSING, EXIT_REFUSED = 0, 1, 2
RUN_TAG = "https://spectricom.com/sca/sit-run"
SYNTH_ID = "urn:spectricom:synth"
SETTINGS = ("/admin", "/settings")
FREEZE_PILOT = "~/scp-review/FREEZE-PILOT"
DEV_TREES = "~/scp-review"
DRIVER_PORT = 7796                                # not the pilot T1's 7786, not the :3004 driver's 7791
_PAGE_PATIENT = re.compile(r"/(?:patient|portal-preview)/([0-9a-f]{8}-[0-9a-f-]{27})", re.IGNORECASE)


class Refused(Exception):
    pass


# ── who may be walked on ────────────────────────────────────────────────────────────────────────────────────────────
def chart(store, patient: str) -> dict:
    """What the screens show differently per patient: sex, active problems, active medicines, the results on file."""
    def rows(rtype, key):
        b = store.get("%s?%s=%s&_count=500" % (rtype, key, patient)) or {}
        return [x["resource"] for x in b.get("entry", []) if "resource" in x]

    def words(c):
        c = c or {}
        return (c.get("text") or (c.get("coding") or [{}])[0].get("display") or "").lower()
    status = lambda r: ((r.get("clinicalStatus") or {}).get("coding") or [{}])[0].get("code") or "active"  # noqa: E731
    return {"sex": (store.get(patient) or {}).get("gender"),
            "problems": sorted({words(r.get("code")) for r in rows("Condition", "subject") if status(r) == "active"}),
            "medicines": sorted({words(r.get("medicationCodeableConcept")) for r in rows("MedicationRequest", "subject")
                                 if r.get("status") == "active"}),
            "results": sorted({words(r.get("code")) for r in rows("Observation", "subject") if r.get("valueQuantity")})}


def _differs(what: str, twin, real) -> str:
    if not isinstance(twin, list):
        return "%s %s, the patient's %s" % (what, twin, real)
    return "%s — only the patient has %s, only the twin %s" % (what, sorted(set(real) - set(twin)) or "none",
                                                              sorted(set(twin) - set(real)) or "none")


def visit_of(store, entries: list[dict], patient: str) -> tuple[dict, str]:
    """(the prompt's visit of that patient, the start status the prompt states): its first `fact: Encounter/<id>`."""
    for e in entries:
        m = t2._FACT.match(e["values"][0]) if e["kind"] == "fact" else None
        if m and m.group("ref").startswith("Encounter/"):
            enc = store.get(m.group("ref"))
            if enc and t2.owner_of(enc) == patient:
                return enc, m.group("value") if m.group("path") == "status" else enc.get("status")
    raise Refused("the prompt names no visit of %s (`- fact: Encounter/<id> status = \"planned\"`)" % patient)


def judge_twin(store, entries: list[dict], twin: str, patient: Optional[str] = None) -> dict:
    """{"twin", "twin_of", "encounter", "encounter_of", "owner"} or Refused: before anything is opened or written."""
    own = list(t2.own_patients(entries))
    if not own:
        raise Refused("the prompt has no `- fact: Patient/<id>` entry: whose twin?")
    if patient and patient not in own:
        raise Refused("%s is no patient of this prompt" % patient)
    if not patient and len(own) > 1:
        raise Refused("the prompt has %d patients: name one with --patient" % len(own))
    patient = patient or own[0]
    if not re.fullmatch(r"Patient/[\w-]+", twin) or twin in own:
        raise Refused("%s is a patient of the prompt, not a twin" % twin)
    pat, real = store.get(twin), store.get(patient)
    if not pat or not real:
        raise Refused("%s is not in the store" % (twin if not pat else patient))
    if t2.refused_owner(pat):
        raise Refused("%s is a patient of Practitioner/%s (Dr K): never walked on" % (twin, t2.refused_owner(pat)))
    if not any(t.get("system") == RUN_TAG for t in (pat.get("meta") or {}).get("tag") or []):
        raise Refused("%s carries no synthetic run tag" % twin)
    owners = t2.owners_of(pat)
    if len(owners) != 1 or owners != t2.owners_of(real):
        raise Refused("%s has the provider %s, the prompt's patient has %s" % (twin, owners, t2.owners_of(real)))
    gp = store.get(owners[0]) or {}
    if not any(str(i.get("system") or "").startswith(SYNTH_ID) for i in gp.get("identifier") or []) \
            and owners[0] != getattr(store, "cfg", {}).get("owner"):
        raise Refused("%s is not a synthetic clinician" % owners[0])
    enc, status = visit_of(store, entries, patient)
    b = store.get("Encounter?subject=%s&_count=100" % twin) or {}
    mine = [x["resource"] for x in b.get("entry", []) if t2.visit_facts(x["resource"]) == t2.visit_facts(enc)]
    fit = [x for x in mine if x.get("status") == status]
    if not fit:
        raise Refused("%s has no %s visit like %s (%s); its own: %s" % (
            twin, status, enc.get("id"), json.dumps(t2.visit_facts(enc)), [x.get("status") for x in mine] or "none"))
    if t2.refused_owner(fit[0]):
        raise Refused("the twin's visit names Dr K's account")
    a, b = chart(store, patient), chart(store, twin)
    if a != b:
        raise Refused("the twin's chart differs from the patient's: %s" % "; ".join(_differs(k, b[k], a[k])
                                                                                     for k in a if a[k] != b[k])[:600])
    return {"twin": twin, "twin_of": patient, "encounter": "Encounter/" + fit[0]["id"],
            "encounter_of": "Encounter/" + enc["id"], "owner": owners[0]}


# ── the prompt's steps ──────────────────────────────────────────────────────────────────────────────────────────────
def steps_for(rest: str, entries: list[dict], patient: str) -> list[dict]:
    """The prompt's steps in the checks about that patient."""
    own, texts = t2.own_patients(entries), dict(t2.prompt_checks(rest))
    return [s for s in t2.prompt_steps(rest) if patient in t2.check_patients(texts.get(s["check"], ""), own)]


def plan(steps: list[dict]) -> list[dict]:
    out: list[dict] = [{"op": "goto", "path": "/Patient/{twin}/encounter/{visit}"}]
    for s in steps:
        item = {"step": ("%s %s" % (s["check"], s["names"][0])).strip()}
        if not s["quoted"]:
            item["sel" if s["kind"] != "type" else "names"] = "FILL IN" if s["kind"] != "type" else ["FILL IN"]
        if s["kind"] == "type":
            item["value"] = "FILL IN"
        if s["if"]:
            item["if_shown"] = True
        out += [item] * max(1, s["times"])
    return out


def find_step(steps: list[dict], key: str) -> Optional[dict]:
    m = re.match(r"^(?:([A-Z]\d{1,2})\s+)?(.+)$", key.strip())
    want = t2.step_key(m.group(1) or "", m.group(2)) if m else None
    return next((s for s in steps for n in s["names"] if t2.step_key(s["check"], n) == want), None)


# ── the walk ────────────────────────────────────────────────────────────────────────────────────────────────────────
def walk(steps: list[dict], items: list[dict], who: dict, op: Callable, clock: Callable = datetime.now) -> list[dict]:
    """Do the items in order; [{check, name, kind, found, control, on_screen, path, …}] for the ones that are steps."""
    twin, visit = who["twin"].split("/")[1], who["encounter"].split("/")[1]
    out: list[dict] = []
    path = ""

    held = op({"op": "onlypatient", "id": twin})
    if not held.get("ok"):
        raise Refused("the browser cannot be held to the twin: %s" % (held.get("error") or "no answer"))

    def at(res: dict) -> None:
        nonlocal path
        url = res.get("after") or res.get("url")
        if url:
            path = urlparse(url).path
        other = [p for p in _PAGE_PATIENT.findall(path) if p.lower() != twin.lower()]
        if other:
            raise Refused("the browser is on another patient's page (%s): stopped" % path)

    for item in items:
        if "op" in item:
            cmd = {k: v.replace("{twin}", twin).replace("{visit}", visit) if isinstance(v, str) else v
                   for k, v in item.items()}
            if cmd["op"] in ("uilogin", "newctx", "onlypatient"):
                raise Refused("op %s: the walk signs in itself and holds the browser to the twin" % cmd["op"])
            others = [p for p in _PAGE_PATIENT.findall(str(cmd.get("path") or "")) if p.lower() != twin.lower()]
            if others:
                raise Refused("a goto to another patient's page (%s)" % cmd["path"])
            if path.startswith(SETTINGS) and cmd["op"] not in ("goto", "wait", "waittext", "waitsel", "text", "look") \
                    and not (cmd["op"] == "click" and cmd.get("role") in ("tab", "link")):
                raise Refused("op %s on the settings page %s: it would change the practice, not the twin" % (cmd["op"], path))
            res = op(cmd)
            if res.get("error") and not item.get("optional"):
                out.append({"op": cmd["op"], "found": False, "why": str(res["error"])[:200], "path": path})
            at(res)
            at(op({"op": "text", "max": 1}))
            continue
        st = find_step(steps, str(item.get("step") or ""))
        if st is None:
            raise Refused("%r is no step of the prompt for this patient (see --plan)" % item.get("step"))
        names = st["names"] if st["quoted"] else list(item.get("names") or [])
        if not names and not item.get("sel"):
            raise Refused("step %r: the prompt names no control, so give its \"sel\" or \"names\"" % item["step"])
        look = bool(item.get("look")) or path.startswith(SETTINGS)
        cmd = {"op": "control", "kind": st["kind"], "names": names, "near": item.get("near") or "", "look": look,
               "sel": item.get("sel") or "", "nth": item.get("nth") or 0, "ms": item.get("ms") or 1500}
        if "value" in item:
            cmd["value"] = item["value"]
        res = op(cmd)
        name = next((n for n in st["names"] if t2.step_key(st["check"], n) == t2.step_key(
            st["check"], re.sub(r"^[A-Z]\d{1,2}\s+", "", item["step"].strip()))), st["names"][0])
        if st["quoted"] and res.get("found"):             # of the alternatives, the one the screen really has
            name = next((n for n in st["names"] if t2.choice_norm(n) in t2.choice_norm(res.get("on_screen") or "")), name)
        rec = {"check": st["check"], "name": name, "kind": st["kind"], "found": bool(res.get("found")) and not res.get("error"),
               "control": res.get("control"), "on_screen": res.get("on_screen"), "near": item.get("near"),
               "pressed": bool(res.get("done")), "at": clock().strftime("%H:%M:%S")}
        at({"url": res.get("url")})
        rec["path"] = path
        if not rec["found"]:
            rec["why"] = str(res.get("error") or ("nothing is offered there" if item.get("sel") else "not on the screen"))[:300]
            rec["seen"] = res.get("seen") or []
            if item.get("if_shown") and st["if"] and not res.get("error"):
                rec["not_shown"] = True
        out.append(rec)
        at(res)
    stopped = op({"op": "blocked"}).get("b")
    if stopped is None or stopped:
        raise Refused("a step wrote on another patient (stopped in the browser): %s" % "; ".join(stopped or ["not said"])[:400])
    return out


def proof_lines(record: dict, name: str, sha: str) -> list[str]:
    lines = ["- walk-proof: %s %s" % (name, sha)]
    said = set()
    for r in record["steps"]:
        if "check" not in r or not (r["found"] or r.get("not_shown")):
            continue
        key = t2.step_key(r["check"], r["name"])
        if key in said:
            continue
        said.add(key)
        what = "%s '%s' at %s" % (r["control"], r["on_screen"], r["path"]) if r["found"] else \
            "not shown at %s (its condition never arose)" % r["path"]
        lines.append('- walked: %s%s "%s" — %s; twin %s, build %s' % (r["check"] + " " if r["check"] else "", r["kind"],
                                                                     r["name"], what.replace('"', "'"), record["twin"],
                                                                     record["build"][:12]))
    return lines


def write_lines(text: str, lines: list[str], twin_of: str, base: Path) -> str:
    """The prompt with this walk's lines at the end of its BUILD CHECK; an earlier walk's of the same patient are gone."""
    m = t2._SECTION.search(text)
    section, _ = t2.split_prompt(text)
    gone, kept = set(), []
    for ln in section.rstrip().split("\n"):
        p = re.match(r"^\s*-\s*walk-proof:\s*(\S+)", ln)
        if p:
            try:
                old = json.loads((Path(base) / p.group(1)).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                old = {"twin_of": twin_of}                 # unreadable: it proves nothing, it goes
            if old.get("twin_of") == twin_of:
                gone.add(old.get("twin"))
                continue
        kept.append(ln)
    kept = [ln for ln in kept if not (re.match(r"^\s*-\s*walked:", ln) and
                                      any(g is None or "twin %s," % g in ln for g in gone))]
    return text[:m.end()] + "\n".join(kept + lines) + "\n" + text[m.end() + len(section):]


# ── the browser ─────────────────────────────────────────────────────────────────────────────────────────────────────
def open_browser(app: str, sha: str, email: str, tree: Optional[Path], viewport: int, log: Path):
    """pilot_t1's own browser driver on `app`, signed in as the prompt's provider."""
    import pilot_refresh as pr
    import pilot_t1 as t1
    pilot = app == t2.PILOT_APP
    if tree is None:
        base = Path(os.path.expanduser(DEV_TREES))
        tree = next((base / n for n in ("%s-%s" % ("pilot" if pilot else "t2", sha), "t2-%s" % sha[:8])
                     if (base / n / "node_modules").exists()), None)
    if tree is None:
        raise Refused("no served tree with playwright for build %s: pass --tree" % sha[:12])
    cfg = t1.t1_config({"viewport": viewport, "driver_port": DRIVER_PORT})
    ui = t1.Ui(cfg, pr.config({"app_url": app}), Path(tree), pr.Host(), log)
    try:
        ui.start()
        ui.op({"op": "newctx"})
        res = ui.op({"op": "uilogin", "path": "/signin", "email": email})
        if res.get("error") or "/signin" in str(res.get("url")):
            raise Refused("the sign-in as %s did not go through" % email)
    except t1.StepFail as e:
        ui.stop()
        raise Refused(str(e)) from None
    except BaseException:
        ui.stop()
        raise
    return ui


def main(argv: Optional[list] = None, store=None, browser: Optional[Callable] = None,
         build: Optional[Callable] = None) -> int:
    ap = argparse.ArgumentParser(prog="t2_walk.py", description="walk a tester prompt's steps on a twin; write the proof")
    ap.add_argument("prompt")
    ap.add_argument("--twin")
    ap.add_argument("--patient")
    ap.add_argument("--steps")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--app", default=t2.DEFAULT_APP)
    ap.add_argument("--tree")
    ap.add_argument("--viewport", type=int, default=1440)
    ap.add_argument("--no-write", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return EXIT_REFUSED
    t0, app = time.time(), a.app.rstrip("/")
    ui = None
    try:
        prompt = Path(a.prompt).resolve()
        text = prompt.read_text(encoding="utf-8")
        section, rest = t2.split_prompt(text)
        if section is None:
            raise Refused("the prompt has no `## BUILD CHECK` section")
        entries, _ = t2.parse_entries(section)
        own = list(t2.own_patients(entries))
        if a.plan:
            if a.patient and a.patient not in own:
                raise Refused("%s is no patient of this prompt" % a.patient)
            steps = steps_for(rest, entries, a.patient) if a.patient else t2.prompt_steps(rest)
            print("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in plan(steps)) + "\n]")
            return EXIT_OK
        if not a.twin or not a.steps:
            raise Refused("--twin and --steps are needed (or --plan)")
        if app not in (t2.DEFAULT_APP, t2.PILOT_APP):
            raise Refused("%s is neither %s nor the pilot %s" % (app, t2.DEFAULT_APP, t2.PILOT_APP))
        if app == t2.PILOT_APP and Path(os.path.expanduser(FREEZE_PILOT)).exists():
            raise Refused("the pilot is frozen (%s): no walk on it" % FREEZE_PILOT)
        items = json.loads(Path(a.steps).read_text(encoding="utf-8"))
        if "FILL IN" in json.dumps(items):
            raise Refused("%s still has a FILL IN" % a.steps)
        sha = (build or t2.build_sha)(app)
        stamp = [e["values"][0] for e in entries if e["kind"] == t2.STAMP]
        if not sha or len(stamp) != 1 or not sha.startswith(stamp[0]):
            raise Refused("%s serves %s, the prompt is for %s" % (app, (sha or "nothing")[:12], stamp or "no build"))
        store = store or open_store(app)
        who = judge_twin(store, entries, a.twin, a.patient)
        logins = [e["values"][0] for e in entries if e["kind"] == "login"]
        if len(logins) != 1:
            raise Refused("the prompt needs one `- login:` entry, it has %d" % len(logins))
        steps = steps_for(rest, entries, who["twin_of"])
        ui = (browser or open_browser)(app, sha, logins[0], Path(a.tree) if a.tree else None, a.viewport,
                                       prompt.with_suffix(".walk.log"))
        done = walk(steps, items, who, ui.op)
    except (Refused, t2.StoreError, OSError, ValueError) as e:
        print("✗ REFUSED — %s" % e)
        return EXIT_REFUSED
    finally:
        if ui is not None:
            ui.stop()
    record = {"schema": t2.WALK_SCHEMA, "tool": "scripts/t2_walk.py", "app": app, "build": sha, **who,
              "walked_at": datetime.now().astimezone().isoformat(timespec="seconds"), "seconds": round(time.time() - t0),
              "steps": done}
    raw = (json.dumps(record, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    proof = prompt.with_name("%s.%s.walk.json" % (prompt.stem, who["twin"].split("/")[1][:8]))
    proof.write_bytes(raw)
    lines = proof_lines(record, proof.name, hashlib.sha256(raw).hexdigest())
    for r in done:
        ok = r["found"] or r.get("not_shown")
        print("%s %s — %s" % ("✅" if ok else "❌", ("%s %s \"%s\"" % (r.get("check"), r.get("kind"), r.get("name"))).strip()
                              if "check" in r else "op " + r["op"],
                              ("%s '%s'" % (r.get("control"), r.get("on_screen")) if r["found"] else "not shown") if ok else
                              "%s at %s%s" % (r.get("why"), r.get("path"), "; the screen offers: " + " · ".join(r["seen"][:20])
                                              if r.get("seen") else "")))
    got = {}
    for r in done:
        if "check" in r and (r["found"] or r.get("not_shown")):
            k = t2.step_key(r["check"], r["name"])
            got[k] = got.get(k, 0) + 1
    left = [s for s in steps if sum(got.get(t2.step_key(s["check"], n), 0) for n in s["names"]) < max(1, s["times"])]
    for s in left:
        print("❌ not proved: %s" % t2.step_words(s))
    if a.no_write:
        print("\n".join(lines))
    else:
        prompt.write_text(write_lines(text, lines, who["twin_of"], prompt.parent), encoding="utf-8")
    print("%s — %d of %d step(s) found on %s, build %s, %d s · %s%s" % (
        "WALKED" if not left else "NOT WALKED", len(steps) - len(left), len(steps), who["twin"], sha[:12],
        record["seconds"], proof, "" if a.no_write else " · its lines are in the prompt"))
    return EXIT_MISSING if left else EXIT_OK


def open_store(app: str):
    """The store behind the app, GET only, in its own project — or Refused."""
    if app == t2.PILOT_APP:
        store, want = t2.PilotStore(), None
        want = store.want_project
    else:
        src = t2._clinical_dir()
        env = t2.env_values(src / ".env", ("MEDPLUM_CLIENT_ID", "MEDPLUM_CLIENT_SECRET")) if src else {}
        store = t2.Store(t2.DEFAULT_STORE, env.get("MEDPLUM_CLIENT_ID", ""), env.get("MEDPLUM_CLIENT_SECRET", ""))
        want = t2.DEV_PROJECT
    got = store.project()
    if got != want:
        raise Refused("the store login is in project %s, not %s: nothing read" % (got, want))
    return store


if __name__ == "__main__":
    sys.exit(main())
