"""Facts that don't come from a model: how commands really work, and what's being attacked right now."""
import collections, datetime, html, io, json, re, shlex, subprocess, threading, time, urllib.error, urllib.parse, urllib.request, zipfile
from pathlib import Path

CACHE = Path.home() / ".cache/scrawl/web"
BUILTIN = {"cd", "export", "alias", "unalias", "source", "umask", "jobs", "fg", "bg", "ulimit", "history", "set", "unset", "type", "read", "wait", "exec", "exit"}


TURN = collections.defaultdict(threading.Lock)      # every site is asked one thing at a time
def fetch(url):
    """What a site answers. When it says we ask too much, we wait as long as it wants and try again, because a refusal isn't an answer."""
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; reads documentation pages)", **({"Accept": "text/markdown"} if url.endswith("#text") else {})}), timeout=20) as r: return r.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or i == 3: raise
            wait = e.headers.get("Retry-After") or ""; time.sleep(min(int(wait) + 1 if wait.isdigit() else 5 * 2 ** i, 65))


def get(url, days):
    """A page, from the cache if it's fresh enough. None if it isn't there."""
    f = CACHE / re.sub(r"\W+", "_", url)[-150:]; fresh = lambda: f.is_file() and time.time() - f.stat().st_mtime < days * 86400
    if fresh(): return f.read_text() or None
    with TURN[urllib.parse.urlsplit(url).netloc]:
        if fresh(): return f.read_text() or None      # somebody else just got it
        try: text = fetch(url)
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
def tldr(name, *systems):
    """The tldr page of a command, written and reviewed by people."""
    global PAGES
    if PAGES is None: PAGES = library()
    return next((PAGES[s, name] for s in systems or ("common", "linux") if (s, name) in PAGES), None)


def man(name): p = subprocess.run(["man", "-P", "cat", name], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, env={"PATH": "/usr/bin:/bin", "MANWIDTH": "200", "LC_ALL": "C.UTF-8"}); return re.sub(r"\u2010\n\s*", "", re.sub(r".\x08", "", p.stdout)) if p.returncode == 0 else ""


def about(name, windows=False):
    """(official page, one line about it) of a tool that a manual knows."""
    if windows and (got := cmdlet(name) if re.fullmatch(r"[A-Za-z]+-\w+", name) else program(name.lower().removesuffix(".exe")) if re.fullmatch(r"[\w.]+", name) else None): return got[0], ""
    t = tldr(name.lower().replace(" ", "-"))
    if not t: return None if windows else about(name, True)
    link = re.search(r"More information: <([^>]+)>", t); return (link[1] if link else f"https://manned.org/{name}", re.search(r"^> (.+)$", t, re.M)[1])


# ---------- Windows ----------

LEARN, RAW, API = "https://learn.microsoft.com/en-us/", "https://raw.githubusercontent.com/MicrosoftDocs/", "https://api.github.com/repos/MicrosoftDocs/"      # Microsoft keeps its docs on GitHub, so one list says what exists
PS, CMD = ("PowerShell-Docs", "reference/5.1"), ("windowsserverdocs", "WindowsServerDocs/administration/windows-commands")
MORE = ["smbshare", "nettcpip", "dnsclient", "scheduledtasks", "defender", "netsecurity", "netadapter", "activedirectory"]
ALIAS = set("% ? select where foreach sort group measure gci gc gi gp gm gcm gsv gps gwmi iwr irm iex ls cat cp mv rm ps kill dir cd pwd echo ft fl fw out-host tee sleep more help man".split())
SHARED = set("erroraction errorvariable outvariable verbose debug whatif confirm eq ne gt lt ge le like notlike match notmatch contains notcontains in notin and or not is isnot as f replace split join band bor".split())


def listed(where):
    """{name: path} of every page in one of these docs."""
    raw = get(f"{API}{where[0]}/git/trees/main:{where[1]}?recursive=1", 30)
    return {Path(x["path"]).stem.lower(): x["path"] for x in json.loads(raw)["tree"] if x["path"].endswith(".md")} if raw else {}


