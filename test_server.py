"""Offline tests: stubbed redditwarp client, no network."""
import sys
import types

import pytest


def _stub_redditwarp():
    """Install a fake redditwarp module tree before importing server."""
    rw = types.ModuleType("redditwarp")
    sync = types.ModuleType("redditwarp.SYNC")

    class FakeClient:
        def __init__(self):
            self.p = types.SimpleNamespace()

    sync.Client = FakeClient
    rw.SYNC = sync
    rw.models = types.SimpleNamespace(
        submission_SYNC=types.SimpleNamespace(
            LinkPost=type("LinkPost", (), {}),
            TextPost=type("TextPost", (), {}),
            GalleryPost=type("GalleryPost", (), {}),
        )
    )
    sys.modules["redditwarp"] = rw
    sys.modules["redditwarp.SYNC"] = sync
    sys.modules["redditwarp.models"] = rw.models


_stub_redditwarp()
import server  # noqa: E402


class Node:
    def __init__(self, value, children=()):
        self.value = value
        self.children = list(children)


class FakeComment:
    def __init__(self, id36, body, author="u", score=1):
        self.id36 = id36
        self.body = body
        self.author_display_name = author
        self.score = score


def make_chain(depth, top):
    """Build a comment chain of the given depth under one top-level node."""
    node = None
    for d in range(depth, 0, -1):
        node = Node(FakeComment(f"c{d}", f"body{d}"), [node] if node else [])
    return Node(FakeComment(top, "top"), [node])


@pytest.fixture()
def reddit():
    return server.RedditServer()


def tree_depth(comment):
    if not comment.replies:
        return 1
    return 1 + max(tree_depth(c) for c in comment.replies)


def test_comment_depth_parameter_is_honored(reddit):
    node = make_chain(depth=9, top="t1")
    tree = types.SimpleNamespace(children=[node])
    seen_calls = []

    def fake_fetch(pid, sort="top", limit=10, depth=3):
        seen_calls.append((pid, sort, limit, depth))
        return tree

    reddit.client.p = types.SimpleNamespace(
        comment_tree=types.SimpleNamespace(fetch=fake_fetch)
    )
    shallow = reddit.get_post_comments("p", limit=10, depth=2)
    deep = reddit.get_post_comments("p", limit=10, depth=9)
    assert tree_depth(shallow[0]) == 2
    assert tree_depth(deep[0]) == 9
    assert seen_calls == [("p", "top", 10, 2), ("p", "top", 10, 9)]


def test_get_post_content_threads_depth_and_clamps(reddit):
    node = make_chain(depth=12, top="t1")
    tree = types.SimpleNamespace(children=[node])
    seen = []

    class FakeDT:
        def astimezone(self):
            return self

        def isoformat(self):
            return "2026-01-01T00:00:00+00:00"

    submission = types.SimpleNamespace(
        id36="p", title="T", author_display_name="a", score=1,
        subreddit=types.SimpleNamespace(name="python"),
        permalink="/r/python/p", comment_count=1, created_at=FakeDT(),
    )
    reddit.client.p = types.SimpleNamespace(
        submission=types.SimpleNamespace(fetch=lambda pid: submission),
        comment_tree=types.SimpleNamespace(
            fetch=lambda pid, sort="top", limit=10, depth=3: (seen.append((limit, depth)), tree)[1]
        ),
    )
    detail = reddit.get_post_content("p", comment_limit=500, comment_depth=50)
    assert seen[-1] == (100, 10)
    assert tree_depth(detail.comments[0]) == 10

    detail_min = reddit.get_post_content("p", comment_limit=0, comment_depth=-5)
    assert seen[-1] == (1, 1)
    assert tree_depth(detail_min.comments[0]) == 1


def test_comment_tree_shape_and_deleted_author(reddit):
    child = Node(FakeComment("c2", "reply body", author=None, score=7), [])
    root = Node(FakeComment("c1", "root body", author="alice", score=42), [child])
    tree = types.SimpleNamespace(children=[root])
    reddit.client.p = types.SimpleNamespace(
        comment_tree=types.SimpleNamespace(fetch=lambda pid, sort="top", limit=10, depth=3: tree)
    )
    comments = reddit.get_post_comments("p", limit=10, depth=3)
    assert len(comments) == 1
    dumped = comments[0].model_dump()
    assert dumped == {
        "id": "c1",
        "author": "alice",
        "body": "root body",
        "score": 42,
        "replies": [
            {
                "id": "c2",
                "author": "[deleted]",
                "body": "reply body",
                "score": 7,
                "replies": [],
            }
        ],
    }


def test_clamp_int_clamps_bounds_and_rejects_non_int():
    assert server._clamp_int(None, 10, 1, 100, "limit") == 10
    assert server._clamp_int(0, 10, 1, 100, "limit") == 1
    assert server._clamp_int(-99, 10, 1, 100, "limit") == 1
    assert server._clamp_int(999, 10, 1, 100, "limit") == 100
    assert server._clamp_int(0, 3, 1, 10, "comment_depth") == 1
    assert server._clamp_int(25, 3, 1, 10, "comment_depth") == 10
    for bad in ("10", 1.5, True, False):
        with pytest.raises(ValueError, match="must be an integer"):
            server._clamp_int(bad, 10, 1, 100, "limit")