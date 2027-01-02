#!/usr/bin/env python3
# filename: ts_used_code.py
"""[MEMBER-SWEEP-USED-CODE-1] TF-5: did a change touch code of a file that another file really uses?

Why (S7-CORE-102 Lane WV113; George 2027-01-01 10:24 ET "Tf5 pl1 : yes"): rule #21's privacy sweep (every live test with a
patient's own login) ran for any change of a file that the patients' read proxy imports. Of 18 clinical gates since
2026-12-30 five ran 130 to 139 live files (24 to 42 minutes), three of them because another part of clinician-reasons.ts
was written to: the part that stores an order's reason, which the proxy does not use.

  used(want, before, after) -> (answer, why)
      want    the names the proxy imports from the file
      before  the file's text at the merge base, after: on the branch
      answer  True   the change reaches code that is used: a wanted name, anything it names in the file, and so on to the
                     end; a top-level statement; an import one of them uses; or another part that writes to one of them
              False  it does not: only other parts, or only comments
              None   it cannot be told (why says what). The caller sweeps then, as for True.

It reads text and runs nothing. A file is cut into its top-level statements by a scanner that knows strings, templates,
regular expressions, comments and brackets; whatever it does not know for sure is None. Names are found by their spelling,
in strings too, so what is used is rather too much than too little. Another file that the used code calls is not followed:
a change there was never a reason for the sweep (only what the proxy imports itself is).

Known limit: a part that writes to a used value through a second name (`const g = FIELDS; g.push(x)`) is not seen; a write
under the value's own name is.
"""
import re
from typing import Optional

_DECL = re.compile(r"(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
                   r"(?:function\s*\*?\s*|(const\s+enum|const|let|var|class|interface|type|enum|namespace)\s+)([A-Za-z_$][\w$]*)")
_RE_BEFORE = re.compile(r"(?:^|[(,=:\[!&|?{};+\-*%<>~^])$")
_RE_WORDS = {"return", "typeof", "case", "in", "of", "new", "delete", "void", "throw", "do", "else", "yield", "await", "instanceof"}
_OPEN, _CLOSE = "([{", {")": "(", "]": "[", "}": "{"}
_WRITES = r"(?:\.(?:push|pop|shift|unshift|splice|sort|reverse|set|add|delete|clear|fill|copyWithin|assign)\s*\()"
_TOKEN, _FLAGS = re.compile(r"[\w$]+"), re.compile(r"[a-z]*")


class CannotTell(Exception):
    pass


def _word(name: str) -> str:
    """`name` as a word of its own: not `x.name`, but `...name` counts."""
    return rf"(?:(?<![\w$.])|(?<=\.\.\.)){re.escape(name)}(?![\w$])"


def _names(name: str, text: str) -> bool:
    return re.search(_word(name), text) is not None


def _blank(s: str) -> str:
    return re.sub(r"[^\n]", " ", s)


