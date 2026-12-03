"""Independent evaluator process. Reads private gold; answers score requests over stdin/stdout JSONL.

Started by agentkarma.evaluation.client with `python -I` and an explicit split allow-list. Requests for
any split outside the allow-list are refused, so the optimizer's client cannot score locked tasks.
Responses contain scores only. Labels never leave this process.
"""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, HERE / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Server:
    def __init__(self, allowed, data_dir):
        self.allowed = set(allowed)
        self.data_dir = Path(data_dir)
        self._gold = {}
        self._mods = {}

    def mod(self, bench):
        if bench not in self._mods:
            if bench == "hotpotqa":
                self._mods[bench] = _load("hp_score", "hotpotqa/score.py")
            else:
                raise ValueError(f"unknown benchmark {bench}")
        return self._mods[bench]

    def gold(self, bench, split):
        if split not in self.allowed:
            raise PermissionError(f"split {split!r} not permitted for this evaluator client")
        key = (bench, split)
        if key not in self._gold:
            items = json.loads((self.data_dir / bench / f"gold_{split}.json").read_text())
            self._gold[key] = {o["_id"]: o for o in items}
        return self._gold[key]

    def handle(self, req):
        op = req.get("op", "score")
        bench, split = req["benchmark"], req["split"]
        if op == "score":
            g = self.gold(bench, split).get(req["task_id"])
            if g is None:
                raise KeyError(f"unknown task {req['task_id']} in {split}")
            p = req["prediction"]
            return {"task_id": req["task_id"], "scores": self.mod(bench).score_one(p.get("answer", ""), p.get("sp"), g)}
        if op == "official_eval":
            gold = self.gold(bench, split)
            ids = req.get("task_ids") or sorted(gold)
            items = [gold[i] for i in ids]
            return {"official": self.mod(bench).official_eval(req["predictions"], items), "n": len(items)}
        if op == "ping":
            return {"ok": True, "allowed": sorted(self.allowed)}
        raise ValueError(f"unknown op {op}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allowed", required=True, help="comma-separated split allow-list")
    ap.add_argument("--data-dir", default=str(HERE / "data"))
    a = ap.parse_args()
    srv = Server([s for s in a.allowed.split(",") if s], a.data_dir)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = {"ok": True, **srv.handle(json.loads(line))}
        except Exception as e:  # noqa: BLE001 - report the error type without leaking gold content
            resp = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
