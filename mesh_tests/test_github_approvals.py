"""GitHub approval rules, against a fake REST API."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mesh.adapters.scm import GitHubRepoSCM  # noqa: E402

HEAD = "abc1234def5678900000000000000000000000ff"


def gh(comments=(), reviews=(), owners=("alice",)):
    s = GitHubRepoSCM("acme", ["r"])
    s.code_owners = lambda repo: list(owners)
    s.calls = []

    def call(method, path, body=None):
        s.calls.append((method, path, body))
        if method == "GET" and path.endswith("/pulls/7"):
            return {"head": {"sha": HEAD}}
        if "/reviews" in path:
            return list(reviews)
        if "/comments" in path:
            return list(comments)
        return {}
    s._call = call
    return s


def c(body, user="alice", at="2026-11-07T10:00:00Z", **kw):
    return {"body": body, "user": {"login": user, "type": "User"}, "created_at": at,
            "updated_at": kw.get("updated", at), "performed_via_github_app": kw.get("app")}


PR = {"id": 7, "repo": "r", "title": "t"}


def test_approve_must_name_the_head_commit():
    assert gh([c("/approve")]).review_state(dict(PR))[0] == "pending"
    assert gh([c("/approve 0000000")]).review_state(dict(PR))[0] == "pending"      # an older commit
    assert gh([c("/approve abc1234")]).review_state(dict(PR))[0] == "pending"         # a prefix is not enough
    assert gh([c("/approve " + HEAD)]).review_state(dict(PR))[:2] == ("approved", "alice")


def test_edited_bot_and_non_owner_comments_never_count():
    assert gh([c("/approve " + HEAD, updated="2026-11-07T11:00:00Z")]).review_state(dict(PR))[0] == "pending"
    assert gh([c("/approve " + HEAD, app={"slug": "agent-mesh"})]).review_state(dict(PR))[0] == "pending"
    assert gh([c("/approve " + HEAD, user="mallory")]).review_state(dict(PR))[0] == "pending"
    assert gh([c("/approve " + HEAD)], owners=()).review_state(dict(PR))[0] == "pending"


def test_reviews_count_only_on_the_head_commit():
    old = {"state": "APPROVED", "user": {"login": "alice"}, "commit_id": "0" * 40, "submitted_at": "x"}
    assert gh(reviews=[old]).review_state(dict(PR))[0] == "pending"
    assert gh(reviews=[dict(old, commit_id=HEAD)]).review_state(dict(PR))[0] == "approved"


def test_merge_pins_the_approved_sha():
    s, pr = gh([c("/approve " + HEAD)]), dict(PR)
    s.review_state(pr)
    s.merge_pr(pr, "alice")
    put = [x for x in s.calls if x[0] == "PUT"][0]
    assert put[2]["sha"] == HEAD
    with pytest.raises(RuntimeError):
        gh().merge_pr(dict(PR), "alice")
