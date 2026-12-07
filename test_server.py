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
    def __init__(self, id36, body):
        self.id36 = id36
        self.body = body
        self.author_display_name = "u"
        self.score = 1


def make_chain(depth, top):
    """Build a comment chain of the given depth under one top-level node."""
    node = None
    for d in range(depth, 0, -1):
        node = Node(FakeComment(f"c{d}", f"body{d}"), [node] if node else [])
    return Node(FakeComment(top, "top"), [node])


@pytest.fixture()
def reddit(monkeypatch):
    srv = server.RedditServer()
    return srv


def tree_depth(comment):
    if not comment.replies:
        return 1
    return 1 + max(tree_depth(c) for c in comment.replies)


def test_comment_depth_parameter_is_honored(reddit):
    node = make_chain(depth=9, top="t1")
    tree = types.SimpleNamespace(children=[node])
    reddit.client.p = types.SimpleNamespace(
        comment_tree=types.SimpleNamespace(fetch=lambda pid, sort, limit: tree)
    )
    shallow = reddit.get_post_comments("p", limit=10, depth=2)
    deep = reddit.get_post_comments("p", limit=10, depth=9)
    assert tree_depth(shallow[0]) == 2
    assert tree_depth(deep[0]) == 9


def test_get_post_content_threads_depth(reddit):
    node = make_chain(depth=9, top="t1")
    tree = types.SimpleNamespace(children=[node])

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
        comment_tree=types.SimpleNamespace(fetch=lambda pid, sort, limit: tree),
    )
    detail = reddit.get_post_content("p", comment_limit=10, comment_depth=5)
    assert tree_depth(detail.comments[0]) == 5


@pytest.mark.parametrize("bad", [0, 101, -3, 1000, "10", 1.5, True])
def test_bounded_int_rejects_out_of_range(bad):
    with pytest.raises(ValueError, match="limit must be an integer"):
        server._bounded_int(bad, 10, 1, 100, "limit")


def test_bounded_int_defaults_and_edges():
    assert server._bounded_int(None, 10, 1, 100, "limit") == 10
    assert server._bounded_int(1, 10, 1, 100, "limit") == 1
    assert server._bounded_int(100, 10, 1, 100, "limit") == 100
    assert server._bounded_int(3, 3, 1, 10, "comment_depth") == 3