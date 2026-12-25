"""Facts that don't come from a model: how commands really work, and what's being attacked right now."""
import datetime, io, json, re, shlex, subprocess, time, urllib.error, urllib.parse, urllib.request, zipfile
from pathlib import Path

CACHE = Path.home() / ".cache/scrawl/web"
BUILTIN = {"cd", "export", "alias", "unalias", "source", "umask", "jobs", "fg", "bg", "ulimit", "history", "set", "unset", "type", "read", "wait", "exec", "exit"}


def get(url, days):
    """A page, from the cache if it's fresh enough. None if it isn't there."""
    f = CACHE / re.sub(r"\W+", "_", url)[-150:]
    if f.is_file() and time.time() - f.stat().st_mtime < days * 86400: return f.read_text() or None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "scrawl"}), timeout=20) as r: text = r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        if e.code != 404: return f.read_text() if f.is_file() else None
        text = ""
    except OSError: return f.read_text() if f.is_file() else None
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text); return text or None


# ---------- commands ----------

def library():
    """Every tldr page in one file, fetched once a month."""
    f = CACHE.parent / "tldr.zip"
    if not f.is_file() or time.time() - f.stat().st_mtime > 30 * 86400:
        try:
            with urllib.request.urlopen("https://github.com/tldr-pages/tldr/releases/latest/download/tldr-pages.en.zip", timeout=60) as r: data = r.read()
            zipfile.ZipFile(io.BytesIO(data)); f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(data)
        except (OSError, zipfile.BadZipFile):
            if not f.is_file(): return {}
    z = zipfile.ZipFile(f); return {(Path(n).parent.name, Path(n).stem): z.read(n).decode() for n in z.namelist() if n.endswith(".md")}


PAGES = None
def tldr(name):
    """The tldr page of a command, written and reviewed by people."""
    global PAGES
    if PAGES is None: PAGES = library()
    return PAGES.get(("common", name)) or PAGES.get(("linux", name))


def man(name): p = subprocess.run(["man", "-P", "cat", name], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, env={"PATH": "/usr/bin:/bin", "MANWIDTH": "200", "LC_ALL": "C.UTF-8"}); return re.sub(r".\x08", "", p.stdout) if p.returncode == 0 else ""


def about(name):
    """(official page, one line about it) of a tool that tldr knows."""
    t = tldr(name.lower().replace(" ", "-"))
    if not t: return None
    link = re.search(r"More information: <([^>]+)>", t); return (link[1] if link else f"https://tldr.sh", re.search(r"^> (.+)$", t, re.M)[1])


def check(line):
    """None if every program in this line exists and every option is in its manual, else what's off. Nothing is run."""
    try: words = list(_split(line))
    except ValueError: return "the quotes don't match"
    if not any(words): return "it's empty"
    for part in words:
        while part and (part[0] in ("sudo", "time", "nohup", "env") and len(part) > 1 and not part[1].startswith("-") or re.fullmatch(r"\w+=.*", part[0])): part = part[1:]
        if not part: continue
        name = part[0].rsplit("/", 1)[-1]
        if part[0].startswith("./") or name in BUILTIN: continue
        sub = f"{name}-{part[1]}" if len(part) > 1 and re.fullmatch(r"[a-z-]+", part[1]) else None
        text = "\n".join(filter(None, [tldr(name), man(name), *([tldr(sub), man(sub)] if sub else [])]))
        if not text: return f"no manual knows {name}"
        for w in part[1:]:
            w = w.split("=")[0]
            if not re.fullmatch(r"--?[A-Za-z][\w-]*", w): continue
            has = lambda o: re.search(rf"(?<![\w-]){re.escape(o)}(?![\w-])", text) or re.search(rf"(?<![\w-]){re.escape(o)}[A-Z<\[=]", text)
            if not has(w) and (w.startswith("--") or not all(has("-" + c) for c in w[1:] if not c.isdigit())): return f"{name} has no {w}"


def _split(line):
    lex = shlex.shlex(line, posix=True, punctuation_chars="|;&<>()"); lex.whitespace_split = True; lex.commenters = "#"; part, skip = [], False
    for w in lex:
        if re.fullmatch(r"[<>]+&?", w): skip = True; continue
        if re.fullmatch(r"[|;&()]+", w): yield part; part = []; continue
        if skip: skip = False; continue
        part.append(w)
    yield part


# ---------- news ----------

def exploited(terms, today, months=18):
    """From CISA's list of holes that attackers are using right now, the ones about these products. Newest first."""
    raw = get("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", .5); out = []
    if not raw: return out
    since = str(datetime.date.fromisoformat(today) - datetime.timedelta(days=30 * months))
    for v in json.loads(raw)["vulnerabilities"]:
        text = f"{v['vendorProject']} {v['product']} {v['vulnerabilityName']} {v['shortDescription']}".lower()
        if since <= v["dateAdded"] <= today and any(re.search(rf"\b{re.escape(t.lower())}\b", text) for t in terms): out.append({"date": v["dateAdded"], "title": f"{v['cveID']}: {v['vulnerabilityName']}", "about": v["shortDescription"], "link": f"https://nvd.nist.gov/vuln/detail/{v['cveID']}", "kind": "on the list of holes attackers use"})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def stories(terms, today, days=365):
    """Articles about these terms that people on Hacker News found worth reading."""
    out, since = {}, int(time.mktime(datetime.date.fromisoformat(today).timetuple())) - days * 86400
    for t in terms:
        raw = get("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({"query": t, "tags": "story", "numericFilters": f"points>40,created_at_i>{since}", "hitsPerPage": 6}), 1)
        for h in json.loads(raw)["hits"] if raw else []:
            if h.get("url", "").startswith("http"): out[h["url"]] = {"date": h["created_at"][:10], "title": h["title"], "about": f"{h['points']} points on Hacker News", "link": h["url"], "kind": "article"}
    return sorted(out.values(), key=lambda x: x["date"], reverse=True)
