"""Remediation agent - fixes Sonar issues as small, single-rule pull requests.

Deterministic fixers handle well-understood rules; anything else goes to the LLM (when a provider
is configured) or is reported as needing a human. Each fixer declares its risk:
  safe             - behaviour preserved; PR can merge after the Verifier passes
  behaviour-change - PR is held for a named human approver whatever the Verifier says
"""
import ast
import difflib
import os
import re

from ..adapters.scm import git
from .base import Agent, cleanup


def fix_bare_except(lines, issue):                       # python:S5754
    i = issue["line"] - 1
    new = re.sub(r"\bexcept\s*:", "except Exception:", lines[i])
    return (lines[:i] + [new] + lines[i + 1:]) if new != lines[i] else None


def fix_unused_local(lines, issue):                      # python:S1481, python:S1854, java:S1481
    m = re.search(r'"(\w+)"', issue["message"])
    if not m:
        return None
    i = issue["line"] - 1
    var = m.group(1)
    stmt = re.match(r"\s*(?:[\w<>\[\]]+\s+)?%s\s*=\s*(.+?);?\s*$" % var, lines[i])
    if not stmt or "(" in stmt.group(1):                  # never drop a call: it may have side effects
        return None
    return lines[:i] + lines[i + 1:]


def fix_concise_class(lines, issue):                     # python:S6353
    m = re.search(r"'(.+?)' instead of '(.+?)'", issue["message"])
    if not m:
        return None
    i = issue["line"] - 1
    new = lines[i].replace(m.group(2), m.group(1).replace("\\\\", "\\"))
    return (lines[:i] + [new] + lines[i + 1:]) if new != lines[i] else None


def fix_identical_branches(lines, issue):                # python:S1871
    """Merge an if/elif branch into the identical branch it duplicates."""
    m = re.search(r"line (\d+)", issue["message"])
    if not m:
        return None
    src = "\n".join(lines) + "\n"
    tree = ast.parse(src)
    target_line, other_line = issue["line"], int(m.group(1))
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        chain, cur = [], node                            # [(If node, header line)]
        while isinstance(cur, ast.If):
            chain.append(cur)
            cur = cur.orelse[0] if len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If) else None
        last = chain[-1]
        else_body = last.orelse if last.orelse and not isinstance(last.orelse[0], ast.If) else None
        for k, br in enumerate(chain):
            if br.body[0].lineno != target_line and br.lineno != target_line:
                continue
            dump = [ast.dump(s) for s in br.body]
            # case 1: this elif duplicates the final else -> drop the elif, the else already covers it
            if k == len(chain) - 1 and k > 0 and else_body and [ast.dump(s) for s in else_body] == dump \
                    and else_body[0].lineno == other_line:
                start, end = br.lineno - 1, br.body[-1].end_lineno
                if not lines[start].lstrip().startswith("elif"):
                    return None
                return lines[:start] + lines[end:]
            # case 2: two adjacent if/elif branches with the same body -> combine conditions with `or`
            if k > 0 and [ast.dump(s) for s in chain[k - 1].body] == dump and chain[k - 1].body[0].lineno == other_line:
                prev = chain[k - 1]
                if prev.test.lineno != prev.test.end_lineno or br.test.lineno != br.test.end_lineno:
                    return None
                head = lines[prev.lineno - 1]
                t1 = ast.get_source_segment(src, prev.test)
                t2 = ast.get_source_segment(src, br.test)
                new_head = head.replace(t1, "(%s) or (%s)" % (t1, t2), 1)
                start, end = br.lineno - 1, br.body[-1].end_lineno
                out = lines[:]
                out[prev.lineno - 1] = new_head
                return out[:start] + out[end:]
    return None


def fix_hardcoded_secret(lines, issue):                  # python:S2068 - moves the value to the environment
    i = issue["line"] - 1
    m = re.match(r"(\s*)(\w+)\s*=\s*(['\"]).*\3\s*$", lines[i])
    if not m:
        return None
    # fail loudly if the secret is not provided, rather than silently using an empty password
    # None (not "") when unset: importing still works, and any use without the secret fails visibly
    new = lines[:i] + ['%s%s = os.environ.get("%s")  # injected from the secret store; None if not configured'
                       % (m.group(1), m.group(2), m.group(2))] + lines[i + 1:]
    if not any(re.match(r"import os\b", l) for l in new):
        first = next((j for j, l in enumerate(new) if l.startswith(("import ", "from "))), None)
        if first is None:   # after the module docstring
            first = next((j + 1 for j, l in enumerate(new) if l.rstrip().endswith('"""')), 0)
        new.insert(first, "import os")
    return new


from .fixers_more import (http_to_https, commented_code, java_duplicated_literal, java_stringbuilder_isempty,  # noqa: E402
                          py_duplicated_literal, py_redundant_return, py_rename_local, py_startswith,
                          py_unused_to_underscore)


