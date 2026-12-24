"""No model is asked here. Run: python -m pytest"""
import datetime, json, sys, threading, urllib.error, urllib.request
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import scrawl

DAY = "2026-12-25"
def q(i, **k): return {"id": f"{i:08x}", "note": "Linux", "page": i, "question": "q", "answer": "a", "added": DAY, "due": DAY, "step": 0, "seen": 0, **k}
def later(n): return str(datetime.date.fromisoformat(DAY) + datetime.timedelta(days=n))


def test_five_a_day_and_the_same_five():
    d = {"questions": [q(i) for i in range(20)]}; first = scrawl.todays(d, DAY); scrawl.answered(first[0], True, DAY); scrawl.answered(first[1], False, DAY)
    assert len(first) == 5 and {x["id"] for x in scrawl.todays(d, DAY)} == {x["id"] for x in first}


def test_wrong_ones_come_back_first_and_right_ones_wait_longer():
    a, b = q(1), q(2); scrawl.answered(a, True, DAY); scrawl.answered(b, False, DAY); assert (a["due"], b["due"]) == (later(1), later(1))
    scrawl.answered(a, True, later(1)); assert a["due"] == later(4)
    d = {"questions": [q(i) for i in range(3, 20)] + [a, b]}; five = scrawl.todays(d, later(2)); assert five[0] is b and a not in five
    for _ in range(9): scrawl.answered(a, True, DAY)
    assert a["due"] == later(80)


def test_never_two_from_one_page(): assert len(scrawl.todays({"questions": [q(1), q(1, id="ffffffff"), q(2)]}, DAY)) == 2
def test_newest_notes_first(): assert [x["page"] for x in scrawl.todays({"questions": [q(1, added="2026-01-01"), q(2)]}, DAY)] == [2, 1]


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(scrawl, "QUIZ", tmp_path / "quiz.json"); monkeypatch.setattr(scrawl, "VAULT", tmp_path); today = str(datetime.date.today())
    scrawl.save({"token": "secret", "pages": [], "questions": [q(1, due=today, added=today)]}); (tmp_path / "Linux/pages").mkdir(parents=True); (tmp_path / "Linux/pages/Linux 01.png").write_bytes(b"\x89PNG page")
    srv = scrawl.http.server.ThreadingHTTPServer(("127.0.0.1", 0), scrawl.Page); threading.Thread(target=srv.serve_forever, daemon=True).start()
    def go(path, body=None):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/{path}", data=body)) as r: return r.status, r.read()
        except urllib.error.HTTPError as e: return e.code, e.read()
    yield go
    srv.shutdown()


def test_strangers_get_nothing(site):
    for path in ("", "today", "nope/today", "secret/../quiz.json", "secret/page/../../quiz.json", "secret/page/zzzzzzzz"): assert site(path)[0] == 404
    assert site("nope/answer/00000001", b"\x89PNG")[0] == 404


def test_answering(site, monkeypatch):
    monkeypatch.setattr(scrawl, "ask", lambda *a, **k: {"read": "x", "right": True, "why": "yes"})
    assert "answer" not in json.loads(site("secret/today")[1])[0] and site("secret/page/00000001")[1] == b"\x89PNG page"      # the answer isn't sent before you write yours
    assert site("secret/answer/00000001", b"not a picture")[0] == 404
    got = json.loads(site("secret/answer/00000001", b"\x89PNG me")[1]); assert got["right"] and got["answer"] == "a"
    site("secret/answer/00000001", b"\x89PNG me"); assert scrawl.load()["questions"][0]["seen"] == 1      # a second tap doesn't count twice
    assert json.loads(site("secret/today")[1])[0]["done"]


def test_links(site, tmp_path, monkeypatch):
    monkeypatch.setattr(scrawl, "VAULT", tmp_path / "v/scrawl"); (tmp_path / "v/ctf").mkdir(parents=True); filler = "the page and some more words that everyone writes in every single note they ever make about anything at all, again and again and again "
    (tmp_path / "v/ctf/lights.md").write_text(f"# Lights\n{filler} gaussian elimination over gf2 with xor\n## Other\n{filler}\n"); (tmp_path / "v/ctf/empty.md").write_text("# T\n<!-- gaussian elimination xor -->\n")
    assert [(i, f, h) for i, f, h, _ in scrawl.candidates(["gaussian elimination uses xor", "nothing shared here"], tmp_path / "v/scrawl/Linux")] == [(0, "ctf/lights", "Lights")]
    monkeypatch.setattr(scrawl, "ask", lambda *a, **k: {"keep": [{"pair": 0, "why": "used to solve it"}, {"pair": 9, "why": "made up"}]})
    assert scrawl.related(["gaussian elimination uses xor", "x"], tmp_path / "v/scrawl/Linux") == [[("ctf/lights", "Lights", "used to solve it")], []]


def test_your_own_edits_are_never_overwritten(site, tmp_path):
    f = tmp_path / "a.md"; scrawl.put(f, "one"); scrawl.put(f, "two"); assert f.read_text() == "two"
    f.write_text("two, and my own line"); scrawl.put(f, "three")
    assert f.read_text() == "two, and my own line" and (tmp_path / "a (read again).md").read_text() == "three"
