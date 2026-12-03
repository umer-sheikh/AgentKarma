"""Step 01 worker smoke test against the live vLLM server (no Claude).

Measures: single-request latency/tokens, time-to-first-token (streaming), aggregate throughput at
concurrency 2/4/8, peak GPU memory, invalid-JSON rate (guided vs prompt-only), thinking-off check,
and one end-to-end 5-agent HotpotQA-format run on 3 synthetic toy questions.
"""

from __future__ import annotations

import asyncio
import csv
import json
import statistics
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentkarma.providers.base import GenerationSettings
from agentkarma.providers.vllm import VLLMProvider
from agentkarma.runtime.agent import extract_json
from agentkarma.utils import repo_root

SCHEMA = {"type": "object", "properties": {"city": {"type": "string"}, "country": {"type": "string"},
                                           "population_millions": {"type": "number"}},
          "required": ["city", "country", "population_millions"], "additionalProperties": False}
CITIES = ["Paris", "Tokyo", "Nairobi", "Lima", "Oslo", "Hanoi", "Cairo", "Toronto", "Madrid", "Seoul",
          "Dhaka", "Quito", "Accra", "Perth", "Riga", "Doha"]


class GpuPoller:
    def __init__(self, interval: float = 0.2):
        self.interval = interval
        self.peak_mib = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout
                self.peak_mib = max(self.peak_mib, max(int(x) for x in out.split()))
            except Exception:  # noqa: BLE001
                pass
            time.sleep(self.interval)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join()


def _msgs(city: str, guided: bool) -> list[dict]:
    instr = "Reply with a JSON object with keys city, country, population_millions (number)."
    return [{"role": "system", "content": "You are a concise geography assistant."},
            {"role": "user", "content": f"{instr} City: {city}." + ("" if guided else " Output only JSON.")}]


def _one(p: VLLMProvider, city: str, guided: bool, max_tokens: int = 128) -> dict:
    s = GenerationSettings(max_output_tokens=max_tokens, temperature=0.2, top_p=0.8,
                           json_schema=SCHEMA if guided else None)
    t0 = time.perf_counter()
    try:
        r = p.generate(_msgs(city, guided), s)
    except Exception as e:  # noqa: BLE001
        return {"city": city, "guided": guided, "status": "error", "error": f"{type(e).__name__}: {e}"}
    lat = (time.perf_counter() - t0) * 1000
    try:
        obj = extract_json(r.text)
        valid = all(k in obj for k in SCHEMA["required"])
    except ValueError:
        valid = False
    return {"city": city, "guided": guided, "status": "ok", "latency_ms": round(lat, 1),
            "input_tokens": r.usage["input_tokens"], "output_tokens": r.usage["output_tokens"],
            "finish_reason": r.finish_reason, "json_valid": valid, "has_think_tag": "<think>" in r.text,
            "text": r.text[:300]}