def fix_unused_any(lines, issue):
    """python:S1481 comes in two message forms: remove the variable, or replace it with `_`."""
    return py_unused_to_underscore(lines, issue) if 'with "_"' in issue["message"] else fix_unused_local(lines, issue)


FIXERS = {
    "python:S5754": (fix_bare_except, "safe", "catch Exception instead of everything (incl. SystemExit)"),
    "python:S1481": (fix_unused_any, "safe", "remove or rename unused local variable"),
    "python:S1192": (py_duplicated_literal, "safe", "replace duplicated string literal with a named constant"),
    "python:S6659": (py_startswith, "safe", "use startswith()/endswith() instead of slicing"),
    "python:S3626": (py_redundant_return, "safe", "remove redundant return"),
    "python:S125": (commented_code, "safe", "remove commented-out code"),
    "python:S117": (py_rename_local, "safe", "rename local variable to snake_case"),
    "java:S1192": (java_duplicated_literal, "safe", "replace duplicated string literal with a constant"),
    "java:S125": (commented_code, "safe", "remove commented-out code"),
    "java:S7158": (java_stringbuilder_isempty, "safe", "use isEmpty() (Java 15+)"),
    "java:S1854": (fix_unused_local, "safe", "remove dead assignment"),
    "python:S1854": (fix_unused_local, "safe", "remove dead assignment"),
    "java:S1481": (fix_unused_local, "safe", "remove unused local variable"),
    "python:S6353": (fix_concise_class, "safe", "use concise regex character class"),
    "python:S1871": (fix_identical_branches, "safe", "merge identical branches"),
    "python:S5332": (http_to_https, "behaviour-change", "use HTTPS instead of cleartext HTTP"),
    "java:S5332": (http_to_https, "behaviour-change", "use HTTPS instead of cleartext HTTP"),
    "python:S2068": (fix_hardcoded_secret, "behaviour-change",
                     "read credential from the environment / secret store instead of source"),
}


# rules whose fix depends on intent only the owning team knows (finish a TODO, choose a deprecation date...).
# S5799 (implicit string concatenation) and S3516 (invariant return) usually mark a likely bug - a missing comma,
# a wrong return value - so silencing them with a behaviour-preserving edit would hide it (review, 8 Nov).
NEEDS_HUMAN_INTENT = {"S1135", "S1133", "S1123", "S6355", "S1172", "S2068", "S4790", "S2245", "S5799", "S3516"}


