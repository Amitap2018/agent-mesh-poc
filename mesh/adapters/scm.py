"""Source-control adapters. Every write an agent makes goes through open_pr; nothing pushes to main.

LocalGitSCM   - bare git repos in a folder; PRs are branches + JSON records (PoC, air-gapped)
AzureReposSCM - Azure DevOps Repos REST API
GitHubSCM     - GitHub REST API
"""
import base64
import re
import urllib.error
import json
import os
import subprocess
import tempfile
import threading
import urllib.request
from datetime import datetime, timezone


def git(cwd, *args, check=True):
    r = subprocess.run(["git", "-c", "push.negotiate=false", "-c", "commit.gpgsign=false",
                        "-c", "safe.directory=*", *args],
                       cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), r.stderr.strip()))
    return r.stdout.strip()


class LocalGitSCM:
    def __init__(self, root):
        self.root = root
        self.pr_dir = os.path.join(root, "_pull_requests")
        os.makedirs(self.pr_dir, exist_ok=True)
        self._lock = threading.Lock()

    def list_repos(self):
        return sorted(d[:-4] for d in os.listdir(self.root) if d.endswith(".git"))

    def remote(self, repo):
        return os.path.join(self.root, repo + ".git")

    def clone(self, repo, branch="main", dest=None):
        dest = dest or tempfile.mkdtemp(prefix=repo + "-")
        git(None, "clone", "-q", "--branch", branch, self.remote(repo), dest)
        return dest

    def list_files(self, repo, branch="main"):
        return git(self.remote(repo), "ls-tree", "-r", "--name-only", branch).splitlines()

    def read_file(self, repo, path, branch="main"):
        r = subprocess.run(["git", "show", "%s:%s" % (branch, path)], cwd=self.remote(repo),
                           capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def head(self, repo, branch="main"):
        return git(self.remote(repo), "rev-parse", branch)

    def churn(self, repo, branch="main"):
        """Commits touching each file - input to risk ranking."""
        out = git(self.remote(repo), "log", "--name-only", "--pretty=format:", branch)
        counts = {}
        for line in out.splitlines():
            if line.strip():
                counts[line] = counts.get(line, 0) + 1
        return counts

    # -- pull requests ---------------------------------------------------
    def _next_id(self):
        ids = [int(f.split(".")[0]) for f in os.listdir(self.pr_dir) if f.endswith(".json")]
        return max(ids, default=0) + 1

    # build/test by-products agents must never commit
    JUNK = (":(exclude,glob)**/__pycache__/**", ":(exclude,glob)**/.pytest_cache/**", ":(exclude)coverage.xml",
            ":(exclude,glob)target/**", ":(exclude,glob).gen/**", ":(exclude,glob)**/.scannerwork/**",
            ":(exclude).coverage", ":(exclude,glob)**/*.pyc", ":(exclude,glob).venv/**", ":(exclude,glob).wheels/**")

    def open_pr(self, repo, workdir, branch, title, body, author, labels=()):
        existing = self.find_open_pr(repo, branch)
        if existing:   # a person is already reviewing this branch: never open a second PR or move its branch
            return dict(existing, existing=True)
        git(workdir, "checkout", "-q", "-B", branch)
        self._add_all(workdir)
        git(workdir, "-c", "user.name=" + author, "-c", "user.email=%s@agents.acme.example" % author,
            "commit", "-q", "-m", title + "\n\n" + body)
        git(workdir, "push", "-q", "-f", "origin", branch)
        head = git(workdir, "rev-parse", "HEAD").strip()
        with self._lock:      # PR numbers are unique across parallel workers
            pr = {"id": self._next_id(), "repo": repo, "branch": branch, "base": "main", "title": title,
                  "body": body, "author": author, "labels": list(labels), "status": "open", "head_sha": head,
                  "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "diffstat": git(workdir, "diff", "--stat", "main...HEAD"), "reviews": []}
            self._save(pr)
        return pr

    def _add_all(self, workdir):
        try:
            git(workdir, "add", "-A", "--", ".", *self.JUNK)
        except RuntimeError:
            # an exclude pathspec that matches a path the project itself ignores (.venv in its .gitignore) makes
            # git refuse; the project's .gitignore already keeps those out
            git(workdir, "add", "-A")
            subprocess.run(["git", "reset", "-q", "--", ".venv", ".wheels"], cwd=workdir, capture_output=True)

    def diff(self, pr):
        return git(self.remote(pr["repo"]), "diff", "main..." + pr["branch"])

    def _save(self, pr):
        with open(os.path.join(self.pr_dir, "%d.json" % pr["id"]), "w") as f:
            json.dump(pr, f, indent=2)

    def add_review(self, pr, reviewer, verdict, evidence):
        pr["reviews"].append({"reviewer": reviewer, "verdict": verdict, "evidence": evidence})
        self._save(pr)

    def pr_head(self, pr):
        return git(self.remote(pr["repo"]), "rev-parse", pr["branch"]).strip()

    def comment(self, pr, body):
        pr.setdefault("comments", []).append(body)
        if os.path.exists(os.path.join(self.pr_dir, "%d.json" % pr["id"])):
            self._save(pr)

    def merge_pr(self, pr, approver):
        wd = self.clone(pr["repo"])
        git(wd, "fetch", "-q", "origin", pr["branch"])
        fetched = git(wd, "rev-parse", "FETCH_HEAD").strip()
        if pr.get("head_sha") and fetched != pr["head_sha"]:   # the branch moved after review: never merge that
            raise RuntimeError("PR #%d branch moved after it was reviewed (%s != %s)" % (pr["id"], fetched[:9],
                                                                                         pr["head_sha"][:9]))
        git(wd, "-c", "user.name=" + approver, "-c", "user.email=%s@acme.example" % approver,
            "merge", "-q", "--no-ff", "-m", "Merge PR #%d: %s" % (pr["id"], pr["title"]), "FETCH_HEAD")
        git(wd, "push", "-q", "origin", "main")
        pr["status"], pr["merged_by"] = "merged", approver
        self._save(pr)

    def hold_pr(self, pr, reason):
        pr["status"], pr["hold_reason"] = "awaiting-human", reason
        self._save(pr)

    def close_pr(self, pr, reason):
        pr["status"], pr["close_reason"] = "closed", reason
        self._save(pr)

    # -- human review ----------------------------------------------------
    def code_owners(self, repo):
        """Reviewers for the whole repo from CODEOWNERS (`* @alice @team`), GitHub's convention."""
        for path in ("CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS"):
            text = self.read_file(repo, path)
            if text:
                for line in text.splitlines():
                    parts = line.split()
                    if parts and parts[0] == "*":
                        return [p.lstrip("@") for p in parts[1:]]
        return []

    def request_review(self, pr, reviewers):
        pr["status"], pr["requested_reviewers"] = "awaiting-human", list(reviewers)
        self._save(pr)

    def update_pr(self, pr, workdir, message, author):
        """A new attempt on a PR that is still with the agents (rejected by the Verifier, never seen by a person)."""
        git(workdir, "checkout", "-q", "-B", pr["branch"])
        self._add_all(workdir)
        git(workdir, "-c", "user.name=" + author, "-c", "user.email=%s@agents.acme.example" % author,
            "commit", "-q", "-m", message)
        git(workdir, "push", "-q", "-f", "origin", pr["branch"])
        with self._lock:
            path = os.path.join(self.pr_dir, "%d.json" % pr["id"])
            rec = json.load(open(path))
            rec.update({"head_sha": git(workdir, "rev-parse", "HEAD").strip(), "status": "open",
                        "diffstat": git(workdir, "diff", "--stat", "main...HEAD")})
            self._save(rec)
        pr["head_sha"] = rec["head_sha"]
        return pr

    def find_open_pr(self, repo, branch):
        for f in os.listdir(self.pr_dir):
            if f.endswith(".json"):
                with open(os.path.join(self.pr_dir, f)) as fh:
                    pr = json.load(fh)
                if pr["repo"] == repo and pr["branch"] == branch and pr["status"] in ("open", "awaiting-human"):
                    return pr
        return None

    def merge_readiness(self, pr):
        """Local PoC repos have no CI of their own: the Verifier's run is the only check."""
        return "ready", ""

    def open_prs(self):
        out = []
        for f in os.listdir(self.pr_dir):
            if f.endswith(".json"):
                with open(os.path.join(self.pr_dir, f)) as fh:
                    pr = json.load(fh)
                if pr["status"] == "awaiting-human":
                    out.append(pr)
        return sorted(out, key=lambda p: p["id"])

    def submit_human_review(self, pr_id, reviewer, approve, note=""):
        """What a person does in the review UI. Only requested reviewers count; agents cannot approve."""
        with open(os.path.join(self.pr_dir, "%d.json" % pr_id)) as fh:
            pr = json.load(fh)
        if reviewer.startswith("agent") or reviewer.endswith("-simulated"):
            raise PermissionError("agents cannot approve pull requests")
        pr["reviews"].append({"reviewer": reviewer, "verdict": "approved" if approve else "changes_requested",
                              "note": note, "human": True,
                              "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        self._save(pr)
        return pr

    def review_state(self, pr):
        """('approved'|'rejected'|'pending', reviewer, note) from the latest human review by a requested owner."""
        owners = set(pr.get("requested_reviewers") or [])
        human = [r for r in pr["reviews"] if r.get("human") and (not owners or r["reviewer"] in owners)]
        if not human:
            return "pending", None, ""
        last = human[-1]
        return ("approved" if last["verdict"] == "approved" else "rejected"), last["reviewer"], last.get("note", "")


class GitHubRepoSCM:
    """GitHub, for real PRs and real reviews. Git transport over HTTPS (credentials from the environment's
    git configuration), PR operations through the REST API. Branch protection on `main` should require an
    approving review, so GitHub itself - not the mesh - enforces that nothing merges without a person."""

    def __init__(self, owner, repos, api="https://api.github.com", token_env="GITHUB_TOKEN"):
        self.owner, self.repos, self.api = owner, list(repos), api.rstrip("/")
        self.token = os.environ.get(token_env)
        self._cache = {}

    def _call(self, method, path, body=None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                   "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.api + path, data=json.dumps(body).encode() if body is not None else None,
                                     method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}

    def list_repos(self):
        return list(self.repos)

    def remote(self, repo):
        return "https://github.com/%s/%s.git" % (self.owner, repo)

    def _mirror(self, repo):
        """A local bare mirror for fast read-only queries (ls-tree, show, log)."""
        path = self._cache.get(repo)
        if not path:
            path = tempfile.mkdtemp(prefix="gh-mirror-")
            git(None, "clone", "-q", "--bare", self.remote(repo), path)
            self._cache[repo] = path
        else:
            git(path, "fetch", "-q", "origin", "+refs/heads/*:refs/heads/*")
        return path

    def clone(self, repo, branch="main", dest=None):
        dest = dest or tempfile.mkdtemp(prefix=repo + "-")
        git(None, "clone", "-q", "--branch", branch, self.remote(repo), dest)
        return dest

    def list_files(self, repo, branch="main"):
        return git(self._mirror(repo), "ls-tree", "-r", "--name-only", branch).splitlines()

    def read_file(self, repo, path, branch="main"):
        r = subprocess.run(["git", "-c", "safe.directory=*", "show", "%s:%s" % (branch, path)],
                           cwd=self._mirror(repo), capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def churn(self, repo, branch="main"):
        out = git(self._mirror(repo), "log", "--name-only", "--pretty=format:", branch)
        counts = {}
        for line in out.splitlines():
            if line.strip():
                counts[line] = counts.get(line, 0) + 1
        return counts

    def open_pr(self, repo, workdir, branch, title, body, author, labels=()):
        same = self._call("GET", "/repos/%s/%s/pulls?state=open&head=%s:%s" % (self.owner, repo, self.owner, branch))
        if same:        # already open for review: never a second PR, never a push that moves its branch
            return {"id": same[0]["number"], "repo": repo, "branch": branch, "title": same[0]["title"],
                    "labels": [l["name"] for l in same[0].get("labels", [])], "existing": True}
        git(workdir, "checkout", "-q", "-B", branch)
        git(workdir, "add", "-A", "--", ".", *LocalGitSCM.JUNK)
        git(workdir, "-c", "user.name=" + author, "-c", "user.email=%s@agents.acme.example" % author,
            "commit", "-q", "-m", title + "\n\n" + body)
        git(workdir, "push", "-q", "-f", "origin", branch)
        gh = self._call("POST", "/repos/%s/%s/pulls" % (self.owner, repo),
                        {"title": title, "head": branch, "base": "main", "body": body})
        if labels:
            self._call("POST", "/repos/%s/%s/issues/%d/labels" % (self.owner, repo, gh["number"]),
                       {"labels": list(labels)})
        return {"id": gh["number"], "repo": repo, "branch": branch, "title": title, "labels": list(labels),
                "author": author, "status": "open", "url": gh["html_url"], "reviews": []}

    def add_review(self, pr, reviewer, verdict, evidence):
        """The Verifier's evidence goes on the PR as a comment (it is not an approval)."""
        lines = ["**agent-mesh Verifier: %s**" % verdict.upper(), ""]
        lines += ["- %s %s" % ("PASS" if c["ok"] else "FAIL", c["check"]) for c in evidence.get("checks", [])]
        self._call("POST", "/repos/%s/%s/issues/%d/comments" % (self.owner, pr["repo"], pr["id"]),
                   {"body": "\n".join(lines)})
        pr["reviews"].append({"reviewer": reviewer, "verdict": verdict, "evidence": evidence})

    def pr_head(self, pr):
        return self._call("GET", "/repos/%s/%s/pulls/%d" % (self.owner, pr["repo"], pr["id"]))["head"]["sha"]

    def comment(self, pr, body):
        self._call("POST", "/repos/%s/%s/issues/%d/comments" % (self.owner, pr["repo"], pr["id"]), {"body": body})

    def code_owners(self, repo):
        return LocalGitSCM.code_owners(self, repo)

    def request_review(self, pr, reviewers):
        if reviewers:
            try:
                self._call("POST", "/repos/%s/%s/pulls/%d/requested_reviewers" % (self.owner, pr["repo"], pr["id"]),
                           {"reviewers": list(reviewers)})
            except urllib.error.HTTPError:
                pass   # e.g. the owner is also the PR author's account; the review is still required
        try:
            head = self._call("GET", "/repos/%s/%s/pulls/%d" % (self.owner, pr["repo"], pr["id"]))["head"]["sha"]
            self._call("POST", "/repos/%s/%s/issues/%d/comments" % (self.owner, pr["repo"], pr["id"]),
                       {"body": "To approve this exact version, a code owner comments `/approve %s` (the full commit id; or uses "
                                "GitHub's Approve review). `/reject <reason>` closes it. A new push needs a new "
                                "approval." % head})
        except urllib.error.HTTPError:
            pass
        pr["status"] = "awaiting-human"

    def open_prs(self):
        out = []
        for repo in self.repos:
            for gh in self._call("GET", "/repos/%s/%s/pulls?state=open&per_page=100" % (self.owner, repo)):
                out.append({"id": gh["number"], "repo": repo, "branch": gh["head"]["ref"], "title": gh["title"],
                            "labels": [l["name"] for l in gh["labels"]], "url": gh["html_url"], "reviews": []})
        return out

    def _pages(self, path):
        out, page = [], 1
        while True:
            batch = self._call("GET", "%s%sper_page=100&page=%d" % (path, "&" if "?" in path else "?", page))
            out += batch
            if len(batch) < 100:
                return out
            page += 1

    def review_state(self, pr):
        """A GitHub review (Approve / Request changes) or, because GitHub never lets people approve their own
        PRs, a `/approve` or `/reject <reason>` comment. Rules:
        - only from a CODEOWNERS owner; no CODEOWNERS means nobody can approve (never "anyone")
        - never from anything posted through an app or bot (the mesh itself posts through the GitHub App,
          so its own comments can never approve, even when the App acts as the owner's account)
        - the command must be exactly `/approve <sha>` with the full 40-character id of the PR's current head commit (a short prefix could
          be matched by brute-forcing a new commit)
          or `/reject ...`; a review must be on the current head commit. Commit dates are set by whoever
          makes the commit, so approval is tied to the commit itself, never to a timestamp.
        - an edited comment never counts (someone with write access could edit an older comment)
        - merging passes that head sha to GitHub, so a push after the check makes the merge fail"""
        owners = {o.lower() for o in self.code_owners(pr["repo"]) if "/" not in o}
        if not owners:
            return "pending", None, "no CODEOWNERS: nobody is allowed to approve"
        base = "/repos/%s/%s" % (self.owner, pr["repo"])
        head_sha = self._call("GET", "%s/pulls/%d" % (base, pr["id"]))["head"]["sha"]
        pr["head_sha"] = head_sha
        events = []
        for r in self._pages("%s/pulls/%d/reviews" % (base, pr["id"])):
            if r["state"] in ("APPROVED", "CHANGES_REQUESTED") and r["user"].get("type") != "Bot" \
                    and r.get("commit_id") == head_sha:
                events.append((r["submitted_at"], "approved" if r["state"] == "APPROVED" else "rejected",
                               r["user"]["login"], r.get("body") or ""))
        for c in self._pages("%s/issues/%d/comments" % (base, pr["id"])):
            if c.get("performed_via_github_app") or c["user"].get("type") == "Bot":
                continue
            if c.get("updated_at") and c["updated_at"] != c["created_at"]:
                continue
            body = (c.get("body") or "").strip()
            m = re.match(r"^/approve\s+([0-9a-f]{40})$", body)
            if m and m.group(1) == head_sha:
                events.append((c["created_at"], "approved", c["user"]["login"], ""))
                continue
            m = re.match(r"^/reject(?:\s+(.*))?$", body, re.S)
            if m:
                events.append((c["created_at"], "rejected", c["user"]["login"], (m.group(1) or "").strip()))
        events = [e for e in events if e[2].lower() in owners]
        if not events:
            return "pending", None, ""
        _, state, who, note = sorted(events)[-1]
        return state, who, note

    def update_pr(self, pr, workdir, message, author):
        git(workdir, "checkout", "-q", "-B", pr["branch"])
        git(workdir, "add", "-A", "--", ".", *LocalGitSCM.JUNK)
        git(workdir, "-c", "user.name=" + author, "-c", "user.email=%s@agents.acme.example" % author,
            "commit", "-q", "-m", message)
        git(workdir, "push", "-q", "-f", "origin", pr["branch"])
        pr.pop("head_sha", None)          # approval is read fresh from GitHub against the new head
        return pr

    def merge_pr(self, pr, approver):
        if not pr.get("head_sha"):
            raise RuntimeError("merge_pr needs the head sha that was approved (call review_state first)")
        self._call("PUT", "/repos/%s/%s/pulls/%d/merge" % (self.owner, pr["repo"], pr["id"]),
                   {"merge_method": "merge", "sha": pr["head_sha"],
                    "commit_title": "Merge PR #%d: %s (approved by %s)" % (pr["id"], pr["title"], approver)})
        pr["status"], pr["merged_by"] = "merged", approver

    def merge_readiness(self, pr):
        """Whether GitHub would let the approved commit merge now: every check run and commit status on that
        exact commit finished green, and GitHub reports no conflict or unmet branch rule.
        -> ("ready" | "waiting" | "blocked", reason). Needs the head sha from review_state."""
        sha = pr.get("head_sha")
        if not sha:
            return "blocked", "no approved commit"
        base = "/repos/%s/%s" % (self.owner, pr["repo"])
        runs = self._call("GET", "%s/commits/%s/check-runs?per_page=100" % (base, sha)).get("check_runs", [])
        status = self._call("GET", "%s/commits/%s/status" % (base, sha))
        failed = [r["name"] for r in runs if r.get("status") == "completed"
                  and r.get("conclusion") not in ("success", "neutral", "skipped")]
        failed += [x["context"] for x in status.get("statuses", []) if x.get("state") in ("failure", "error")]
        if failed:
            return "blocked", "checks failed: " + ", ".join(sorted(set(failed)))
        pending = [r["name"] for r in runs if r.get("status") != "completed"]
        pending += [x["context"] for x in status.get("statuses", []) if x.get("state") == "pending"]
        if pending:
            return "waiting", "checks still running: " + ", ".join(sorted(set(pending)))
        info = self._call("GET", "%s/pulls/%d" % (base, pr["id"]))
        if info["head"]["sha"] != sha:
            return "blocked", "new commits since approval"
        state = info.get("mergeable_state")
        if info.get("mergeable") is None or state == "unknown":
            return "waiting", "GitHub is still computing mergeability"
        if state == "dirty":
            return "blocked", "merge conflict with the base branch"
        if state == "behind":
            return "blocked", "branch is behind the base branch and the repo requires it to be up to date"
        if state == "blocked":
            return "blocked", "a branch protection rule is not met"
        return "ready", ""

    def hold_pr(self, pr, reason):
        pr["status"] = "awaiting-human"

    def close_pr(self, pr, reason):
        self._call("POST", "/repos/%s/%s/issues/%d/comments" % (self.owner, pr["repo"], pr["id"]),
                   {"body": "Closed by agent-mesh: %s" % reason})
        self._call("PATCH", "/repos/%s/%s/pulls/%d" % (self.owner, pr["repo"], pr["id"]), {"state": "closed"})
        pr["status"] = "closed"


class AzureReposSCM:
    """Azure DevOps Repos. Auth: PAT or Entra token for a managed identity."""

    def __init__(self, org_url, project, token):
        self.base = "%s/%s/_apis/git" % (org_url.rstrip("/"), project)
        self.auth = "Basic " + base64.b64encode((":" + token).encode()).decode()

    def _call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path + ("&" if "?" in path else "?") + "api-version=7.1",
                                     data=json.dumps(body).encode() if body else None, method=method,
                                     headers={"Authorization": self.auth, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")

    def list_repos(self):
        return [r["name"] for r in self._call("GET", "/repositories")["value"]]

    def open_pr_from_branch(self, repo, branch, title, body, labels=()):
        return self._call("POST", "/repositories/%s/pullrequests" % repo, {
            "sourceRefName": "refs/heads/" + branch, "targetRefName": "refs/heads/main",
            "title": title, "description": body, "labels": [{"name": l} for l in labels]})


class GitHubSCM:
    def __init__(self, org, token, api="https://api.github.com"):
        self.org, self.api = org, api.rstrip("/")
        self.headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}

    def _call(self, method, path, body=None):
        req = urllib.request.Request(self.api + path, data=json.dumps(body).encode() if body else None,
                                     method=method, headers=self.headers)
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")

    def list_repos(self):
        return [r["name"] for r in self._call("GET", "/orgs/%s/repos?per_page=100" % self.org)]

    def open_pr_from_branch(self, repo, branch, title, body, labels=()):
        pr = self._call("POST", "/repos/%s/%s/pulls" % (self.org, repo),
                        {"head": branch, "base": "main", "title": title, "body": body})
        if labels:
            self._call("POST", "/repos/%s/%s/issues/%d/labels" % (self.org, repo, pr["number"]),
                       {"labels": list(labels)})
        return pr


def make_scm(cfg):
    kind = cfg.get("kind", "local_git")
    if kind == "local_git":
        return LocalGitSCM(cfg["root"])
    if kind == "azure_repos":
        return AzureReposSCM(cfg["org_url"], cfg["project"], os.environ["AZDO_TOKEN"])
    if kind == "github":
        return GitHubRepoSCM(cfg["owner"], cfg["repos"], token_env=cfg.get("token_env", "GITHUB_TOKEN"))
    raise ValueError("unknown scm kind " + kind)