def cmdlet(name):
    """(address, text) of a cmdlet's page in Microsoft's docs."""
    p = listed(PS).get(name.lower())
    if p and (text := get(f"{RAW}{PS[0]}/main/{PS[1]}/{p}", 90)): return f"{LEARN}powershell/module/{p[:-3].lower()}?view=powershell-5.1", text
    return next(((u, t) for m in MORE if (t := get(u := f"{LEARN}powershell/module/{m}/{name.lower()}", 90))), None) if not p and re.match(r"(get|set|new|remove|test|enable|disable|start|stop|add|resolve|register|unregister|search|find)-", name, re.I) else None


def program(name, sub=""):
    """The same for a program of the command prompt, from Microsoft's docs and tldr."""
    all_ = listed(CMD); found = [(f"{LEARN}windows-server/administration/windows-commands/{n}", t) for n in (name, f"{name}-{sub}") if n in all_ and (t := get(f"{RAW}{CMD[0]}/main/{CMD[1]}/{all_[n]}", 90))]
    text = "\n".join([x[1] for x in found] + [t for n in (name, f"{name}-{sub}") if (t := tldr(n, "windows"))]); return (found[-1][0] if found else f"https://tldr.sh/?page={name}", text) if text else None


def pasted(line):
    """A Windows line the way PowerShell takes it, because that's where it gets pasted: brackets need quotes there, sc means something else, and dir and copy only know their /options inside cmd."""
    if re.search(r"(?<![\w-])[A-Za-z]+-[A-Za-z]\w+\b(?!\.\w)", re.sub(r"\s-\w+|\"[^\"]*\"", " ", line)) or re.match(r"\s*(cmd|powershell|pwsh)\b|\s*[$({@\[]", line, re.I): return line
    line = re.sub(r"^\s*sc(?=\s)", "sc.exe", line, flags=re.I)
    if re.search(r"%\w+%", line) or re.match(r"\s*(dir|del|erase|copy|move|type|rd|rmdir|echo|assoc|ftype|vol|ver)\b.*\s/\w", line, re.I) or re.match(r"\s*(assoc|ftype|vol|ver|mklink)\b", line, re.I): return "cmd /c " + (f'"{line.strip()}"' if re.search(r"[&|<>]", line) else line.strip())
    return " ".join(f'"{w}"' if re.search(r"[(){};,]", w) and '"' not in w and "'" not in w else w for w in line.split(" ")) if '"' not in line else line


def check_windows(line):
    """check(), for a line that runs on Windows."""
    if not line.strip(): return "it's empty"
    if line.count('"') % 2: return "the quotes don't match"
    if re.search(r"&&|\|\|", re.sub(r"\"[^\"]*\"", "", line)): return "PowerShell 5 doesn't know && and ||"
    line = re.sub(r"^\s*cmd(?:\.exe)?\s+/c\s+", "", line, flags=re.I)
    bare = re.sub(r"\"[^\"]*\"|'[^']*'", " x ", line); cmds = set(re.findall(r"(?<![\w-])[A-Za-z]+-[A-Za-z]\w+\b(?!\.\w)", re.sub(r"\s-\w+", " ", bare))); text = ""
    for c in cmds:
        got = cmdlet(c)
        if not got: return f"Microsoft's docs don't know {c}"
        text += got[1].lower()
    for part in re.split(r"\|\|?|&&|;", bare):
        w = part.split()
        if not w or w[0][0] in "$({@.[" or w[0].lower() in ALIAS or w[0] in cmds: continue
        name = re.split(r"[\\/]", w[0])[-1].lower().removesuffix(".exe").removesuffix(".msc"); got = program(name, w[1].lower() if len(w) > 1 and w[1].isalpha() else "")
        if not got: return f"Microsoft's docs don't know {name}"
        for o in w[1:]:
            if (m := re.match(r"(/[A-Za-z]+)(?=$|:)", o)) and not re.search(re.escape(m[1].lower()) + r"(?![a-z])", got[1].lower()): return f"{name} has no {m[1]}"
    if cmds:
        for o in re.findall(r"\s-([A-Za-z]\w*)", bare):
            if o.lower() not in SHARED and not re.search(rf"-{o.lower()}", text): return f"{', '.join(sorted(cmds))} has no -{o}"
    return None


