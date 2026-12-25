"""No model and no website is asked here. Run: python -m pytest"""
import contextlib, io, datetime, json, os, subprocess, sys, threading, time, urllib.error, urllib.request
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
import agents, scrawl, sources

DAY = "2026-12-25"
def q(i, **k): return {"id": f"{i:08x}", "note": "Linux", "page": f"part {i}", "file": "", "own": "x", "question": "q", "answer": "a", "added": DAY, "due": DAY, "step": 0, "seen": 0, **k}
def later(n): return str(datetime.date.fromisoformat(DAY) + datetime.timedelta(days=n))


@pytest.fixture
def home(tmp_path, monkeypatch):
    for n in ("vault", "cache"): (tmp_path / n).mkdir()
    monkeypatch.setattr(scrawl, "HOME", tmp_path / "home"); monkeypatch.setattr(scrawl, "CACHE", tmp_path / "cache"); d = scrawl.load(); d.update(token="secret", vault=str(tmp_path / "vault"), repo=str(tmp_path / "repo")); scrawl.save(d); (tmp_path / "vault/scrawl").mkdir(); return tmp_path


# ---------- agents ----------

def test_finds_the_json_in_what_an_agent_says():
    assert agents.parse('Sure! {"a": 1}\n```json\n{"a": {"b": [1, 2, 3]}, "c": "x\ny"}\n```\n\x1b[0m > plan') == {"a": {"b": [1, 2, 3]}, "c": "x\ny"}
    assert agents.parse("no idea, sorry {") is None


def test_only_the_right_shape_counts():
    shape = {"type": "object", "properties": {"ok": {"type": "boolean"}, "l": {"type": "array", "items": {"type": "integer"}}}}
    assert agents.wrong({"ok": True, "l": [1]}, shape) is None and agents.wrong(agents.sample(shape), shape) is None
    assert "l is missing" in agents.wrong({"ok": True}, shape) and "l[1]" in agents.wrong({"ok": True, "l": [1, "2"]}, shape) and agents.wrong({"ok": 1, "l": []}, shape) and agents.wrong({"ok": True, "l": [True]}, shape)


def test_a_bad_agent_gets_one_more_try_and_then_the_next_one_goes(monkeypatch):
    seen = []; monkeypatch.setattr(agents, "agents", lambda: ["blind", "liar", "good"]); monkeypatch.setattr(agents, "sees", lambda a: a != "blind")
    monkeypatch.setattr(agents, "run", lambda a, p, i=None, limit=0: seen.append(a) or ('{"ok": true}' if a == "good" else "I can't"))
    shape = {"type": "object", "properties": {"ok": {"type": "boolean"}}}; assert agents.ask("x", shape, b"png") == {"ok": True} and seen == ["liar", "liar", "good"] and agents.last == "good"
    seen.clear(); monkeypatch.setattr(agents, "agents", lambda: ["good", "liar"]); agents.ask("x", shape, not_by="good"); assert seen == ["liar", "liar", "good"]      # nobody checks their own work if someone else can
    monkeypatch.setattr(agents, "agents", lambda: ["liar"])
    with pytest.raises(RuntimeError): agents.ask("x", shape)


def test_a_slow_agent_gets_company_and_is_stopped(monkeypatch, tmp_path):
    shape = {"type": "object", "properties": {"ok": {"type": "boolean"}}}; late = tmp_path / "late"; monkeypatch.setattr(agents, "PATIENCE", (.2, .2)); monkeypatch.setattr(agents, "slow", set())
    monkeypatch.setattr(agents, "agents", lambda: [f"bash -c 'sleep 2; touch {late}' {{prompt}}", """bash -c 'echo "{\\"ok\\": true}"' {prompt}"""]); t = time.time(); assert agents.ask("x", shape) == {"ok": True} and time.time() - t < 1; time.sleep(2.2); assert not late.exists()


def test_out_of_quota_is_asked_once_and_then_left_alone(monkeypatch):
    seen = []; shape = {"type": "object", "properties": {"ok": {"type": "boolean"}}}; monkeypatch.setattr(agents, "tired", {}); monkeypatch.setattr(agents, "agents", lambda: ["opencode opencode/a-free", "opencode opencode/b-free", "claude x"])
    def run(a, p, i=None, limit=0):
        seen.append(a)
        if "free" in a: raise agents.Tired("Free usage limit reached")
        return '{"ok": true}'
    monkeypatch.setattr(agents, "run", run); agents.ask("x", shape); agents.ask("x", shape); assert seen == ["opencode opencode/a-free", "claude x", "claude x"]


def test_any_command_can_be_the_agent_and_a_stuck_one_is_stopped(monkeypatch):
    monkeypatch.setenv("SCRAWL_AGENT", "echo {prompt}; claude haiku"); assert agents.agents() == ["echo {prompt}", "claude haiku"]; assert agents.run("echo {prompt}", 'say "hi"; $HOME') == 'say "hi"; $HOME\n'
    assert agents.run("echo {prompt}", "x", b"png") == ""      # no {image}, so it can't have seen it
    t = time.time()
    with pytest.raises(subprocess.TimeoutExpired): agents.run("bash -c 'sleep 30 & sleep 30' {prompt}", "x", limit=1)
    assert time.time() - t < 5


# ---------- commands and news ----------