def statements(text: str) -> list:
    """[(code without comments, what of it stands outside brackets)] of each top-level statement, in order."""
    text = text.replace("\r\n", "\n")
    code, top, starts = [], [], []
    stack, i, n, last, ended = [], 0, len(text), "", False

    def end_of(quote: str, j: int, what: str) -> int:
        cls = False                                   # inside [ ] of a pattern
        while j < n and (text[j] != quote or cls):
            if text[j] == "\n":
                break
            if quote == "/":
                cls = (cls or text[j] == "[") and text[j] != "]"
            j += 2 if text[j] == "\\" else 1
        if j >= n or text[j] == "\n":
            raise CannotTell(what)
        return j + 1

    def put(j: int, shown: bool = True, kept: bool = True) -> int:
        s = text[i:j]
        code.append(s if kept else _blank(s))
        top.append(s if shown and kept and not stack else _blank(s))
        return j

    while i < n:
        c = text[i]
        if stack and stack[-1] == "`":                                  # inside a template
            if c == "`":
                stack.pop()
                last = '"'
            elif text.startswith("${", i):
                i = put(i + 2, False)
                stack.append("${")
                last = "{"
                continue
            i = put(min(n, i + (2 if c == "\\" else 1)), False)
            continue
        if c.isspace():
            i = put(i + 1)
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = put(n if j < 0 else j, kept=False)
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise CannotTell("a comment without an end")
            i = put(j + 2, kept=False)
            continue
        if not stack:
            if i == 0 or text[i - 1] == "\n":
                starts.append(i)
                ended = False
            elif ended:
                raise CannotTell("two statements on one line, or one that is indented")
        if c in "'\"":
            i, last = put(end_of(c, i + 1, "a string without an end")), '"'
        elif c == "/" and (_RE_BEFORE.search(last) or last in _RE_WORDS):
            j = end_of("/", i + 1, "a stroke that is neither a division nor a pattern")
            i, last = put(_FLAGS.match(text, j).end()), '"'
        elif _TOKEN.match(text, i):
            j = _TOKEN.match(text, i).end()
            last = text[i:j]
            i = put(j)
        elif c in _CLOSE:
            if not stack or stack[-1] != ("${" if c == "}" and stack[-1] == "${" else _CLOSE[c]):
                raise CannotTell("brackets that do not match")
            if stack.pop() != "${":
                last = c
            i = put(i + 1)
        else:
            i = put(i + 1)
            last = c
            if c in _OPEN or c == "`":
                stack.append(c)
            elif c == ";" and not stack:
                ended = True
    if stack:
        raise CannotTell("brackets that do not match")
    code, top = "".join(code), "".join(top)
    if code[:starts[0] if starts else n].strip():
        raise CannotTell("code before the first statement")
    return [(code[a:b], top[a:b]) for a, b in zip(starts, starts[1:] + [n])]


def _tidy(code: str) -> str:
    return "\n".join(x.rstrip() for x in code.split("\n") if x.strip())


def imported(stmt: str) -> tuple:
    """(module, {local name: imported name}, type only) of an import statement; an import for its effect has no names."""
    m = re.match(r"import\s+(type\s+)?(?:(.*?)\s*from\s*)?(['\"])([^'\"]+)\3\s*;?\s*$", stmt.strip(), re.S)
    if not m:
        raise CannotTell("an import of a form that is not known")
    names, clause = {}, (m[2] or "").strip()
    braces = re.search(r"\{([^{}]*)\}", clause)
    for x in (braces[1].split(",") if braces else ()):
        x = x.strip()
        if x:
            y = re.fullmatch(r"(type\s+)?([\w$]+)(?:\s+as\s+([\w$]+))?", x)
            if not y:
                raise CannotTell("an import of a form that is not known")
            names[y[3] or y[2]] = ("type " if y[1] else "") + y[2]
    for x in re.sub(r"\{[^{}]*\}", "", clause).split(","):
        x = x.strip()
        if x:
            y = re.fullmatch(r"(\*\s+as\s+)?([\w$]+)", x)
            if not y:
                raise CannotTell("an import of a form that is not known")
            names[y[2]] = "*" if y[1] else "default"
    return m[4], names, bool(m[1])


class _File:
    def __init__(self, text: str):
        self.decl, self.kind, self.imports, self.effects, self.exports, self.other = {}, {}, {}, [], [], []
        for code, top in statements(text):
            t = _tidy(code)
            m = _DECL.match(code)
            if m:
                if m[1] in ("const", "let", "var") and (
                        re.search(r",\s*[A-Za-z_$][\w$]*\s*(?::[^,=]*)?=(?![=>])", top)
                        or (m[1] != "const" and "," in top and "<" not in top)):
                    raise CannotTell("two names in one declaration")
                self.decl.setdefault(m[2], []).append(t)
                self.kind[m[2]] = m[1] or "function"
            elif re.match(r"import\b(?!\s*[(.])", code):
                module, names, types = imported(t)
                if not names:
                    self.effects.append(module)
                for k, v in names.items():
                    self.imports[k] = (module, v, types)
            elif re.match(r"export\s*(?:type\s*)?[{*]", code):
                self.exports.append(t)
            else:
                self.other.append(t)

    def reach(self, want) -> set:
        """The declared names that `want` and the top-level statements use, and what those use, to the end."""
        todo = [k for k in self.decl if k in want or any(_names(k, x) for x in self.other)]
        seen = set(todo)
        while todo:
            body = "\n".join(self.decl[todo.pop()])
            new = [k for k in self.decl if k not in seen and _names(k, body)]
            seen.update(new)
            todo += new
        return seen


