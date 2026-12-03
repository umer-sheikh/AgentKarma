"""Sandboxed harness server (copied next to the workspace and run inside the namespace sandbox).

Protocol: one JSON object per line on stdin: {"fn": name, "args": [...]}; reply one JSON line
{"ok": true, "result": ...} or {"ok": false, "error": "..."}. Stdlib only; no repo imports.
"""

import importlib.util
import json
import sys


def main():
    ws = sys.argv[1]
    spec = importlib.util.spec_from_file_location("candidate_harness", ws + "/harness.py")
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    except Exception as e:  # noqa: BLE001
        sys.stdout.write(json.dumps({"ok": False, "error": f"load: {type(e).__name__}: {e}"}) + "\n")
        sys.stdout.flush()
        return
    sys.stdout.write(json.dumps({"ok": True, "result": "ready"}) + "\n")
    sys.stdout.flush()
    for line in sys.stdin:
        try:
            req = json.loads(line)
            if req.get("fn") == "__has__":
                res = callable(getattr(mod, req["args"][0], None))
            else:
                f = getattr(mod, req["fn"], None)
                if not callable(f):
                    raise AttributeError(f"harness function {req['fn']!r} not found")
                res = f(*req["args"])
                json.dumps(res)  # must be JSON-serialisable
            out = {"ok": True, "result": res}
        except Exception as e:  # noqa: BLE001
            out = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