WIKIS = (("https://wiki.archlinux.org/title/", "https://wiki.archlinux.org/api.php"), ("https://en.wikipedia.org/wiki/", "https://en.wikipedia.org/w/rest.php/v1/search/page"))
def titles(api, words, most=4):
    """What a wiki's own search finds, best first."""
    old = "archlinux" in api; url = f"{api}?" + urllib.parse.urlencode({"action": "query", "list": "search", "format": "json", "srlimit": 4, "srsearch": words} if old else {"q": words, "limit": 4}); raw = get(url, 30)
    try: got = json.loads(raw or "{}"); return [x["title"] for x in (got["query"]["search"] if old else got["pages"]) if x["title"].isascii() and not re.search(r"\((disambiguation|[A-Z][a-z]+)\)$" if old else r"\(disambiguation\)", x["title"])][:most]
    except (ValueError, KeyError, TypeError): (CACHE / re.sub(r"\W+", "_", url)[-150:]).unlink(missing_ok=True); return []      # an error isn't worth keeping
def address(base, title): return base + urllib.parse.quote(title.replace(" ", "_"), safe="/:()")


def about_fact(fact, search):
    """The pages where a fact could be written: what both wikis find for the topic, and for the fact's own words."""
    own = " ".join(sorted({w for w in re.findall(r"[A-Za-z][\w-]{3,}", fact) if w.lower() not in PLAIN | COMMON}, key=lambda w: (w.islower(), -len(w)))[:4])
    return list({u.lower(): u for u in (address(b, t) for b, a in WIKIS for t in (titles(a, search, 2) if search else []) or titles(a, own, 1))}.values())
COMMON = set("with from that this when only into than their they them there which while where have does each other same without can't cannot before after instead because even every never always still they're would".split())


stem = lambda t: {w[:5] for w in re.findall(r"[a-z0-9]{3,}|\d+", t.lower())} - {"linux", "file", "files", "syste"}
def page(name, search):
    """The page about a topic in the Arch Wiki or Wikipedia. It has to be about that topic, not about something with a similar name: "Hijacking" isn't "DLL hijacking"."""
    mine, asked = stem(name), stem(name + " " + search)
    for base, api in WIKIS:
        for q in dict.fromkeys((search, name)):
            for t in titles(api, q):
                its = stem(t)
                if its and mine and (mine <= its or its <= asked and 2 * len(its & mine) > len(mine)) and text(u := address(base, t)): return u
    return None


def learn(words, most=3):
    """Pages about Windows that Microsoft's own search finds."""
    raw = get("https://learn.microsoft.com/api/search?" + urllib.parse.urlencode({"search": "Windows " + re.sub(r"(?i)\bwindows\b", "", words).strip(), "locale": "en-us", "$top": 25}), 30)
    try: return [x["url"] for x in json.loads(raw or "{}")["results"] if re.search(r"en-us/(windows|windows-server|sysinternals|powershell|troubleshoot/windows[\w-]*|previous-versions/windows[\w-]*)/", x["url"])][:most]
    except (ValueError, KeyError, TypeError): return []


def plain(t):
    """Wiki markup as the sentences a reader sees."""
    t = re.sub(r"<!--.*?-->|<ref[^>/]*/>|<ref[^>]*>.*?</ref>", "", t, flags=re.S); t = re.sub(r"\{\{(?:ic|bc|hc|man|Pkg|AUR|codes?|mono|tt|kbd|samp|key press|nowrap|em|strong)\|(?:1=)?([^{}]*)\}\}", lambda m: m[1].replace("|", " "), t, flags=re.I)
    t = re.sub(r"\{\{(?:Note|Tip|Warning)\|((?:[^{}]|\{\{[^{}]*\}\})*)\}\}", r"\1", t)
    for _ in range(4): t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:File|Image|Category):[^\]]*\]\]", "", t); t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]|]*)\]\]", r"\1", t); t = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", t)
    return html.unescape(re.sub(r"<[^>\n]{1,80}>|'{2,}", "", t))