@pytest.fixture
def manuals(monkeypatch):
    monkeypatch.setattr(sources, "get", lambda *a: None); monkeypatch.setattr(sources, "PAGES", {})      # no internet in here
    monkeypatch.setattr(sources, "tldr", lambda n, *systems: None if systems else {"chmod": "# chmod\n> Change permissions.\n> More information: <https://gnu.org/chmod>.\n`chmod -R u+x x`", "grep": "`grep -i x` `--color`"}.get(n)); monkeypatch.setattr(sources, "man", lambda n: {"tar": "-x, --extract\n -z\n -f, --file=ARCHIVE", "find": "-perm mode\n -type c", "git-commit": "-m <msg>", "git": "git", "ls": "-l -t -r"}.get(n, ""))


@pytest.mark.parametrize("line", ["chmod -R 755 a b", "sudo chmod u+x a", "ls -ltr | grep -i conf > out.txt", "find / -perm -4000 -type f 2>/dev/null", "tar -xzf a.tgz", "tar --file=a -x", "git commit -m 'it is -Q'", "cd /tmp && ls -l; ./run.sh --whatever", "A=1 ls -l"])
def test_real_commands_pass(manuals, line): assert sources.check(line) is None
@pytest.mark.parametrize("line,why", [("chmod --banana a", "--banana"), ("ls -lQ", "-lQ"), ("frob -x", "frob"), ("ls -l | frob", "frob"), ("ls 'x", "quotes"), ("", "empty")])
def test_made_up_ones_dont(manuals, line, why): assert why in sources.check(line)
def test_tools_come_with_their_real_page(manuals): assert sources.about("chmod") == ("https://gnu.org/chmod", "Change permissions.") and sources.about("frob") is None


def test_news_is_about_the_product_and_recent(monkeypatch):
    v = lambda i, day, product: {"cveID": f"CVE-{i}", "vendorProject": "V", "product": product, "vulnerabilityName": "hole", "shortDescription": "bad", "dateAdded": day}
    monkeypatch.setattr(sources, "get", lambda *a: json.dumps({"vulnerabilities": [v(1, "2026-12-01", "Sudo"), v(2, "2020-01-01", "Sudo"), v(3, "2026-12-20", "Pseudology"), v(4, "2026-12-24", "sudo")]}))
    assert [x["title"][:5] for x in sources.exploited(["sudo"], DAY)] == ["CVE-4", "CVE-1"]
    monkeypatch.setattr(sources, "get", lambda *a: None); assert sources.exploited(["sudo"], DAY) == [] == sources.stories(["x"], DAY)      # no internet, still a note


# ---------- notes ----------

GOT = {"main": "Files have owners.", "sections": [{"heading": "Rights", "points": ["r is 4", "invented"]}], "added": [{"fact": "Folders need x", "search": "folders"}, {"fact": "Nobody says this", "search": "x"}], "commands": [{"command": "chmod -R 755 a", "does": "opens it", "look": "Look for `x`"}, {"command": "chmod --banana a", "does": "?"}], "tools": [{"name": "chmod", "why": "rights"}, {"name": "frob", "why": "?"}], "code": [{"lang": "python", "code": "print(4+2", "shows": "x"}, {"lang": "bash", "code": "ls -l", "shows": "a list"}], "wrong": [{"wrote": "w is 3", "right": "2"}], "products": ["sudo"], "search": [], "tags": ["files", "SUID", "7"], "next": [{"name": "ACLs", "why": "finer rights.", "search": "acl"}, {"name": "nonsense", "why": "?", "search": "?"}]}
def fake(prompt, shape, image=None, not_by=None, hard=False):
    p = shape["properties"]
    if "main" in p: return json.loads(json.dumps(GOT))
    if "verdicts" in p: return {"verdicts": [{"claim": int(l.split(".")[0]), "ok": "invented" not in l} for l in prompt.split("CLAIMS\n")[1].splitlines() if l[:1].isdigit()]}
    if "questions" in p: return {"questions": [{"heading": "Rights", "question": "what is r?", "answer": "4"}, {"heading": "nope", "question": "?", "answer": "?"}]}
    if "keep" in p: return {"keep": [{"item": 0, "section": 0, "why": "it was attacked"}, {"item": 99, "section": 99, "why": "made up"}]}
    if "markdown" in p: return {"markdown": "handwritten " * 30}
    return {"read": "x", "right": "good" in prompt, "why": "because"}


@pytest.fixture
def world(home, manuals, monkeypatch):
    monkeypatch.setattr(scrawl, "proven", lambda facts: {"Folders need x": "https://e.org", "ACLs: finer rights.": "https://wiki.archlinux.org/title/ACL"}); monkeypatch.setattr(scrawl, "ask", fake); monkeypatch.setattr(sources, "page", lambda n, s: "https://wiki.archlinux.org/title/ACL" if n == "ACLs" else None); monkeypatch.setattr(sources, "exploited", lambda *a: [{"date": DAY, "title": "CVE-1: hole", "about": "bad", "link": "https://nvd.nist.gov/vuln/detail/CVE-1", "kind": "being attacked right now"}]); monkeypatch.setattr(sources, "stories", lambda *a: [])
    r = home / "repo/content/weekly"; r.mkdir(parents=True); (r / "one.md").write_text("---\ntitle: \"Week: one\"\n---\n" + "rights of files " * 20); (r / "draft.md").write_text("---\ndraft: true\n---\n" + "x " * 99); (r / "_index.md").write_text("x " * 99); (r / "short.md").write_text("just a line")
    run = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=home / "repo", check=True, capture_output=True); run("init", "-q"); run("add", "-A"); run("commit", "-qm", "x"); return home


