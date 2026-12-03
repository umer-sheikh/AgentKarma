import shutil
from pathlib import Path

TOY = Path(__file__).resolve().parent / "fixtures" / "toy_network"


def toy_spec_dir(tmp_path):
    d = tmp_path / "toy_ws"
    if not d.exists():
        shutil.copytree(TOY, d)
    return d


import json  # noqa: E402

from agentkarma.benchmarks.base import Benchmark  # noqa: E402
from agentkarma.providers.base import ModelProvider, ModelResponse, request_hash  # noqa: E402
from agentkarma.runtime.schemas import TaskContext  # noqa: E402
from agentkarma.runtime.tools import ToolRegistry  # noqa: E402


class ComputingMock(ModelProvider):
    """Deterministic toy worker whose outputs depend on delivered inputs."""

    name = "computing-mock"

    def __init__(self, a=2, b=3):
        self.model_id = "mock"
        self.a, self.b = a, b

    def generate(self, messages, settings):
        agent = settings.extra["agent_id"]
        body = json.loads(messages[-1]["content"]) if messages[-1]["content"].startswith("{") else {}
        inbox = body.get("inbox", [])
        if agent == "planner":
            out = {"plan": "p", "route_b": True}
        elif agent == "a":
            o = {"value": self.a, "unit": "cm"}
            out = {"action": "final", "output": o} if body.get("tools") else o
        elif agent == "b":
            out = {"value": self.b}
        elif agent == "join":
            out = {"total": sum((m["payload"].get("value") or 0) for m in inbox)}
        else:
            out = {"answer": next((m["payload"]["total"] for m in inbox if "total" in m["payload"]), -1), "verdict": "accept"}
        t = json.dumps(out)
        return ModelResponse(text=t, usage={"input_tokens": 10, "output_tokens": 5}, model_id="mock", latency_ms=0,
                             finish_reason="stop", request_hash=request_hash("mock", messages, settings), provider=self.name)


class ToyBench(Benchmark):
    name = "toybench"
    primary_metric = "success"
    metric_keys = ("success",)

    def list_tasks(self, split):
        return [f"{split}_t{i}" for i in range(12)]

    def load_public_task(self, split, task_id):
        return TaskContext(task_id=task_id, benchmark=self.name, public={"q": "add a and b"}, group_id=task_id)

    def tool_registry(self):
        return ToolRegistry()

    def to_prediction(self, task, final_output):
        return {"answer": (final_output or {}).get("answer")}


class FakeEvaluator:
    """Stands in for the evaluator process in tests: success iff answer == 5; refuses the locked split."""

    def __init__(self):
        self.n_requests = 0

    def score(self, bench, split, tid, pred):
        if split == "locked":
            raise PermissionError("locked split not permitted")
        self.n_requests += 1
        return {"success": 1.0 if pred.get("answer") == 5 else 0.0}

    def close(self):
        pass
