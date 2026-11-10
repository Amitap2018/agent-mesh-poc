"""Deterministic fixers for the rules that dominate real codebases (chosen from 1,280 issues found in 18
open-source projects). Each fixer gets the file's lines and one Sonar issue, and returns new lines or None
when the pattern is not safe to rewrite mechanically. A None is reported, never forced."""
import ast
import io
import keyword
import re
import tokenize


def _lit_value(tok):
    try:
        v = ast.literal_eval(tok)
        return v if isinstance(v, str) else None
    except Exception:  # noqa: BLE001
        return None


def _const_name(value, taken):
    base = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").upper()[:40] or "TEXT"
    if base[0].isdigit():
        base = "V_" + base
    name, n = base, 2
    while name in taken or name.upper() in taken or keyword.iskeyword(name.lower()):
        name, n = "%s_%d" % (base, n), n + 1
    return name


# ---------------------------------------------------------------------------- python
def py_duplicated_literal(lines, issue):                  # python:S1192
    m = re.search(r'literal "(.*)" (\d+) times', issue["message"])
    if not m:
        return None
    src = "\n".join(lines) + "\n"
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
        tree = ast.parse(src)
    except (SyntaxError, tokenize.TokenError):
        return None
    target = None
    hits = []
    for i, t in enumerate(toks):
        if t.type != tokenize.STRING or t.string[:1] in "fFbB":   # never touch f-strings or bytes
            continue
        val = _lit_value(t.string)
        if val is None or val != m.group(1):
            continue
        prev = next((p for p in reversed(toks[:i]) if p.type not in (tokenize.NL, tokenize.COMMENT)), None)
        nxt = next((n for n in toks[i + 1:] if n.type not in (tokenize.NL, tokenize.COMMENT)), None)
        standalone = prev and prev.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT) and nxt and \
            nxt.type in (tokenize.NEWLINE, tokenize.ENDMARKER)
        if standalone:                                     # docstring or bare expression: leave alone
            continue
        if nxt and nxt.string == "(" or prev and prev.string == ".":
            return None                                    # string used with a method/call chain we keep simple
        hits.append(t)
        target = val
    if len(hits) < 3:
        return None
    taken = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
            {a.asname or a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    name = _const_name(target, taken)
    out = lines[:]
    for t in sorted(hits, key=lambda t: (t.start[0], t.start[1]), reverse=True):
        (r, c0), (r1, c1) = t.start, t.end
        if r != r1:
            return None
        out[r - 1] = out[r - 1][:c0] + name + out[r - 1][c1:]
    # insert after the module docstring, __future__ imports and imports
    insert_at = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) or (
                isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            insert_at = node.end_lineno
        else:
            break
    return out[:insert_at] + ["", "%s = %r" % (name, target)] + out[insert_at:]


SLICE_EQ = re.compile(r"(?P<obj>[\w.\]\)\[]+)\[(?P<a>-?\d*):(?P<b>-?\d*)\]\s*(?P<op>==|!=)\s*(?P<lit>'[^'\\]*'|\"[^\"\\]*\")")


def py_startswith(lines, issue):                          # python:S6659
    i = issue["line"] - 1
    line = lines[i]
    def repl(m):
        lit = ast.literal_eval(m.group("lit"))
        a, b = m.group("a"), m.group("b")
        if a.startswith("-") and not b and int(a) == -len(lit):
            call = "%s.endswith(%s)" % (m.group("obj"), m.group("lit"))
        elif not a and b and not b.startswith("-") and int(b) == len(lit):
            call = "%s.startswith(%s)" % (m.group("obj"), m.group("lit"))
        else:
            return m.group(0)
        return call if m.group("op") == "==" else "not " + call
    new = SLICE_EQ.sub(repl, line)
    return (lines[:i] + [new] + lines[i + 1:]) if new != line else None


def py_unused_to_underscore(lines, issue):                 # python:S1481 ("Replace ... with _")
    m = re.search(r'variable "(\w+)" with "_"', issue["message"])
    if not m:
        return None
    var = m.group(1)
    i = issue["line"] - 1
    line = lines[i]
    head, sep, tail = line.partition(" = ")
    if sep and re.search(r"\b%s\b" % var, head) and "," in head:
        return lines[:i] + [re.sub(r"\b%s\b" % var, "_", head, count=1) + sep + tail] + lines[i + 1:]
    fm = re.match(r"(\s*(?:async\s+)?for\s+)(.*?)(\s+in\s+.*)", line)
    if fm and re.search(r"\b%s\b" % var, fm.group(2)):
        return lines[:i] + [fm.group(1) + re.sub(r"\b%s\b" % var, "_", fm.group(2), count=1) + fm.group(3)] + lines[i + 1:]
    return None


def py_redundant_return(lines, issue):                    # python:S3626
    i = issue["line"] - 1
    if lines[i].strip() != "return":
        return None
    return lines[:i] + lines[i + 1:] if any(l.strip() for l in lines[:i]) else None


def commented_code(lines, issue):                          # python:S125, java:S125
    r = issue.get("textRange") or {"startLine": issue["line"], "endLine": issue["line"]}
    a, b = r["startLine"] - 1, r["endLine"]
    java = issue.get("rule", "").startswith("java:") or str(issue.get("component", "")).endswith(".java")
    markers = ("//", "/*", "*") if java else ("#",)
    # extend over neighbouring commented-out *code* only - never prose, a shebang, an encoding line,
    # a licence header or a tool pragma (noqa, type:, pylint, NOSONAR...), which all look like comments
    extend = lambda l: _commented_code_line(l, markers) and not KEEP_COMMENT.search(l)
    while a > 0 and extend(lines[a - 1]):
        a -= 1
    while b < len(lines) and extend(lines[b]):
        b += 1
    block = lines[a:b]
    if not block or not all(l.strip().startswith(markers) or not l.strip() for l in block) or \
            any(KEEP_COMMENT.search(l) for l in block):
        return None
    return lines[:a] + lines[b:]


KEEP_COMMENT = re.compile(r"^#!|coding[:=]|noqa|type:|pylint|pragma|fmt:|NOSONAR|isort|mypy|copyright|licen[cs]e|"
                          r"SPDX|@formatter|checkstyle|TODO|FIXME", re.I)
# commented-out code, not prose: a statement ending, an assignment, a call on its own, or a keyword start
CODE_LIKE = re.compile(r"[;{}]\s*$|^[\w.\[\]]+\s*[-+*/]?=\s*\S|^[\w.]+\(.*\)\s*:?$|"
                       r"^(return|import|from|def|class|if|elif|else|for|while|try|except|print|public|private|"
                       r"static|new)\b.*[:;({)]\s*$|^(return|import|print)\b")


def _commented_code_line(line, markers):
    t = line.strip()
    if not t.startswith(markers):
        return False
    body = t.lstrip("#/* ").strip()
    return bool(body) and bool(CODE_LIKE.search(body))


def py_rename_local(lines, issue):                         # python:S117 local variable naming
    m = re.search(r'local variable "(\w+)"', issue["message"])
    if not m:
        return None
    old = m.group(1)
    new = re.sub(r"(?<!^)(?=[A-Z])", "_", old).lower()
    src = "\n".join(lines) + "\n"
    tree = ast.parse(src)
    fn = None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno <= issue["line"] <= n.end_lineno:
            if fn is None or n.lineno > fn.lineno:
                fn = n
    if fn is None:
        return None
    names = {x.id for x in ast.walk(fn) if isinstance(x, ast.Name)} | {a.arg for a in ast.walk(fn) if isinstance(a, ast.arg)}
    if new in names or any(isinstance(x, (ast.Global, ast.Nonlocal)) and old in x.names for x in ast.walk(fn)):
        return None
    if any(isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)) and x is not fn
           for x in ast.walk(fn)):
        return None                                        # nested scopes: rename could change meaning
    # apply right-to-left per line so offsets stay valid
    out = lines[:]
    by_line = {}
    for x in ast.walk(fn):
        if isinstance(x, ast.Name) and x.id == old:
            by_line.setdefault(x.lineno - 1, []).append((x.col_offset, x.end_col_offset))
    for r, spans in by_line.items():
        for c0, c1 in sorted(spans, reverse=True):
            out[r] = out[r][:c0] + new + out[r][c1:]
    return out