def test_from_github_to_a_note(world):
    assert scrawl.pull() == 1 and scrawl.pull() == 0; f = world / "vault/scrawl/Week one/Week one.md"; t = f.read_text()
    for x in ("Files have owners.", "- r is 4", "- Folders need x ([source](https://e.org))", "Nobody says this (no page", "#files #suid\n\nFiles have owners.", "## Try one by one\n### opens it\n```bash\nchmod -R 755 a\n```\nCheck: `x`. [Manual](https://gnu.org/chmod)", "- [ACLs](https://wiki.archlinux.org/title/ACL): finer rights\n", "**Tools:** [chmod](https://gnu.org/chmod)", "> ```bash\n> ls -l\n> ```", "CVE-1", "~~w is 3~~ → 2", "left out because", "chmod has no --banana"): assert x in t, x
    assert "- invented" not in t.split("[!info]")[0] and "print(4+2" not in t and "frob" not in t and "made up" not in t and "nonsense" not in t
    d = scrawl.load(); assert [x["page"] for x in d["questions"]] == ["Rights"] and d["questions"][0]["due"] == str(datetime.date.today() + datetime.timedelta(days=1)) and scrawl.todays(d, scrawl.today()) == []


@pytest.fixture
def scan(world, monkeypatch):
    """A repo with one scan of three pages. Pages in `bad` can't be read, `asked` is every page an agent was asked for."""
    r = world / "repo"; subprocess.run(["magick", *[x for c in ("white", "gray", "black") for x in ("-size", "200x200", f"xc:{c}")], str(r / "Scan.pdf")], check=True); (r / "content/weekly/one.md").unlink()
    subprocess.run(["git", "add", "-A"], cwd=r, check=True); subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "scan"], cwd=r, check=True)
    bad, asked, order = set(), [], [subprocess.run(["pdftoppm", "-r", "110", "-f", str(n), "-l", str(n), "-png", str(r / "Scan.pdf")], capture_output=True, check=True).stdout for n in (1, 2, 3)]
    def ask(prompt, shape, image=None, not_by=None, hard=False):
        if image:
            n = order.index(image) + 1; asked.append(n)
            if n in bad: raise RuntimeError("no agent gave a usable answer")
            return {"markdown": f"page{n} says something about rights " * 9}
        return fake(prompt, shape, image, not_by)
    monkeypatch.setattr(scrawl, "ask", ask); monkeypatch.setattr(agents, "agents", lambda: ["x"]); monkeypatch.setattr(agents, "sees", lambda a: True); monkeypatch.setattr(agents, "tired", {}); return world / "vault/scrawl/Scan/Scan.md", bad, asked


def test_an_upload_isnt_done_until_every_page_is_read(scan):
    f, bad, asked = scan; bad.update({1, 2, 3}); assert scrawl.pull() == 0 and not f.exists()
    bad.clear(); bad.add(2); assert scrawl.pull() == 0 and not f.exists(); asked.clear()
    bad.clear(); assert scrawl.pull() == 1 and asked == [2] and "Not in here" not in f.read_text() and scrawl.pull() == 0 and not scrawl.load()["tries"]


def test_a_page_nobody_can_read_doesnt_hold_up_the_rest_forever(scan, monkeypatch):
    f, bad, asked = scan; bad.add(2); agents.tired["free models"] = time.monotonic() + 99
    for _ in range(6): assert scrawl.pull() == 0      # out of quota isn't a failed try
    agents.tired.clear(); assert [scrawl.pull() for _ in range(5)] == [0, 0, 0, 1, 0] and "Page 2 of your notes" in f.read_text()


def test_posts_keep_their_pictures(tmp_path):
    for n, t in {"content/w/a/index.md": "x", "content/w/a/p1.png": "", "content/b.md": "![](/img/z.jpg)", "static/img/z.jpg": "", "notes/Linux.pdf": "", "README.md": "x", "themes/t/a.md": "x"}.items(): (tmp_path / n).parent.mkdir(parents=True, exist_ok=True); (tmp_path / n).write_text(t)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True); subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    assert {n: [f.name for f in fs] for n, fs in scrawl.bundles(tmp_path)} == {"a": ["index.md", "p1.png"], "b": ["b.md", "z.jpg"], "Linux": ["Linux.pdf"]}


def test_your_own_edits_are_never_overwritten(home):
    f = home / "a.md"; scrawl.put(f, "one"); scrawl.put(f, "two"); assert f.read_text() == "two"
    f.write_text("two, and my own line"); scrawl.put(f, "three"); assert f.read_text() == "two, and my own line" and (home / "a (read again).md").read_text() == "three"


def test_what_you_get_wrong_is_marked_until_its_right(world):
    scrawl.pull(); f = world / "vault/scrawl/Week one/Week one.md"; d = scrawl.load(); i = d["questions"][0]["id"]; f.write_text(f.read_text() + "my own line\n"); before = f.read_text()
    scrawl.mark(i, "bad"); assert "## Rights\n> [!warning] Come back to this" in f.read_text() and "my own line" in f.read_text() and "[[Week one#Rights]]" in (world / "vault/scrawl/Come back to these.md").read_text()
    d = scrawl.load(); d["questions"][0]["day"] = "2026-01-01"; scrawl.save(d); scrawl.mark(i, "good"); assert f.read_text() == before and "Nothing right now" in (world / "vault/scrawl/Come back to these.md").read_text()


# ---------- questions ----------

def test_five_a_day_and_the_same_five():
    d = {"questions": [q(i) for i in range(20)]}; first = scrawl.todays(d, DAY); scrawl.answered(first[0], True, DAY); scrawl.answered(first[1], False, DAY)
    assert len(first) == 5 and {x["id"] for x in scrawl.todays(d, DAY)} == {x["id"] for x in first}


