"""No model and no website is asked here. Run: python -m pytest"""
import datetime, json, os, subprocess, sys, threading, time, urllib.error, urllib.request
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
    monkeypatch.setattr(sources, "tldr", {"chmod": "# chmod\n> Change permissions.\n> More information: <https://gnu.org/chmod>.\n`chmod -R u+x x`", "grep": "`grep -i x` `--color`"}.get); monkeypatch.setattr(sources, "man", lambda n: {"tar": "-x, --extract\n -z\n -f, --file=ARCHIVE", "find": "-perm mode\n -type c", "git-commit": "-m <msg>", "git": "git", "ls": "-l -t -r"}.get(n, ""))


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

GOT = {"main": "Files have owners.", "sections": [{"heading": "Rights", "points": ["r is 4", "invented"]}], "added": ["Folders need x"], "commands": [{"command": "chmod -R 755 a", "does": "opens it"}, {"command": "chmod --banana a", "does": "?"}], "tools": [{"name": "chmod", "why": "rights"}, {"name": "frob", "why": "?"}], "code": [{"lang": "python", "code": "print(4+2", "shows": "x"}, {"lang": "bash", "code": "ls -l", "shows": "a list"}], "wrong": [{"wrote": "w is 3", "right": "2"}], "products": ["sudo"], "search": []}
def fake(prompt, shape, image=None, not_by=None):
    p = shape["properties"]
    if "main" in p: return json.loads(json.dumps(GOT))
    if "verdicts" in p: return {"verdicts": [{"claim": int(l.split(".")[0]), "ok": "invented" not in l} for l in prompt.split("CLAIMS\n")[1].splitlines() if l[:1].isdigit()]}
    if "questions" in p: return {"questions": [{"heading": "Rights", "question": "what is r?", "answer": "4"}, {"heading": "nope", "question": "?", "answer": "?"}]}
    if "keep" in p: return {"keep": [{"item": 0, "section": 0, "why": "it was attacked"}, {"item": 99, "section": 99, "why": "made up"}]}
    if "markdown" in p: return {"markdown": "handwritten " * 30}
    return {"read": "x", "right": "good" in prompt, "why": "because"}


@pytest.fixture
def world(home, manuals, monkeypatch):
    monkeypatch.setattr(scrawl, "ask", fake); monkeypatch.setattr(sources, "exploited", lambda *a: [{"date": DAY, "title": "CVE-1: hole", "about": "bad", "link": "https://nvd.nist.gov/vuln/detail/CVE-1", "kind": "being attacked right now"}]); monkeypatch.setattr(sources, "stories", lambda *a: [])
    r = home / "repo/content/weekly"; r.mkdir(parents=True); (r / "one.md").write_text("---\ntitle: \"Week: one\"\n---\n" + "rights of files " * 20); (r / "draft.md").write_text("---\ndraft: true\n---\n" + "x " * 99); (r / "_index.md").write_text("x " * 99); (r / "short.md").write_text("just a line")
    run = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=home / "repo", check=True, capture_output=True); run("init", "-q"); run("add", "-A"); run("commit", "-qm", "x"); return home


def test_from_github_to_a_note(world):
    assert scrawl.pull() == 1 and scrawl.pull() == 0; f = world / "vault/scrawl/Week one/Week one.md"; t = f.read_text()
    for x in ("Files have owners.", "- r is 4", "- Folders need x", "chmod -R 755 a    # opens it", "[chmod](https://gnu.org/chmod): rights", "```bash\nls -l\n```", "CVE-1", "You wrote: w is 3 → 2", "left out because", "chmod has no --banana"): assert x in t, x
    assert "- invented" not in t.split("[!info]")[0] and "print(4+2" not in t and "frob" not in t and "made up" not in t
    d = scrawl.load(); assert [x["page"] for x in d["questions"]] == ["Rights"] and d["questions"][0]["due"] == str(datetime.date.today() + datetime.timedelta(days=1)) and scrawl.todays(d, scrawl.today()) == []


@pytest.fixture
def scan(world, monkeypatch):
    """A repo with one scan of three pages. Pages in `bad` can't be read, `asked` is every page an agent was asked for."""
    r = world / "repo"; subprocess.run(["magick", *[x for c in ("white", "gray", "black") for x in ("-size", "200x200", f"xc:{c}")], str(r / "Scan.pdf")], check=True); (r / "content/weekly/one.md").unlink()
    subprocess.run(["git", "add", "-A"], cwd=r, check=True); subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "scan"], cwd=r, check=True)
    bad, asked, order = set(), [], [subprocess.run(["pdftoppm", "-r", "110", "-f", str(n), "-l", str(n), "-png", str(r / "Scan.pdf")], capture_output=True, check=True).stdout for n in (1, 2, 3)]
    def ask(prompt, shape, image=None, not_by=None):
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
    agents.tired.clear(); assert [scrawl.pull() for _ in range(5)] == [0, 0, 0, 1, 0] and "Not in here: page 2 of your notes" in f.read_text()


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