def _ttft(base_url: str, model: str, city: str) -> float:
    from openai import OpenAI

    c = OpenAI(base_url=base_url, api_key="local-only")
    t0 = time.perf_counter()
    stream = c.chat.completions.create(model=model, messages=_msgs(city, False), max_tokens=64, temperature=0.2,
                                       stream=True,
                                       extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    first = None
    for chunk in stream:
        if first is None and chunk.choices and chunk.choices[0].delta.content:
            first = (time.perf_counter() - t0) * 1000
    return first or float("nan")


def run_smoke(out_dir: Path, base_url: str, model: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = VLLMProvider(base_url, model)
    rows: list[dict] = []
    metrics: list[dict] = []
    with GpuPoller() as gp:
        _one(p, "Warmup", True)  # excluded warm-up
        # 1) 10 sequential single requests (guided JSON)
        singles = [_one(p, c, True) | {"phase": "single"} for c in CITIES[:10]]
        rows += singles
        # 2) prompt-only JSON (no guided decoding) to measure natural invalid-JSON rate
        unguided = [_one(p, c, False) | {"phase": "unguided"} for c in CITIES[:10]]
        rows += unguided
        # 3) TTFT via streaming
        ttfts = [_ttft(base_url, model, c) for c in CITIES[:5]]
        # 4) concurrency 1/2/4/8 with 16 requests each
        for conc in (1, 2, 4, 8):
            t0 = time.perf_counter()
            with ThreadPoolExecutor(conc) as ex:
                res = list(ex.map(lambda c: _one(p, c, True, 256), CITIES))
            wall = time.perf_counter() - t0
            ok = [r for r in res if r["status"] == "ok"]
            out_tok = sum(r["output_tokens"] for r in ok)
            for r in res:
                r["phase"] = f"concurrency_{conc}"
            rows += res
            metrics += [
                {"metric": "throughput_output_tok_per_s", "value": round(out_tok / wall, 2), "unit": "tok/s",
                 "numerator": out_tok, "denominator": round(wall, 3), "condition": f"concurrency={conc}"},
                {"metric": "latency_p50_ms", "value": statistics.median(r["latency_ms"] for r in ok), "unit": "ms",
                 "numerator": "", "denominator": len(ok), "condition": f"concurrency={conc}"},
                {"metric": "failure_rate", "value": round(1 - len(ok) / len(res), 4), "unit": "fraction",
                 "numerator": len(res) - len(ok), "denominator": len(res), "condition": f"concurrency={conc}"},
            ]
        peak = gp.peak_mib
    s_ok = [r for r in singles if r["status"] == "ok"]
    u_ok = [r for r in unguided if r["status"] == "ok"]
    lat = sorted(r["latency_ms"] for r in s_ok)
    metrics += [
        {"metric": "single_latency_p50_ms", "value": statistics.median(lat), "unit": "ms", "numerator": "",
         "denominator": len(lat), "condition": "sequential, guided"},
        {"metric": "single_latency_max_ms", "value": max(lat), "unit": "ms", "numerator": "", "denominator": len(lat),
         "condition": "sequential, guided"},
        {"metric": "ttft_median_ms", "value": round(statistics.median(ttfts), 1), "unit": "ms", "numerator": "",
         "denominator": len(ttfts), "condition": "streaming, 64 tok"},
        {"metric": "invalid_json_rate_guided", "value": round(1 - sum(r["json_valid"] for r in s_ok) / len(s_ok), 4),
         "unit": "fraction", "numerator": len(s_ok) - sum(r["json_valid"] for r in s_ok), "denominator": len(s_ok),
         "condition": "response_format json_schema"},
        {"metric": "invalid_json_rate_unguided",
         "value": round(1 - sum(r["json_valid"] for r in u_ok) / len(u_ok), 4), "unit": "fraction",
         "numerator": len(u_ok) - sum(r["json_valid"] for r in u_ok), "denominator": len(u_ok),
         "condition": "prompt-only JSON"},
        {"metric": "think_tag_rate", "value": sum(r["has_think_tag"] for r in s_ok + u_ok) / len(s_ok + u_ok),
         "unit": "fraction", "numerator": sum(r["has_think_tag"] for r in s_ok + u_ok),
         "denominator": len(s_ok + u_ok), "condition": "enable_thinking=false"},
        {"metric": "peak_gpu_memory_mib", "value": peak, "unit": "MiB", "numerator": "", "denominator": "",
         "condition": "whole smoke incl. server"},
    ]
    with open(out_dir / "smoke_requests.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return {"metrics": metrics}


def run_network_smoke(out_dir: Path, base_url: str, model: str) -> list[dict]:
    from agentkarma.runtime.schemas import TaskContext
    from agentkarma.runtime.session import run_task
    from agentkarma.runtime.trace import PayloadStore

    ws = repo_root() / "configs/networks/hotpotqa/five_agent"
    toys = json.loads((repo_root() / "tests/fixtures/hotpot_toy.json").read_text())
    p = VLLMProvider(base_url, model)
    res = []
    trace_dir = out_dir / "traces"
    for t in toys:
        task = TaskContext(task_id=t["id"], benchmark="hotpot_toy_synthetic",
                           public={"question": t["question"],
                                   "context": [{"title": c[0], "sentences": c[1]} for c in t["context"]]})
        store = PayloadStore(trace_dir / "payloads")
        r = asyncio.run(run_task(ws, p, task, run_id="s01_network_smoke", store=store,
                                 settings=GenerationSettings(max_output_tokens=512, temperature=0.2, top_p=0.8)))
        r.trace.to_jsonl(trace_dir / f"{t['id']}.events.jsonl")
        res.append({"task_id": t["id"], "synthetic": True, "status": r.status, "final_output": r.final_output,
                    "agent_status": {a: [o.status for o in outs] for a, outs in r.outputs.items()},
                    "worker_usage": r.worker_usage, "n_events": len(r.trace.events),
                    "elapsed_ms": round(r.elapsed_ms, 1)})
    with open(out_dir / "network_smoke.jsonl", "w") as f:
        for r in res:
            f.write(json.dumps(r) + "\n")
    return res


def write_metrics(out_dir: Path, metrics: list[dict], run_id: str) -> None:
    with open(out_dir / "metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["metric", "value", "unit", "numerator", "denominator", "condition", "run_id"])
        w.writeheader()
        for m in metrics:
            w.writerow({**m, "run_id": run_id})