class RemediationAgent(Agent):
    name = "remediation"
    sonar_role = "reader"

    def run(self, item):
        repo, key = item["repo"], item["sonar_key"]
        issues = self.sonar.issues(key)
        by_rule = {}
        for i in issues:
            by_rule.setdefault(i["rule"], []).append(i)
        prs, unhandled = [], []
        llm_budget = self.ctx.cfg.get("remediation", {}).get("llm_max_prs_per_repo", 3)
        # most frequent rules first, so a capped model budget goes where it removes the most issues
        for rule, group in sorted(by_rule.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if rule not in FIXERS:
                if self.ctx.llm.enabled and rule.split(":")[1] not in NEEDS_HUMAN_INTENT \
                        and llm_budget > 0:
                    llm_budget -= 1
                    pr = self.llm_fix(item, rule, group)
                    if pr:
                        prs.append(pr)
                        continue
                unhandled.append({"rule": rule, "count": len(group), "example": group[0]["message"][:100]})
                continue
            fixer, risk, why = FIXERS[rule]
            wd = self.ctx.scm.clone(repo)
            fixed = []
            try:
                # bottom-up so earlier line numbers stay valid
                for issue in sorted(group, key=lambda x: (x["component"], -x.get("line", 0))):
                    path = issue["component"].split(":", 1)[1]
                    full = "%s/%s" % (wd, path)
                    lines = open(full).read().split("\n")
                    new = fixer(lines, {"line": issue.get("line", 0), "message": issue["message"],
                                        "textRange": issue.get("textRange")})
                    if new is None:
                        unhandled.append({"rule": rule, "count": 1, "example": "%s:%s fixer declined (pattern not "
                                          "safe to rewrite)" % (path, issue.get("line"))})
                        continue
                    with open(full, "w") as f:
                        f.write("\n".join(new))
                    fixed.append({"file": path, "line": issue.get("line"), "message": issue["message"],
                                  "issue_key": issue["key"]})
                if not fixed:
                    continue
                body = ("Fixes %d `%s` issue(s): %s.\n\nRisk: **%s**.%s\n\n%s%s" % (
                    len(fixed), rule, why, risk,
                    " A human must approve this change." if risk != "safe" else "",
                    "\n".join("- %s:%s %s" % (f["file"], f["line"], f["message"]) for f in fixed),
                    "\n\nBefore merging: add the secret to the deployment's secret store, and ROTATE the old value"
                    " - it remains in git history." if rule.endswith("S2068") else ""))
                labels = ["ai-generated", "remediation"] + (["needs-human-review"] if risk != "safe" else [])
                pr = self.ctx.scm.open_pr(repo, wd, "agent/fix-" + rule.replace(":", "-").lower(),
                                          "[agent-mesh] Fix %s: %s" % (rule, why), body, self.name, labels=labels)
                pr.update({"rule": rule, "risk": risk, "fixed": fixed})
                prs.append(pr)
                self.audit("pr.opened", repo=repo, pr=pr["id"], rule=rule, risk=risk, issues=len(fixed))
            finally:
                cleanup(wd)
        if unhandled:
            self.audit("issues.unhandled", repo=repo, items=unhandled,
                       note="no deterministic fixer; LLM provider is '%s'" % self.ctx.llm.provider)
        return prs, unhandled

    # ----------------------------------------------------------------------------------- model fixes
    SYSTEM = ("You fix SonarQube issues in production code with the smallest possible edit. Keep "
              "behaviour identical except for the change the rule itself asks for (for example http -> "
              "https, or a simpler but equivalent regular expression). Keep public names and signatures. "
              "Do not touch unrelated code, comments or formatting. A human reviews every change. "
              "If you cannot fix it safely, reply with one line `NO_CHANGE: <reason>` and nothing else. "
              "Otherwise return ONLY the complete corrected file in one ```%s code block.")

    def _model_edit(self, rule, rd, path, src, issues, lang, feedback=""):
        """Asks the model for a fixed file and applies every safety check. Returns (new_text, changed_lines)
        or (None, reason)."""
        desc = re.sub(r"<[^>]+>", " ", rd.get("htmlDesc") or rd.get("mdDesc") or "")[:2500]
        prompt = ("Rule %s - %s\n%s\n\nIssues in `%s`:\n%s\n\n```%s\n%s\n```" % (
            rule, rd.get("name"), desc, path,
            "\n".join("- line %s: %s" % (i.get("line"), i["message"]) for i in issues), lang, src))
        if feedback:
            prompt += "\n\n" + feedback
        try:
            text = self.ctx.llm.complete(self.name, self.SYSTEM % lang, prompt, max_tokens=12000) or ""
        except Exception as e:  # noqa: BLE001 - recorded, never fatal for the run
            return None, "model call failed: %s" % type(e).__name__
        declined = re.match(r"\s*NO_CHANGE:\s*(.+)", text)
        # the whole file: from the first opening fence to the LAST closing fence, so a ``` inside the
        # file (a docstring, a markdown string) does not cut it short
        m = re.search(r"```[\w+-]*\n(.*)\n?```", text, re.S)
        if declined:
            return None, "model declined: " + declined.group(1).strip()[:200]
        if not m:
            return None, "no code block in the reply"
        new = m.group(1)
        if new.strip() == src.strip():
            return None, "model returned the file unchanged"
        if lang == "python":
            try:
                compile(new, path, "exec")
            except SyntaxError:
                return None, "syntax error"
        old_lines, new_lines = src.splitlines(), new.rstrip("\n").splitlines()
        ops = [op for op in difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes()
               if op[0] != "equal"]
        changed = sum(max(i2 - i1, j2 - j1) for _, i1, i2, j1, j2 in ops)
        if changed > 20 + 6 * len(issues):
            return None, "edit too broad (%d changed lines for %d issues)" % (changed, len(issues))
        flagged = [int(i["line"]) - 1 for i in issues if i.get("line")]
        far = [i1 + 1 for _, i1, i2, _, _ in ops if flagged and min(abs(i1 - f) for f in flagged) > 15
               and min(abs(i2 - 1 - f) for f in flagged) > 15]
        if far:
            return None, "edit away from the flagged lines (line %d)" % far[0]
        return (new if new.endswith("\n") else new + "\n"), changed

    @staticmethod
    def _safe_file(wd, path):
        full = os.path.join(wd, path)
        if os.path.islink(full) or not os.path.realpath(full).startswith(os.path.realpath(wd) + os.sep) \
                or not os.path.isfile(full):
            return None
        return full

    def llm_fix(self, item, rule, group):
        """LLM path for rules with no deterministic fixer: the smallest behaviour-preserving edit of one file.
        Always labelled needs-human-review; the Verifier must still pass it (tests, re-scan, no new issues)."""
        wd = self.ctx.scm.clone(item["repo"])
        try:
            rd = self.sonar.rule(rule)
            files = {}
            for i in group:
                files.setdefault(i["component"].split(":", 1)[1], []).append(i)
            path, issues = max(files.items(), key=lambda kv: len(kv[1]))     # the file with most of these issues

            def no_pr(reason):
                self.audit("llm.fix.outcome", repo=item["repo"], rule=rule, outcome="no-pr", reason=reason)
                return None
            full = self._safe_file(wd, path)
            if not full:
                return no_pr("file is a symlink or outside the repo")
            src = open(full).read()
            if len(src.splitlines()) > 600:
                return no_pr("file too long for a model edit (%d lines)" % len(src.splitlines()))
            lang = "java" if path.endswith(".java") else "python"
            new, changed = self._model_edit(rule, rd, path, src, issues, lang)
            if new is None:
                return no_pr(changed)
            with open(full, "w") as f:
                f.write(new)
            body = ("Model-proposed fix for %d `%s` issue(s) in `%s` (%s).\n\nRisk: **behaviour-change** (not "
                    "rule-based). The Verifier must pass it and a human must still review the diff.\n\n%s" % (
                        len(issues), rule, path, rd.get("name"),
                        "\n".join("- line %s: %s" % (i.get("line"), i["message"]) for i in issues)))
            try:
                pr = self.ctx.scm.open_pr(item["repo"], wd, "agent/llm-fix-" + rule.replace(":", "-").lower(),
                                          "[agent-mesh] Fix %s in %s (model-proposed)" % (rule, os.path.basename(path)),
                                          body, self.name, labels=["ai-generated", "remediation", "llm",
                                                                   "needs-human-review"])
            except Exception as e:  # noqa: BLE001
                self.audit("llm.fix.outcome", repo=item["repo"], rule=rule, outcome="pr-failed",
                           reason="branch may be pushed but no PR was opened: %s" % str(e)[:120])
                raise
            if pr.get("existing"):
                return pr
            pr.update({"rule": rule, "risk": "behaviour-change", "engine": "llm", "attempt": 1,
                       "fixed": [{"file": path, "line": i.get("line"), "message": i["message"]} for i in issues]})
            self.audit("pr.opened", repo=item["repo"], pr=pr["id"], rule=rule, engine="llm", issues=len(issues))
            self.audit("llm.fix.outcome", repo=item["repo"], rule=rule, outcome="pr", pr=pr["id"], changed_lines=changed)
            return pr
        finally:
            cleanup(wd)

    def llm_retry(self, item, pr, evidence):
        """After the Verifier rejects a model fix: show the model what failed (issues still flagged, new issues,
        failing checks) next to its previous attempt, and push a corrected attempt to the same PR branch.
        Returns the updated PR, or None when there is nothing better to offer."""
        rule, path = pr["rule"], pr["fixed"][0]["file"]
        attempt = pr.get("attempt", 1) + 1
        wd = self.ctx.scm.clone(item["repo"])
        try:
            full = self._safe_file(wd, path)
            if not full:
                return None
            src = open(full).read()
            try:
                previous = git(wd, "show", "origin/%s:%s" % (pr["branch"], path))
            except Exception:  # noqa: BLE001
                previous = ""
            failed = [c["check"] for c in evidence.get("checks", []) if not c["ok"]]
            still = evidence.get("still_open") or []
            new_issues = evidence.get("new_issues") or []
            feedback = ("Your previous attempt (below) was REJECTED by the verifier, which builds the code, runs "
                        "the tests and re-scans with SonarQube.\nFailed checks:\n%s\n%s%s\nPrevious attempt:\n"
                        "```\n%s\n```\nFix the original file again so that every check passes. If that cannot be "
                        "done without changing behaviour, reply NO_CHANGE: <reason>." % (
                            "\n".join("- " + c for c in failed),
                            ("Still flagged by SonarQube:\n%s\n" % "\n".join("- %s: %s" % s for s in still)) if still else "",
                            ("New issues your edit introduced:\n%s\n" % "\n".join("- %s %s:%s %s" % tuple(n[:4]) for n in new_issues[:10]))
                            if new_issues else "", previous[:20000]))
            lang = "java" if path.endswith(".java") else "python"
            new, changed = self._model_edit(rule, self.sonar.rule(rule), path, src,
                                            [{"line": f.get("line"), "message": f["message"]} for f in pr["fixed"]],
                                            lang, feedback)
            if new is None:
                self.audit("llm.fix.retry", repo=item["repo"], rule=rule, pr=pr["id"], attempt=attempt,
                           outcome="gave-up", reason=changed)
                return None
            with open(full, "w") as f:
                f.write(new)
            self.ctx.scm.update_pr(pr, wd, "[agent-mesh] Retry %d: fix %s after verifier feedback" % (attempt, rule),
                                   self.name)
            pr["attempt"] = attempt
            self.audit("llm.fix.retry", repo=item["repo"], rule=rule, pr=pr["id"], attempt=attempt,
                       outcome="pushed", changed_lines=changed, after=failed)
            return pr
        finally:
            cleanup(wd)
