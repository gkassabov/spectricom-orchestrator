#!/usr/bin/env python3
# filename: scripts/kanban_row.py
"""[KANBAN-ROW-LINT-1] Lint one SCP_Kanban row before any writer puts it on the board.

LESSONS L-749 (S7-CORE-77, George 2026-12-09 08:40 ET "all recs"): a Kanban mint failed twice — a row with no
trailing " |", and a row with a raw "|" inside a cell ("lrow|row-27"). Rule #10 says it in words ("no `|` in
cells"); this makes it a check every minter runs before it writes (SD-6):

  * the row is one line, starts with "| " and ends with " |";
  * every "|" between those two is a cell separator " | " (a "|" with no space on either side is a raw "|" in a cell);
  * it has exactly the table's cell count (read from the "| # | Item | …" header line of the Kanban file, or --cells);
  * the first cell is a row number (digits, then an optional lower-case/digit suffix: 1258, 1289r, 1141d2);
  * the State cell (--state-col, 1-based, default 5) names no upper-case MERGED / COMPLETE / CUT / ENQUEUED
    (rule #10 and the queue-brief shape: minted rows read READY, other state words lower-case).

A " | " inside a cell cannot be told from a separator; the cell count catches it.
[KANBAN-WRITE-ESCAPE-1] S7-CORE-85: an escaped `\\|` is a character of its cell (kanban_write.py writes it), not a raw
"|" and not a separator.

Use:
  python3 scripts/kanban_row.py lint --kanban <SCP_Kanban_v0-N.md> --row "<| 1353 | … |>"
  python3 scripts/kanban_row.py lint --cells 7 --row-file <file holding the row>
Exit: 0 = clean ("ok: <n> cells"); 1 = one line per problem, nothing else; 2 = usage / unreadable input.
Read-only: it never writes the Kanban or any other file.
"""
import argparse
import re
import sys
from pathlib import Path
from typing import Optional

STATE_COL = 5
_ROW_NUM = re.compile(r"^\d{3,5}[a-z0-9]*$")
_UPPER_STATE = re.compile(r"\b(MERGED|COMPLETE|CUT|ENQUEUED)\b")
_HEADER = re.compile(r"^\|\s*#\s*\|")


def header_cells(kanban_text: str) -> Optional[int]:
    """The cell count of the board's row table: the first "| # | … |" header line. None when there is none."""
    for line in kanban_text.split("\n"):
        if _HEADER.match(line):
            return len(split_cells(line.rstrip()))
    return None


def split_cells(row: str) -> list:
    """The cells of a well-formed row ("| a | b |" -> ["a", "b"])."""
    inner = row[2:-2] if row.startswith("| ") and row.endswith(" |") else row.strip().strip("|")
    return [c.strip() for c in inner.split(" | ")]


def lint_row(row: str, n_cells: int, state_col: int = STATE_COL) -> list:
    """Every problem with `row`, one plain sentence each; [] when it is clean."""
    problems = []
    if "\n" in row or "\r" in row:
        return ["the row spans more than one line — a Kanban row is one line"]
    if not row.startswith("| "):
        problems.append("the row does not start with '| '")
    if not row.endswith(" |"):
        problems.append("the row does not end with ' |' (L-749: the trailing ' |' is missing)")
    body_start = 1 if row.startswith("|") else 0
    body_end = len(row) - 1 if row.endswith("|") else len(row)
    for i in range(body_start, body_end):
        if row[i] != "|" or row[i - 1:i] == "\\":      # [KANBAN-WRITE-ESCAPE-1] `\|` is escaped
            continue
        if row[i - 1:i] != " " or row[i + 1:i + 2] != " ":
            ctx = row[max(0, i - 12):i + 13]
            problems.append(f"raw '|' inside a cell at column {i + 1}: …{ctx}… (L-749 / rule #10: no '|' in cells)")
    if problems:
        return problems
    cells = split_cells(row)
    if len(cells) != n_cells:
        problems.append(f"{len(cells)} cells; the table has {n_cells} (a ' | ' inside a cell, or a cell missing)")
        return problems
    if not _ROW_NUM.match(cells[0]):
        problems.append(f"the first cell '{cells[0][:20]}' is not a row number")
    if 1 <= state_col <= len(cells):
        m = _UPPER_STATE.search(cells[state_col - 1])
        if m:
            problems.append(f"the State cell names upper-case {m.group(1)} — rule #10: READY, other states lower-case")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kanban_row.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    li = sub.add_parser("lint", help="lint one row; exit 0 clean, 1 problems, 2 usage")
    n = li.add_mutually_exclusive_group(required=True)
    n.add_argument("--kanban", help="the Kanban file whose header gives the cell count")
    n.add_argument("--cells", type=int, help="the cell count, when no Kanban file is given")
    r = li.add_mutually_exclusive_group(required=True)
    r.add_argument("--row", help="the row text")
    r.add_argument("--row-file", help="a file holding the row (one line; a final newline is ignored)")
    li.add_argument("--state-col", type=int, default=STATE_COL)
    a = ap.parse_args(argv)
    try:
        row = a.row if a.row is not None else Path(a.row_file).read_text(encoding="utf-8")
    except OSError as e:
        print(f"kanban_row: cannot read the row file: {e}", file=sys.stderr)
        return 2
    if a.row_file is not None and row.endswith("\n"):
        row = row[:-1]
    if a.kanban:
        try:
            cells = header_cells(Path(a.kanban).read_text(encoding="utf-8"))
        except OSError as e:
            print(f"kanban_row: cannot read the Kanban file: {e}", file=sys.stderr)
            return 2
        if cells is None:
            print("kanban_row: the Kanban file has no '| # | …' header line", file=sys.stderr)
            return 2
    else:
        cells = a.cells
    problems = lint_row(row, cells, a.state_col)
    if problems:
        for p in problems:
            print(f"✗ {p}")
        return 1
    print(f"ok: {cells} cells")
    return 0


if __name__ == "__main__":
    sys.exit(main())