def text(url):
    """What an Arch Wiki or Wikipedia page says."""
    if "learn.microsoft" in url: return re.sub(r"\A---\n.*?\n---\n|\]\([^)]*\)|[\[\]\\]", "", get(url + "#text", 30) or "", flags=re.S)
    title = urllib.parse.unquote(url.split("/title/")[-1].split("/wiki/")[-1])
    for _ in range(3):
        t = get(("https://wiki.archlinux.org/index.php?" + urllib.parse.urlencode({"title": title, "action": "raw"})) if "archlinux" in url else f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'), safe='/:()')}?action=raw", 30) or ""; m = re.match(r"\s*#redirect\s*:?\s*\[\[([^\]#|]+)", t, re.I)
        if not m: return "" if re.search(r"\{\{[^{}]*(disambig|surname)[^{}]*\}\}", t, re.I) else plain(t)      # a page that only lists what a word can mean says nothing
        title = m[1].strip()
    return ""


def first(line, windows=False):
    """The program a line is about."""
    if windows: m = re.search(r"(?<![\w-])[A-Za-z]+-[A-Za-z]\w+\b(?!\.\w)", re.sub(r"\s-\w+", " ", line)); return m[0] if m else re.split(r"[\\/]", (line.split() or [""])[0])[-1].lower().removesuffix(".exe")
    try: words = next((p for p in _split(line) if p), [])
    except ValueError: return ""
    while len(words) > 1 and (words[0] in ("sudo", "time", "nohup", "env") or re.fullmatch(r"\w+=.*", words[0])): words = words[1:]
    return words[0].rsplit("/", 1)[-1] if words else ""


def manual(name, windows=False):
    """(address, text) of the manual a command was checked with."""
    if windows: return cmdlet(name) if "-" in name else program(name)
    t = tldr(name) or ""; link = re.search(r"More information: <([^>]+)>", t); body = "\n\n".join(filter(None, [t, man("bash") if name in BUILTIN and not man(name) else man(name)]))
    return (link[1] if link else "https://www.gnu.org/software/bash/manual/bash.html" if name in BUILTIN else f"https://manned.org/{name}", body) if body else None


flat = lambda t: " ".join(re.sub(r"[\[\]{}'`*|=\"\u2018\u2019\u201c\u201d]+", " ", t.lower()).split())
def passages(fact, docs, most=10, each=5):
    """The parts of these pages that share the most and rarest words with a fact: [(address, part)]. A few from every page, so one long page can't hide the rest."""
    stems = lambda t: {w.rstrip("s.")[:6] for w in re.findall(r"[a-z0-9_/.-]{3,}", t.lower())}; mine = stems(fact) - {w[:6] for w in COMMON | {"the", "and", "for", "are", "not"}}
    parts = [(u, t[i:i + 900]) for u, t in docs for i in range(0, min(len(t), 400000), 550)]
    if not parts: return []
    have = [mine & stems(p) for _, p in parts]; rare = {w: 1 / (1 + sum(w in h for h in have)) ** .5 for w in mine}; best, per = [], collections.Counter()
    for i in sorted(range(len(parts)), key=lambda i: -sum(rare[w] for w in have[i])):
        if have[i] and per[parts[i][0]] < each and len(best) < most: best.append(parts[i]); per[parts[i][0]] += 1
    return best


def pages(text, most=12):
    """What the reviewed tldr pages say about the commands in these notes, the most used first. The agent leans on this and not on its memory."""
    found = {}
    for w in re.findall(r"(?<![\w/.-])[a-z][a-z0-9_+-]{1,20}(?![\w/])", text): found[w] = found.get(w, 0) + 1
    look = lambda w: tldr(w) or tldr(w, "windows"); found.update((w.lower(), 1) for w in re.findall(r"(?<![\w-])[A-Z][a-z]+-[A-Z]\w+", text))
    known = sorted((w for w in found if w not in PLAIN and look(w)), key=lambda w: -found[w])[:most]
    return "\n\n".join(re.sub(r"\n{2,}", "\n", look(w))[:700] for w in known)
PLAIN = set("as at if in is it on or to by do for from that the then this with time test make more look open run set write yes no wait command print link note path process service image input just list mark new only pass pick put screen see show size start step stop tag than true false uses view word".split())      # words that are also programs


def check(line, windows=False):
    """None if every program in this line exists and every option is in its manual, else what's off. Nothing is run."""
    if windows: return check_windows(line)
    try: words = list(_split(line))
    except ValueError: return "the quotes don't match"
    if not any(words): return "it's empty"
    if subprocess.run(["bash", "-n"], input=line, capture_output=True, text=True).returncode: return "bash can't read that line"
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