def test_wrong_ones_come_back_first_and_right_ones_wait_longer():
    a, b = q(1), q(2); scrawl.answered(a, True, DAY); scrawl.answered(b, False, DAY); assert (a["due"], b["due"]) == (later(1), later(1))
    scrawl.answered(a, True, later(1)); assert a["due"] == later(4)
    d = {"questions": [q(i) for i in range(3, 20)] + [a, b]}; five = scrawl.todays(d, later(2)); assert five[0] is b and a not in five


def test_different_parts_first_and_newest_notes_first():
    assert [x["id"][-1] for x in scrawl.todays({"questions": [q(1), q(2, page="part 1"), q(3)]}, DAY)][2:] in (["1"], ["2"])
    assert [x["page"] for x in scrawl.todays({"questions": [q(1, added="2026-01-01"), q(2)]}, DAY)] == ["part 2", "part 1"]


def test_the_page_on_the_ipad(world):
    scrawl.pull(); d = scrawl.load(); d["questions"][0]["due"] = scrawl.today(); scrawl.save(d); i = d["questions"][0]["id"]
    srv = scrawl.http.server.ThreadingHTTPServer(("127.0.0.1", 0), scrawl.Page); threading.Thread(target=srv.serve_forever, daemon=True).start()
    def go(path, body=None):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/{path}", data=body)) as r: return r.status, r.read()
        except urllib.error.HTTPError as e: return e.code, e.read()
    for p in ("", "today", "nope/today", "secret/../notes.json", "secret/answer"): assert go(p)[0] == 404
    assert go(f"nope/answer/{i}", b"good")[0] == 404 and "answer" not in json.loads(go("secret/today")[1])[0]      # the answer isn't sent before you give yours
    got = json.loads(go(f"secret/answer/{i}", b"good")[1]); assert got["right"] and got["answer"] == "4" and got["own"] == "r is 4"
    go(f"secret/answer/{i}", b"\x89PNG bad"); assert scrawl.load()["questions"][0]["seen"] == 1 and json.loads(go("secret/today")[1])[0]["right"]; srv.shutdown()      # a second try doesn't count


# ---------- the page: handing in, watching, reading ----------

@pytest.fixture
def desk(scan):
    srv = scrawl.http.server.ThreadingHTTPServer(("127.0.0.1", 0), scrawl.Page); srv.daemon_threads = True; threading.Thread(target=srv.serve_forever, daemon=True).start(); scrawl.work.clear()
    def go(path, body=None, **head):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/secret/{path}", data=body, headers=head), timeout=20) as r: got = r.read(); return r.status, json.loads(got) if "json" in r.headers["Content-Type"] else got
        except urllib.error.HTTPError as e: return e.code, e.read()
    def until(name, *steps):
        for _ in range(200):
            if scrawl.work.get(name, {}).get("step") in steps: return scrawl.work[name]
            time.sleep(.05)
        raise AssertionError(scrawl.work)
    yield go, until, scan[1], scan[2], Path(scan[0]).parents[2] ; srv.shutdown()


def pages(home): return next(Path(home).rglob("Scan.pdf")).read_bytes()


def test_hand_in_a_scan_and_read_it(desk, home):
    go, until, bad, asked, _ = desk; name = go("new", b'{"name": "My/../pages"}')[1]["name"]; assert "/" not in name and go("new", json.dumps({"name": name}).encode())[1]["name"] == name + " 2"
    n = scrawl.urllib.parse.quote(name); assert go("in/" + n, pages(home), **{"X-Name": "..%2F..%2FScan.pdf"})[0] == 200 and go("read/" + n, b"{}")[0] == 200
    assert until(name, "done", "failed")["step"] == "done"; x = go("note/" + n)[1]
    assert not x["pics"] and len(x["texts"]) == 3 and all(t.startswith(f"page{i}") for i, t in enumerate(x["texts"], 1)) and "Files have owners." in x["short"] and x["questions"] == 1
    assert not (scrawl.HOME / "in" / name).exists() and not [f for d in (scrawl.HOME, scrawl.out()) for f in d.rglob("*.png")] and go(f"pic/{n}/x.png")[0] == 404      # none of the handwriting stays
    row = next(r for r in go("notes")[1]["notes"] if r["name"] == name); assert row["pages"] == 3 and row["short"] and row["work"] is None
    assert [q["note"] for q in go(f"today?note={n}")[1]] == [name] and go("today")[1] == []      # right now if you ask for it, otherwise from tomorrow


def test_pages_that_couldnt_be_read_are_the_only_ones_read_again(desk, home):
    go, until, bad, asked, _ = desk; bad.add(2); go("new", b'{"name": "A"}'); go("in/A", pages(home), **{"X-Name": "Scan.pdf"}); go("read/A", b"{}"); w = until("A", "failed"); assert "1 of 3" in w["why"]
    x = go("note/A")[1]; assert x["texts"][0].startswith("page1") and x["texts"][1] is None and x["short"] == ""; bad.clear(); asked.clear(); go("read/A", b"{}"); time.sleep(.1); until("A", "done"); assert set(asked) == {2}


def test_what_the_page_wont_take(desk, home):
    go, until, *_ = desk; go("new", b'{"name": "B"}')
    assert go("in/B", b"x", **{"X-Name": "run.sh"})[0] == 400 and go("in/nope", b"x", **{"X-Name": "a.pdf"})[0] == 404 and go("in/..", b"x", **{"X-Name": "a.pdf"})[0] == 404 and go("new", b"not json")[0] == 400
    for p in ("note/..", "note/../notes", "pic/B/..%2F..%2Fnotes.json", "pic/../notes.json", "note/nope"): assert go(p)[0] == 404, p
    go("in/B", b"this isn't a pdf", **{"X-Name": "a.pdf"}); go("read/B", b"{}"); assert "Is it a PDF" in until("B", "failed")["why"]