# ------------------------------------------------------------------------------ java
def java_duplicated_literal(lines, issue):                  # java:S1192
    m = re.search(r'literal "(.*)" (\d+) times', issue["message"])
    if not m:
        return None
    lit = '"%s"' % m.group(1)
    src = "\n".join(lines)
    cls = re.search(r"^(\s*)(?:public\s+|final\s+|abstract\s+)*(class|enum)\s+\w+[^{]*\{", src, re.M)
    if not cls or src.count(lit) < 3:
        return None
    # avoid any identifier that differs only by case (java:S1845)
    taken = {w.upper() for w in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", src)}
    name = _const_name(m.group(1), taken)
    body_lines = []
    for idx, l in enumerate(lines):
        stripped = l.strip()
        if stripped.startswith(("//", "*", "/*", "@")) or "case " + lit in l:
            body_lines.append(l)                            # comments, annotations, switch labels: unchanged
            continue
        body_lines.append(l.replace(lit, name))
    decl_line = src[:cls.end()].count("\n")
    indent = cls.group(1) + "    "
    return body_lines[:decl_line + 1] + ["%sprivate static final String %s = %s;" % (indent, name, lit), ""] + \
        body_lines[decl_line + 1:]


def java_stringbuilder_isempty(lines, issue):               # java:S7158 (Java 15+)
    i = issue["line"] - 1
    new = re.sub(r"(\w+)\.length\(\)\s*==\s*0", r"\1.isEmpty()", lines[i])
    new = re.sub(r"(\w+)\.length\(\)\s*(?:>|!=)\s*0", r"!\1.isEmpty()", new)
    return (lines[:i] + [new] + lines[i + 1:]) if new != lines[i] else None


# hosts that are often plain-HTTP on purpose: loopback, private ranges, single-label names, cluster and
# private DNS suffixes. XML/schema namespace URIs are identifiers, not connections, and must stay as they are.
LOCAL_HOSTS = re.compile(r"^(localhost|127\.|0\.0\.0\.0|\[::1\]|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|"
                         r"169\.254\.|[^.]+$|.*\.(local|internal|svc|lan|corp|intranet|home\.arpa|"
                         r"cluster\.local|svc\.cluster\.local)$)", re.I)
# identifier URIs, not connections: XML namespaces and parser feature names (setFeature(".../disallow-doctype-
# decl") must keep its exact name, or XXE protection could silently switch off)
NAMESPACE_HOSTS = re.compile(r"^(www\.w3\.org|xmlns\.\S+|schemas\.\S+|purl\.org|java\.sun\.com|javax\.xml\.\S+|"
                             r"maven\.apache\.org|json-schema\.org|(www\.)?xml\.org|(xml\.)?apache\.org|"
                             r"ns\.adobe\.com|docs\.oasis-open\.org)$", re.I)


def http_to_https(lines, issue):                             # python:S5332, java:S5332 (behaviour change)
    """Switch a cleartext http:// URL literal on the flagged line to https://. Declines for local or
    internal hosts (often plain-HTTP sidecars) and when the line has more than one URL."""
    i = issue["line"] - 1
    if len(re.findall(r"""["']http://""", lines[i])) != 1 or "xmlns" in lines[i]:
        return None
    m = re.search(r"""(["'])http://([^"'/:?#]+)""", lines[i])
    if not m or LOCAL_HOSTS.match(m.group(2)) or NAMESPACE_HOSTS.match(m.group(2)):
        return None
    new = lines[i][:m.start()] + m.group(1) + "https://" + lines[i][m.start() + len(m.group(1)) + 7:]
    return lines[:i] + [new] + lines[i + 1:]
