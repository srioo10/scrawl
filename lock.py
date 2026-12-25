"""For Antigravity (agy), which has no switch for "no tools": it asks this before every tool it wants to use. The answer is no,
except for looking at the one picture it was given. What scrawl sends was partly written by strangers."""
import json, os, sys
no = {"decision": "deny", "reason": "No tools here. Answer from the message alone."}
try:
    call = json.load(sys.stdin)["toolCall"]; args = call.get("args") or {}; at = [args[k] for k in ("Path", "AbsolutePath", "path", "file_path") if args.get(k)]
    if len(sys.argv) > 1 and call["name"] in ("read_file", "view_file") and len(at) == 1 and os.path.realpath(at[0]) == os.path.realpath(sys.argv[1]): no = {"decision": "allow"}
except Exception: pass
print(json.dumps(no))