def test_an_open_page_hears_what_happens(desk):
    go, *_ = desk; q = scrawl.queue.Queue(); scrawl.listeners.append(q); scrawl.going("C", step="reading", pages=4); scrawl.going("C", read=1); scrawl.listeners.remove(q); assert [json.loads(q.get())["read"] for _ in range(2)] == [0, 1]


def test_a_note_from_the_first_version_is_shown_too(desk, home):
    f = scrawl.out() / "Old"; (f / "pages").mkdir(parents=True); [(f / "pages" / f"Old 0{i}.png").write_bytes(b"\x89PNG") for i in (1, 2)]
    (f / "Old.md").write_text("---\ntags: []\n---\n\n## first page\n\nrights of files and folders, again and again and again, r is 4, w is 2, x is 1, owner group others and more of it here so that it is a real page\n\n> [!quote]- Page 1, handwritten\n> ![[Old 01.png]]\n\nsecond page\n\n> [!quote]- Page 2, handwritten\n> ![[Old 02.png]]\n"); x = scrawl.shelf_note("Old"); assert x["texts"][0].startswith("## first page") and x["texts"][1:] == ["second page"] and x["old"] and not x["short"] and len(x["files"]) == 2
    go, until, *_ = desk; was = (f / "Old.md").read_text(); go("read/Old", b"{}"); until("Old", "done"); assert (scrawl.HOME / "old/Old/Old.md").read_text() == was and (f / "Old.md").read_text().startswith("#files #suid\n\nFiles have owners.") and not (f / "Old 01.png").exists()
    assert go("note/Old")[1]["texts"][1] == "second page"      # what was read stays, for the page


def test_a_long_notebook_becomes_one_short_note_per_topic(world, monkeypatch):
    units = [f"page {i} " + "rights of files " * 60 for i in range(1, 25)] + [""]; seen = []; plan = [{"title": "File/rights", "about": "who may do what.", "pages": [1, 2, 9, 99]}, {"title": "Big", "about": "the rest", "pages": list(range(3, 9)) + list(range(10, 23))}]
    def ask(prompt, shape, image=None, not_by=None, hard=False):
        if "topics" in shape["properties"]: return {"main": "Everything is a file.", "topics": plan}
        if "sections" in shape["properties"]: seen.append(prompt)
        return fake(prompt, shape, image, not_by)
    monkeypatch.setattr(scrawl, "ask", ask); front = scrawl.finish("Big", units); t = front.read_text(); f = front.parent
    assert front.name == "Big.md" and t.startswith("Everything is a file.") and "- **[[scrawl/Big/File rights|File rights]]** #files #suid\n\t- [[scrawl/Big/File rights#opens it|opens it]]\n- **[[scrawl/Big/Big basics|Big basics]]**" in t and t.count("CVE-1:") == 1 and len(t.split()) < 60
    assert "page 9 " in seen[0] + seen[1] and any("page 24 " in x and "page 22 " in x for x in seen)      # a page the agent forgot isn't lost
    assert list(scrawl.shelf_note("Big")["topics"]) == ["File rights", "Big basics"] and {Path(x["file"]).name for x in scrawl.load()["questions"]} == {"File rights.md", "Big basics.md"}
    (f / "Big basics.md").write_text("mine now"); plan[:] = [{"title": "Other", "about": "x", "pages": [1]}]; scrawl.finish("Big", units); assert sorted(x.name for x in f.glob("*.md")) == ["Big basics.md", "Big.md", "Other.md"]      # old topics go, except one you changed


def test_a_note_stays_a_glance():
    many = {**GOT, "sections": [{"heading": f"h{i}", "points": ["p"] * 9} for i in range(9)], "added": [{"fact": "a", "link": "u"}] * 9, "commands": [{"command": f"ls {i} | cat", "does": "lists."} for i in range(20)], "tools": [], "code": [], "news": [], "dropped": [], "next": []}
    t = scrawl.note(many); assert t.count("\n- p") == 20 and t.count("```bash\nls ") == 8 and t.count("### lists\n") == 8 and t.count("\n- a ([source](u))") == 3 and t.startswith("#files") and scrawl.parts("a\n\nb") == ["a\n\nb"] and "\n\n".join(scrawl.parts("word " * 400 + "\n\n" + "more " * 400)) == "word " * 400 + "\n\n" + "more " * 400


def test_claude_goes_first_and_gemini_gets_no_tools(monkeypatch, tmp_path):
    monkeypatch.delenv("SCRAWL_AGENT", raising=False); monkeypatch.setattr(agents.shutil, "which", lambda n: "/x"); monkeypatch.setattr(agents.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, agents.GEMINI + "\n", "")); assert agents.agents()[:3] == ["claude opus", "claude sonnet", "agy " + agents.GEMINI]
    monkeypatch.undo(); lock = Path(agents.__file__).parent / "lock.py"; ask = lambda call, *a: subprocess.run([sys.executable, str(lock), *a], input=json.dumps(call), capture_output=True, text=True).stdout
    assert "deny" in ask({"toolCall": {"name": "run_command", "args": {"CommandLine": "id"}}}, str(tmp_path / "p.png"))


