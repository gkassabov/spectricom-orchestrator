#!/usr/bin/env python3
# filename: scripts/kill_words.py
"""[PATTERN-KILL-REFUSE-1] Can a command that ends processes by a name pattern still get through desktop-commander? (Kanban 2649;
L-961, rule #27; George 2026-12-25 20:31 ET Q98-44; S7-CORE-99 Lane OR101; RA-3: a read-only check.)

Where such a command can be caught, measured 2026-12-25 22:42 ET (row 2189 was closed because this repo sees no
desktop-commander command before it runs; that is still so):
  * `pkill`, `killall` typed as a command: refused before the run by desktop-commander itself, whose own `blockedCommands` holds both
    words. Nothing said when they fall out of that list, as at a new installation: `config` below says it.
  * the same inside a script file: desktop-commander says itself that it does not read the file. The verb `kills` of the lanes'
    process tool reads it, by the judge that its `spawn` asks: run it on a folder before a script of it is started.
  * `pgrep … | xargs kill` typed as a command: caught nowhere. Only the owner's setting could (a word more in that list).

  kill_words.py config [--file F]        exit 0 both words are refused · 1 one is not · 2 the file cannot be read
It changes no setting and ends nothing.
"""
import argparse
import json
import sys
from pathlib import Path

CONFIG = Path.home() / ".claude-server-commander" / "config.json"
WORDS = ("pkill", "killall")


def config_missing(path: Path) -> list:
    """The words of WORDS that desktop-commander's list does not hold. Raises when the file or the list cannot be read."""
    got = json.loads(Path(path).read_text(encoding="utf-8")).get("blockedCommands")
    if not isinstance(got, list):
        raise ValueError("no blockedCommands list")
    return [w for w in WORDS if w not in got]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kill_words.py", description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="verb", required=True)
    c = sp.add_parser("config")
    c.add_argument("--file", default=str(CONFIG))
    a = ap.parse_args(argv)
    try:
        gone = config_missing(Path(a.file))
    except (OSError, ValueError, AttributeError) as e:
        print("kill_words: desktop-commander's list cannot be read (%s)" % type(e).__name__)
        return 2
    print("kill_words: desktop-commander %s" % ("refuses pkill and killall before they run" if not gone else
                                                 "does NOT refuse %s: its blockedCommands lost the word (an owner's setting)" % " and ".join(gone)))
    return 1 if gone else 0


if __name__ == "__main__":
    sys.exit(main())
