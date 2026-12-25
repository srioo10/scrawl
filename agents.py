"""Asks any AI agent that runs in a terminal, and only accepts an answer in the right shape."""
import base64, json, os, random, re, shlex, shutil, signal, subprocess, tempfile
from pathlib import Path

EYES = Path.home() / ".cache/scrawl/eyes.json"      # which agents can really see a picture
GOOD = ("mimo", "deepseek", "muse", "hy4")          # free opencode models that read handwriting well in December 2026, tried first
slow = set()                                         # agents that got stuck in this run, they go last from then on
last = None                                          # the agent that gave the last answer


ALONE = """---
description: Answers from the message alone
mode: primary
permissions:
  - action: "*"
    resource: "*"
    effect: deny
---

You answer one question from the message alone. You have no tools, no files and no internet. Think briefly, then answer at once in the form that's asked for.
"""      # opencode's own agents may run commands, and what they read here was written by strangers


def agents():
    """The ones to try, in order. SCRAWL_AGENT is a list with ; between them:
       claude | claude MODEL | opencode (any free model) | opencode MODEL | any other command, with {prompt} and {image} where they go"""
    want = [a.strip() for a in os.environ.get("SCRAWL_AGENT", "").split(";") if a.strip()] or [a for a in ("opencode", "claude") if shutil.which(a)]
    out = []
    for a in want:
        if a != "opencode": out.append(a); continue
        free = [m.strip() for m in subprocess.run(["opencode", "models"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL).stdout.split() if m.endswith("-free")]
        out += ["opencode " + m for m in sorted(free, key=lambda m: next((i for i, g in enumerate(GOOD) if g in m), 9))]
    if not out: raise SystemExit("No AI agent found. Install opencode (it has free models), or set SCRAWL_AGENT to a command with {prompt} in it.")
    return out


def call(cmd, folder, limit, text=None):
    """What a program prints. When the time is up everything it started goes too, or a stuck helper would keep us waiting."""
    with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as given:
        given.write(text or ""); given.seek(0); p = subprocess.Popen(cmd, stdin=given, stdout=out, stderr=subprocess.DEVNULL, cwd=folder, start_new_session=True)
        try: p.wait(limit)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL); p.wait(); raise
        out.seek(0); return out.read()


def run(agent, prompt, image=None, limit=150):
    """What the agent said. It works in an empty folder, and claude and opencode get no tools at all."""
    name, _, model = agent.partition(" ")
    with tempfile.TemporaryDirectory() as d:
        pic = Path(d) / "page.png"
        if image: pic.write_bytes(image)
        if name == "claude" and "{prompt}" not in agent:
            content = ([{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(image).decode()}}] if image else []) + [{"type": "text", "text": prompt}]
            cmd = ["claude", "-p", "--model", model or "sonnet", "--tools", "", "--safe-mode", "--no-session-persistence", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
            said = call(cmd, d, limit, json.dumps({"type": "user", "message": {"role": "user", "content": content}}))
            return next((r.get("result") or "" for r in map(json.loads, filter(None, said.splitlines())) if r.get("type") == "result"), "")
        if name == "opencode" and "{prompt}" not in agent: (Path(d) / ".opencode/agents").mkdir(parents=True); (Path(d) / ".opencode/agents/alone.md").write_text(ALONE); cmd = ["opencode", "run", "-m", model, "--agent", "alone", prompt, *(["-f", str(pic)] if image else [])]
        elif "{prompt}" not in agent or image and "{image}" not in agent: return ""
        else: cmd = [w.replace("{prompt}", prompt).replace("{image}", str(pic) if image else "") for w in shlex.split(agent)]
        return call(cmd, d, limit)


def sees(agent):
    """Some models say they read a picture and make it up, so each one gets an eye test first: a random word."""
    known = json.loads(EYES.read_text()) if EYES.is_file() else {}
    if agent not in known:
        word = "".join(random.choices("ACDEFHJKLMNPRTUVWXY", k=6)); pic = subprocess.run(["magick", "-size", "420x130", "-gravity", "center", "-background", "white", "-fill", "black", f"label:{word}", "png:-"], capture_output=True, check=True).stdout
        try: got = run(agent, "Which word is in the attached picture? Answer with the word only.", pic, 60)
        except subprocess.TimeoutExpired: return False
        known = json.loads(EYES.read_text()) if EYES.is_file() else {}; known[agent] = word in got.upper().replace(" ", ""); EYES.parent.mkdir(parents=True, exist_ok=True); EYES.write_text(json.dumps(known, indent=1))
    return known[agent]


def wrong(v, shape, at="answer"):
    """What doesn't fit the shape, or None. The small part of JSON Schema that's used here."""
    kinds = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}; want = kinds[shape["type"]]
    if not isinstance(v, want) or want is int and isinstance(v, bool): return f"{at} should be a JSON {shape['type']}"
    if "enum" in shape and v not in shape["enum"]: return f"{at} should be one of {shape['enum']}"
    if want is dict: return next((e for k, s in shape["properties"].items() if (e := f"{at}.{k} is missing" if k not in v else wrong(v[k], s, f"{at}.{k}"))), None)
    if want is list: return next((e for i, x in enumerate(v) if (e := wrong(x, shape["items"], f"{at}[{i}]"))), None)


def parse(text):
    """The JSON object in an answer, also when the agent talks around it."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text); read = json.JSONDecoder(strict=False); found = []
    for m in re.finditer(r"\{", text):
        if found and m.start() < found[-1][1]: continue
        try: v, end = read.raw_decode(text, m.start()); found.append((v, end))
        except json.JSONDecodeError: pass
    return max((v for v, _ in found), key=lambda v: len(json.dumps(v)), default=None)


def sample(s): return {k: sample(v) for k, v in s["properties"].items()} if s["type"] == "object" else [sample(s["items"])] if s["type"] == "array" else s.get("enum", ["..."])[0] if s["type"] == "string" else 1 if s["type"] == "integer" else True


def ask(prompt, shape, image=None, not_by=None):
    """An answer in this shape from the first agent that manages it. not_by: an agent that shouldn't check its own work, if there's another."""
    global last
    all_ = sorted(agents(), key=lambda a: (a in slow, a == not_by)); why = "no agent can see pictures" if image else ""
    for agent in all_:
        if image and not sees(agent): continue
        extra = ""
        for _ in range(2):
            try: text = run(agent, prompt + "\n\nReply with one JSON object and nothing else, in exactly this shape (lists can be empty or longer):\n" + json.dumps(sample(shape)) + extra, image, 60 if image else 150)
            except (subprocess.TimeoutExpired, OSError) as e: why = f"{agent}: {type(e).__name__}"; slow.add(agent); break
            got = parse(text); bad = wrong(got, shape) if got is not None else "that wasn't JSON"
            if not bad: last = agent; return got
            why = f"{agent}: {bad}"; extra = f"\n\nYour last answer didn't fit: {bad}. Send the whole object again."
    raise RuntimeError(f"no agent gave a usable answer ({why})")