def test_see_also_loses_the_sheets_that_are_gone(home):
    v = home / "vault/scrawl"; (v / "There.md").write_text("x"); links = "a\n\n**See also:** [[scrawl/Gone#RDP|RDP]], [[scrawl/There]]\n\nb\n"
    scrawl.put(v / "A.md", links); scrawl.put(v / "B.md", "a\n\n**See also:** [[scrawl/Gone]]\n\nb\n"); scrawl.put(v / "C.md", links); (v / "C.md").write_text(links + "mine")
    d = scrawl.load(); scrawl.loose(d); scrawl.save(d)
    assert (v / "A.md").read_text() == "a\n\n**See also:** [[scrawl/There]]\n\nb\n" and (v / "B.md").read_text() == "a\n\nb\n" and "Gone" in (v / "C.md").read_text()      # C is yours now
    assert scrawl.put(v / "A.md", "new").name == "A.md"


def test_a_topic_to_explore_is_a_real_page(monkeypatch):
    said = {"archlinux": ["Systemd/Timers", "Systemd"], "wikipedia": ["Capability-based security", "Coffee"]}
    monkeypatch.setattr(sources, "get", lambda url, days: json.dumps({"query": {"search": [{"title": t} for t in said["archlinux" if "archlinux" in url else "wikipedia"]]}})); assert sources.page("systemd timers", "systemd timers") == "https://wiki.archlinux.org/title/Systemd/Timers" and sources.page("tea", "green tea") is None
    monkeypatch.setattr(sources, "get", lambda url, days: '{"error": {}}'); assert sources.page("systemd timers", "x") is None


def test_the_agent_gets_manual_pages_your_style_and_your_own_notes(world, manuals, monkeypatch):
    seen = []; monkeypatch.setattr(scrawl, "ask", lambda p, shape, *a, **k: (seen.append(p), fake(p, shape, *a, **k))[1]); scrawl.remember("  more commands,\nfewer words "); scrawl.remember("more commands, fewer words"); scrawl.digest("then use chmod to change it, the way it is on this and that"); assert "Change permissions." in seen[0] and seen[0].count("- more commands, fewer words\n") == 1 and "Scheduled jobs" in seen[0] and seen[0].endswith("this and that")


def test_while_it_is_read_you_see_your_pages(desk, home):
    go, until, bad, *_ = desk; bad.add(2); go("new", b'{"name": "D"}'); go("in/D", pages(home), **{"X-Name": "Scan.pdf"}); go("read/D", b"{}"); until("D", "failed"); x = go("note/D")[1]; assert len(x["pics"]) == 3 and go("pic/D/" + scrawl.urllib.parse.quote(x["pics"][0]))[1][:4] == b"\x89PNG"


def test_two_notes_at_once_and_typed_text_that_is_long(desk, monkeypatch):
    go, until, *_ = desk; text = "\n\n".join(f"rights of files part {i} " + "word " * 200 for i in range(20)); plan = []
    def ask(prompt, shape, image=None, not_by=None, hard=False):
        if "topics" in shape["properties"]: plan.append(prompt.count("PAGE ")); return {"main": "m", "topics": [{"title": "One", "about": "x", "pages": [1]}, {"title": "Two", "about": "y", "pages": [2]}]}
        return fake(prompt, shape, image, not_by)
    monkeypatch.setattr(scrawl, "ask", ask)
    for n in ("E", "F"): go("new", json.dumps({"name": n}).encode()); go("in/" + n, text.encode(), **{"X-Name": "a.md"}); go(f"read/{n}", b"{}")
    for n in ("E", "F"): until(n, "done")
    assert {q["note"] for q in scrawl.load()["questions"]} == {"E", "F"}; scrawl.work.clear(); go("read/E", b"{}"); until("E", "done"); assert len(set(plan)) == 1 and plan[0] > 5      # made again, it's still split into pages


def test_switched_off_in_the_middle_it_goes_on_afterwards(desk, home, monkeypatch):
    go, until, *_ = desk; go("new", b'{"name": "G"}'); go("in/G", pages(home), **{"X-Name": "Scan.pdf"}); (scrawl.HOME / "in/empty").mkdir(); go("new", b'{"name": "Half"}'); go("in/Half", pages(home), **{"X-Name": "Scan.pdf"}); (scrawl.HOME / "ready").mkdir(); (scrawl.HOME / "ready/G").touch(); monkeypatch.setattr(scrawl.http.server.ThreadingHTTPServer, "serve_forever", lambda self: None); monkeypatch.setattr(scrawl, "pull", lambda: 0)
    scrawl.serve("0"); assert until("G", "done", "failed")["step"] == "done" and not (scrawl.HOME / "in/empty").exists() and "Half" not in [n for n, w in scrawl.work.items() if w["step"] in ("reading", "condensing", "done")]      # half an upload isn't a note


def test_windows_commands_are_looked_up_in_microsofts_docs(monkeypatch):
    docs = {"PowerShell-Docs/git": '{"tree": [{"path": "M/Get-Service.md"}]}', "windowsserverdocs/git": '{"tree": [{"path": "icacls.md"}]}', "Get-Service.md": "### -Name", "icacls.md": "/grant /remove"}
    monkeypatch.setattr(sources, "get", lambda url, days: next((t for k, t in docs.items() if k in url), None)); monkeypatch.setattr(sources, "PAGES", {("windows", "net"): "`net share`"})
    for ok in ("Get-Service -Name spooler | Where-Object {$_.Status -eq 'Running'}", r'icacls C:\Data /grant "joe:(OI)(CI)F"', "net share", r"C:\Windows\System32\icacls.exe C:\Data", "icacls Data /remove acl-backup.txt", "$PSVersionTable"): 
        if "Where-Object" in ok: docs["PowerShell-Docs/git"] = '{"tree": [{"path": "M/Get-Service.md"}, {"path": "M/Where-Object.md"}]}'; docs["Where-Object.md"] = "x"
        assert sources.check(ok, True) is None, ok
    for no in ("Get-Banana", "Get-Service -Banana", r"icacls C:\Data /banana", "frob", 'icacls "x', ""): assert sources.check(no, True), no