def _writes_to(body: str, name: str, kind: Optional[str]) -> bool:
    w, path = _word(name), r"(?:\s*(?:\??\.[\w$]+|\[[^\]\n]*\]))"
    return ((kind in ("let", "var") and _names(name, body))
            or re.search(rf"{w}{path}*\s*(?:(?:[-+*/%&|^?]|\*\*|<<|>>|&&|\|\||\?\?)?=(?![=>])|\+\+|--)", body) is not None
            or re.search(rf"{w}{path}*?\s*{_WRITES}", body) is not None
            or re.search(rf"(?:\bdelete\s+|\+\+|--|\bObject\.(?:assign|defineProperty|setPrototypeOf)\(\s*){w}", body) is not None)


def used(want, before: str, after: str) -> tuple:
    want = sorted(set(want))
    if not want:
        return None, "no name is known that is used"
    try:
        a, b = _File(before), _File(after)
        gone = [w for w in want if w not in b.decl or w not in a.decl]
        if gone:
            return None, f"it cannot be told: {gone[0]} is not declared in the file both before and after"
        reached = a.reach(want) | b.reach(want)
        changed = {k for k in set(a.decl) | set(b.decl) if a.decl.get(k) != b.decl.get(k)}
        for x, y, what in ((a.other, b.other, "a top-level statement"), (a.exports, b.exports, "an export line"),
                           (a.effects, b.effects, "an import for its effect")):
            if x != y:
                return True, f"{what} changed"
        hit = sorted(changed & reached)
        if hit:
            return True, f"{', '.join(hit[:3])}{' ...' if len(hit) > 3 else ''} changed, used through {', '.join(want[:3])}"
        bodies = "\n".join([x for f in (a, b) for k in reached for x in f.decl.get(k, ())] + a.other)
        for k in sorted(set(a.imports) | set(b.imports)):
            if a.imports.get(k) != b.imports.get(k) and _names(k, bodies):
                return True, f"the import of {k} changed, and used code names it"
        for k in sorted(changed):
            body = "\n".join(a.decl.get(k, []) + b.decl.get(k, []))
            to = [r for r in sorted(reached) if _writes_to(body, r, b.kind.get(r) or a.kind.get(r))]
            if to:
                return True, f"{k} changed, and it may write to {to[0]}, which is used"
        return False, (f"only {', '.join(sorted(changed)[:4])}{' ...' if len(changed) > 4 else ''} changed" if changed
                       else "no code changed")
    except (CannotTell, RecursionError) as e:
        return None, f"it cannot be told: {e}"


def wanted(importer: str, is_the_file) -> set:
    """The names `importer` (its text) takes from the file for which is_the_file(specifier) is true. CannotTell when it
    takes the whole file, its default or only types, passes it on, or names it in any other way."""
    want, lines = set(), 0
    for code, _ in statements(importer):
        specs = [s for _, s in re.findall(r"(['\"`])(\.[^'\"`\n]+)\1", code) if is_the_file(s)]
        if not specs:
            continue
        if not re.match(r"import\b(?!\s*[(.])", code):
            raise CannotTell("the file is named outside an import line")
        _, names, types = imported(_tidy(code))
        lines += 1
        if types:
            continue
        if not names or any(v in ("*", "default") for v in names.values()):
            raise CannotTell("the whole file or its default is imported")
        want |= {v for v in names.values() if not v.startswith("type ")}
    if not want:
        raise CannotTell("only types are imported" if lines else "no import line of the file was found")
    return want
