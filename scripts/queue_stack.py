"""QUEUE-STACK-APPLY-1 (S7-CORE-83 Lane B 2026-12-13; RA-3 — only adds a check). prefire's stack check, kept out of
prefire.py, which runs no process of its own (tests/test_depends_on.py P5, tests/test_selection_replay_lite_1.py SR-8).
Read-only on the repo: `git archive <target>` into a temp folder (removed at once), the queued patches that fire before
the brief applied in fire order, then `git apply --check` of the brief's own patch(es). Loaded by prefire from this file
(prefire.QSTACK_SCRIPT), like scripts/selection_replay.py."""
import subprocess
import tempfile


def stack_apply(project: str, target: str, ahead: list, mine: list, timeout: int = 300) -> str:
    """One phrase. `ahead` = [(queued brief name, [patch text, …]), …] in fire order; `mine` = this brief's patch texts.
    'applies on …' | 'does NOT apply on … (<git's first line>)' | 'stack not judged: …'."""
    with tempfile.TemporaryDirectory(prefix="qovl-") as tmp:
        arch = subprocess.run(["git", "-C", project, "archive", target], capture_output=True, timeout=timeout)
        if arch.returncode != 0:
            return "stack not judged: git archive %s failed (%s)" % (
                target, arch.stderr.decode(errors="replace").strip()[:120])
        subprocess.run(["tar", "-x", "-C", tmp], input=arch.stdout, check=True, capture_output=True, timeout=timeout)
        subprocess.run(["git", "init", "-q"], cwd=tmp, check=True, capture_output=True, timeout=60)

        def apply(text: str, check: bool):
            return subprocess.run(["git", "apply"] + (["--check"] if check else []) + ["-"], cwd=tmp,
                                  input=text.encode(), capture_output=True, timeout=timeout)

        for i, (name, texts) in enumerate(ahead):
            for text in texts:
                if apply(text, False).returncode != 0:
                    return ("stack not judged: queued %s does not apply on %s + the %d queued before it"
                            % (name, target, i))
        for text in mine:
            r = apply(text, True)
            if r.returncode != 0:
                first = next((ln for ln in r.stderr.decode(errors="replace").splitlines() if ln.strip()), "")
                return "does NOT apply on %s + %d queued before it (%s)" % (target, len(ahead), first[:140])
        return "applies on %s + %d queued before it" % (target, len(ahead))