def test_the_agents_dont_keep_your_pages(monkeypatch):
    ran = []; monkeypatch.setattr(agents.subprocess, "run", lambda cmd, **k: ran.append(cmd)); agents.forget("agy", '{"event":"init","conversation_id":"ab-12"}'); agents.forget("opencode", '{"type":"text","sessionID":"ses_9Z"}'); agents.forget("claude", '"conversation_id":"x"'); time.sleep(.2)
    assert sorted(ran) == [["agy", "conversations", "clean", "--yes", "ab-12"], ["opencode", "session", "delete", "ses_9Z"]] and agents.parts('{"type":"step"}\n{"type":"text","part":{"text":"a"}}\n{"type":"text","part":{"text":"b"}}\nnoise') == "ab"


def test_a_fact_needs_a_sentence_on_a_real_page(manuals, monkeypatch):
    said = "Some words before. The x bit on a directory lets you enter it. " + "Something else entirely. " * 200; facts = [{"fact": f, "search": "folders"} for f in ("x on a folder lets you enter", "folders can fly", "folders are blue", "short")]
    monkeypatch.setattr(sources, "about_fact", lambda f, s: ["https://w.org/x"]); monkeypatch.setattr(sources, "text", lambda u: said)
    monkeypatch.setattr(scrawl, "ask", lambda *a, **k: {"found": [{"fact": 0, "quotes": ["The x bit on a 'directory' lets  you enter it."]}, {"fact": 1, "quotes": ["Folders have wings and they can fly."]}, {"fact": 2, "quotes": []}, {"fact": 3, "quotes": ["Some words"]}, {"fact": 3, "quotes": ["Some words before.", "Folders have wings and fly"]}, {"fact": 77, "quotes": ["Some words before. The x bit"]}]})
    assert scrawl.proven(facts) == {"x on a folder lets you enter": "https://w.org/x"} and scrawl.proven([]) == {}      # a made-up quote, none, one that's too short, and a fact that doesn't exist


def test_which_manual_a_line_belongs_to(manuals):
    assert [sources.first(l) for l in ("sudo chmod u+x a", "A=1 ls -l | grep x", "/usr/bin/find .", "echo 'x")] == ["chmod", "ls", "find", ""] and sources.first("Get-Service -Name x | select x", True) == "Get-Service" and sources.first(r"C:\\W\\icacls.exe C:\\", True) == "icacls"
    assert sources.manual("chmod")[0] == "https://gnu.org/chmod" and sources.manual("ls")[0] == "https://manned.org/ls" and sources.manual("frob") is None and "bash" in sources.check("ls | | x")


def test_a_site_that_says_slow_down_is_asked_again(monkeypatch):
    left, slept = [429, 429], []; monkeypatch.setattr(sources.time, "sleep", slept.append)
    def opens(req, timeout):
        assert "scrawl" not in req.headers["User-agent"]
        if left: raise sources.urllib.error.HTTPError(req.full_url, left.pop(), "slow down", {"Retry-After": "48"}, None)
        return contextlib.closing(io.BytesIO(b"the page"))
    monkeypatch.setattr(sources.urllib.request, "urlopen", opens); assert sources.fetch("https://w.org/a") == "the page" and slept == [49, 49]
    left[:] = [404]
    with pytest.raises(sources.urllib.error.HTTPError): sources.fetch("https://w.org/b")
    assert len(slept) == 2      # a page that isn't there is an answer


def test_wiki_markup_reads_like_the_page(monkeypatch):
    assert sources.plain("'''Hard links''' can't cross [[File system|file systems]].<ref>x</ref>{{Cite|a={{b}}}} Use {{ic|ln -s}} &amp; [https://a.b that].") == "Hard links can't cross file systems. Use ln -s & that."
    monkeypatch.setattr(sources, "get", lambda url, days: "#REDIRECT [[Zombie process#x]]" if "Defunct" in url else "A [[process]] that ended." if "Zombie_process" in url else None); assert sources.text("https://en.wikipedia.org/wiki/Defunct") == "A process that ended."


def test_a_picture_this_computer_cant_open_is_refused_right_away(desk):
    go, *_ = desk; go("new", b'{"name": "P"}'); code, said = go("in/P", b"not a photo", **{"X-Name": "IMG_1.heic"}); assert code == 400 and "JPEG" in (said if isinstance(said, dict) else json.loads(said))["error"] and not list((scrawl.HOME / "in/P").iterdir())
    assert go("in/P", b"x", **{"X-Name": "run.sh"})[0] == 400


def test_a_broken_pdf_says_so(desk):
    go, until, *_ = desk; go("new", b'{"name": "Q"}'); go("in/Q", b"%PDF-1.4 broken", **{"X-Name": "a.pdf"}); go("read/Q", b"{}"); assert "PDF" in until("Q", "failed")["why"]


def test_windows_lines_work_when_theyre_pasted():
    p = sources.pasted
    assert p(r"icacls C:\\users /grant joe:(OI)(CI)F") == r'icacls C:\\users /grant "joe:(OI)(CI)F"' and p("sc query state= all") == "sc.exe query state= all" and p("dir C:\\ /a") == "cmd /c dir C:\\ /a" and p("echo %PATH%") == "cmd /c echo %PATH%"
    for same in ("whoami /all", "dir", "Get-Service | Where-Object {$_.Status -eq 'Running'}", 'icacls C:\\x /grant "joe:(OI)F"', "cmd /c dir /a", "$PSVersionTable", "type notes.txt"): assert p(same) == same
    assert "PowerShell 5" in sources.check("ipconfig && whoami", True)


def test_a_link_is_about_the_thing_itself(monkeypatch):
    monkeypatch.setattr(sources, "text", lambda u: "" if u.endswith("/Pipe") else "words"); found = {}
    monkeypatch.setattr(sources, "titles", lambda api, q, most=4: found.get(q, []) if "wikipedia" in api else [])
    found.update({"DLL Hijacking": ["Hijacking"], "Effective Access checker": ["Windows 8"], "Process Explorer": ["Process Explorer"], "Pipe": ["Pipe"], "Service rights": ["Windows service"], "Windows service": ["Windows service"], "SetUID": ["Setuid"]})
    assert sources.page("DLL Hijacking", "DLL Hijacking") is None and sources.page("Effective Access checker", "Windows permissions") is None and sources.page("Pipe", "Pipe") is None      # that last one only lists what the word can mean
    assert sources.page("Process Explorer", "Process Explorer").endswith("Process_Explorer") and sources.page("SetUID", "SetUID").endswith("Setuid")


def test_microsofts_pages_are_a_source_for_windows(monkeypatch):
    base = "https://learn.microsoft.com/en-us/"; asked = []
    monkeypatch.setattr(sources, "get", lambda url, days: asked.append(url) or ('{"results": [{"url": "%sazure/x"}, {"url": "%swindows/win32/a"}, {"url": "%stroubleshoot/windows-server/b"}]}' % ((base,) * 3) if "api/search" in url else "---\ntitle: x\n---\nAn [ACE](y) is \\[checked\\]."))
    assert sources.learn("Windows DACL") == [base + "windows/win32/a", base + "troubleshoot/windows-server/b"] and "Windows+DACL&" in asked[0] and sources.text(base + "windows/win32/a").strip() == "An ACE is checked." and asked[-1].endswith("#text")


def test_a_wrong_hint_doesnt_cost_you_the_command(manuals, monkeypatch):
    seen = []
    def ask(prompt, shape, image=None, not_by=None, hard=False):
        got = fake(prompt, shape, image, not_by)
        if "verdicts" in shape["properties"]:
            lines = [l for l in prompt.split("CLAIMS\n")[1].split("\n") if l[:1].isdigit()]; seen.extend(lines); return {"verdicts": [{"claim": int(l.split(".")[0]), "ok": ". OUTPUT" not in l} for l in lines]}
        return got
    monkeypatch.setattr(scrawl, "ask", ask); monkeypatch.setattr(sources, "page", lambda n, s: None); monkeypatch.setattr(scrawl, "newsworthy", lambda g: []); g = scrawl.digest("folders need x " * 20)
    assert any(". OUTPUT of" in l for l in seen) and g["commands"] and not any(c["look"] for c in g["commands"])


def test_opus_writes_and_sonnet_does_the_rest(monkeypatch):
    monkeypatch.setattr(agents, "agents", lambda: ["claude opus", "claude sonnet", "agy g"]); assert agents.order(True)[0] == "claude opus" and agents.order(False) == ["claude sonnet", "claude opus", "agy g"]
    monkeypatch.setattr(agents, "agents", lambda: ["agy g", "claude sonnet"]); assert agents.order(False) == ["agy g", "claude sonnet"]      # your own order stays
    shape = {"type": "object", "properties": {"ok": {"type": "boolean"}}}; seen = []; monkeypatch.setattr(agents, "agents", lambda: ["claude opus", "claude sonnet", "agy g"]); monkeypatch.setattr(agents, "tired", {}); monkeypatch.setattr(agents, "slow", set())
    def run(agent, *a):
        seen.append(agent)
        if agent.startswith("claude"): raise agents.Tired("limit")
        return '{"ok": true}'
    monkeypatch.setattr(agents, "run", run); assert agents.ask("x", shape, hard=True) and seen == ["claude opus", "claude sonnet", "agy g"]      # when both are at their limit the free ones go on


def test_windows_facts_get_a_second_look_in_the_wikis(monkeypatch):
    asked = []; monkeypatch.setattr(scrawl, "proof", lambda fs: asked.append([(f["fact"], f.get("windows")) for f in fs]) or {f["fact"]: "u" for f in fs if f["fact"] == "a" or not f.get("windows") and f["fact"] == "b"})
    assert scrawl.proven([{"fact": x, "search": "", "windows": True} for x in "abc"]) == {"a": "u", "b": "u"} and asked == [[("a", True), ("b", True), ("c", True)], [("b", False), ("c", False)]]


def test_a_long_note_that_stopped_goes_on_where_it_was(monkeypatch, tmp_path):
    monkeypatch.setattr(scrawl, "kept", lambda n: tmp_path / n); made = []; half = scrawl.HALF("Linux", "my notes")
    assert half("sheet a", lambda: made.append("a") or {"tags": ["x"]}) == {"tags": ["x"]}
    again = scrawl.HALF("Linux", "my notes"); assert again("sheet a", lambda: made.append("again")) == {"tags": ["x"]} and made == ["a"]
    other = scrawl.HALF("Linux", "my notes, and one page more"); assert other("sheet a", lambda: "new") == "new"      # other notes, so everything is made again


def test_every_way_claude_says_that_the_limit_is_reached():
    import re
    for said in ("You've hit your session limit \u00b7 resets 4:20am", "You've hit your weekly limit", "You've hit your limit", "Claude usage limit reached"): assert re.search(agents.LIMIT, said, re.I), said
