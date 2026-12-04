"""Ledger invariants (spec §5.2) and priority ordering."""

import math

import pytest

from agentkarma.credit.ledger import Ledger


def vote(cid, credit, cat="serialization", unknown=False, ver="v1"):
    return {"component_id": cid, "version": ver, "event_ids": ["e1"], "category": cat, "role": "originator",
            "signed_credit": credit, "local_correctness": credit >= 0, "confidence": 0.8, "unknown": unknown,
            "evidence": "x", "role_violation": "", "proposed_probe": "", "alternatives": []}


def L(tmp_path, **kw):
    return Ledger(tmp_path / "l.sqlite", **kw)


def rec(led, task, votes, parts=None, fam="f"):
    led.record_critic_result(run_id="r", task_id=task, family=fam, votes=votes, rejected=[], critic_model="m",
                             prompt_version="p", participants=parts or {v["component_id"]: v["version"] for v in votes})


def stat(led, cid, cat="serialization", ch="local_credit_provisional", ver="v1", fam="f"):
    return led.stats()[(cid, ver, led.epoch(cid, ver), fam, cat, ch)]


def test_signed_credit_and_shrinkage(tmp_path):
    led = L(tmp_path, kappa=2.0)
    rec(led, "t1", [vote("edge:a->b", -0.8)])
    rec(led, "t2", [vote("edge:a->b", -0.4)])
    s = stat(led, "edge:a->b")
    assert s["n_obs"] == 2 and s["raw_mean"] == pytest.approx(-0.6)
    assert s["mean"] == pytest.approx(-1.2 / 4.0)  # S/(W+kappa)


def test_unknown_is_not_zero(tmp_path):
    led = L(tmp_path)
    rec(led, "t1", [vote("agent:x", -1.0)])
    rec(led, "t2", [vote("agent:x", 0.0, unknown=True)])
    s = stat(led, "agent:x")
    assert s["n_obs"] == 1 and s["raw_mean"] == -1.0  # the unknown vote added no observation
    assert led.coverage() == {"votes": 2, "unknown": 1, "rejected": 0}
    rec(led, "t3", [vote("agent:x", 0.0)])  # an explicit zero IS an observation
    assert stat(led, "agent:x")["n_obs"] == 2


def test_count_invariance_one_observation_per_task(tmp_path):
    led = L(tmp_path)
    rec(led, "t1", [vote("agent:x", -1.0)] * 10)  # verbose critic: 10 identical votes
    rec(led, "t1", [vote("agent:x", -1.0)])  # replay of the same task
    assert stat(led, "agent:x")["n_obs"] == 1


def test_decay_applies_to_squared_weights(tmp_path):
    led = L(tmp_path, gamma=0.5, kappa=0.0)
    rec(led, "t1", [vote("agent:x", -1.0)])
    led.advance_episode()
    rec(led, "t2", [vote("agent:x", 1.0)])
    s = stat(led, "agent:x")
    assert s["W"] == pytest.approx(1.5)  # 0.5 + 1
    assert s["raw_mean"] == pytest.approx((-0.5 + 1.0) / 1.5)
    assert s["ess"] == pytest.approx(1.5 ** 2 / (0.25 + 1.0))  # W2 decays with gamma^2
    led.advance_episode()
    s2 = stat(led, "agent:x")
    assert s2["W"] == pytest.approx(0.75) and s2["ess"] == pytest.approx(s["ess"])  # ESS invariant to uniform decay


def test_version_reset_and_unaffected_retention(tmp_path):
    led = L(tmp_path)
    led.register_versions({"agent:x": "v1", "edge:x->y": "e1", "agent:z": "z1"}, "n1")
    rec(led, "t1", [vote("agent:x", -1.0), vote("edge:x->y", -0.5, ver="e1"), vote("agent:z", 0.5, ver="z1")])
    # patch agent:x -> new version v2 (new key, empty); incident edge gets a new epoch; agent:z untouched
    led.register_versions({"agent:x": "v2", "edge:x->y": "e1", "agent:z": "z1"}, "n2")
    led.reset(["edge:x->y"], {"edge:x->y": "e1"}, reason="incident to patched agent:x")
    st = led.stats()
    assert ("agent:x", "v2", 0, "f", "serialization", "local_credit_provisional") not in st
    assert ("agent:x", "v1", 0, "f", "serialization", "local_credit_provisional") in st  # audit kept
    assert led.epoch("edge:x->y", "e1") == 1
    assert ("edge:x->y", "e1", 1, "f", "serialization", "local_credit_provisional") not in st
    assert stat(led, "agent:z", ver="z1")["n_obs"] == 1  # unaffected component retained
    view = {r["component_id"]: r for r in led.current_view({"agent:x": "v2", "edge:x->y": "e1", "agent:z": "z1"}, "f")}
    assert view["agent:x"]["local_credit_provisional_n"] == 0 and view["agent:z"]["local_credit_provisional_n"] == 1


def test_deterministic_rebuild(tmp_path):
    led = L(tmp_path)
    for i in range(5):
        rec(led, f"t{i}", [vote("agent:x", (-1) ** i * 0.5), vote("edge:a->b", -0.3)])
        led.advance_episode()
    a = led.stats()
    led.close()
    led2 = Ledger(tmp_path / "l.sqlite")
    b = led2.stats()
    assert a.keys() == b.keys() and all(math.isclose(a[k]["mean"], b[k]["mean"]) for k in a)


def test_probe_channel_validation_and_oracle_exclusion(tmp_path):
    led = L(tmp_path)
    vers = {"edge:a->b": "v1"}
    rec(led, "t1", [vote("edge:a->b", -0.8)])
    for k, d in enumerate([0.5, 1.0]):
        led.record_probe({"probe_id": "p1", "task_id": "t1", "replicate": k, "condition": "intervention", "delta": d,
                          "score": d, "baseline_score": 0, "component_ids": ["edge:a->b"]}, "f", "serialization", vers)
    assert led.close_probe("p1", vers, "serialization", "f") == pytest.approx(0.75)
    st = led.stats()
    assert st[("edge:a->b", "v1", 0, "f", "serialization", "repair_uplift")]["n_obs"] == 1
    assert st[("edge:a->b", "v1", 0, "f", "serialization", "local_credit_validated")]["n_obs"] == 1
    led.record_probe({"probe_id": "p2", "task_id": "t2", "replicate": 0, "condition": "intervention", "delta": 1.0,
                      "score": 1, "baseline_score": 0, "component_ids": ["edge:a->b"], "oracle": True}, "f", "serialization", vers)
    assert led.close_probe("p2", vers, "serialization", "f") is None  # oracle: diagnostic only


def test_patch_channel_includes_rejected(tmp_path):
    led = L(tmp_path)
    vers = {"agent:x": "v1"}
    led.record_patch_attempt(targets=["agent:x"], operator="replace_prompt_section", family="f", uplift=-0.1,
                             healthy_regression=0.0, outcome="rejected", reason="no gain", parent_version="n1",
                             candidate_hash="h", versions=vers)
    s = led.stats()[("agent:x", "v1", 0, "f", "replace_prompt_section", "patch_uplift")]
    assert s["n_obs"] == 1 and s["raw_mean"] == pytest.approx(-0.1)


def test_priority_orders_recurrent_harm_with_uplift_first(tmp_path):
    from tests_support import toy_spec_dir

    from agentkarma.programming.selection import priorities
    from agentkarma.runtime.registry import Workspace

    ws = Workspace(toy_spec_dir(tmp_path))
    vers = ws.component_versions()
    led = L(tmp_path)
    for t in range(4):
        rec(led, f"t{t}", [vote("edge:a->join", -0.8, ver=vers["edge:a->join"]), vote("agent:b", 0.5, ver=vers["agent:b"])],
            parts=vers)
    pr = priorities(led, ws.spec, vers, "f")
    assert pr[0]["component_id"] == "edge:a->join" and pr[0]["n_negative"] == 4
    assert all(r["mu_source"] == "prior" for r in pr)


def test_priority_tie_broken_by_stronger_harm(tmp_path):
    from tests_support import toy_spec_dir

    from agentkarma.programming.selection import priorities
    from agentkarma.runtime.registry import Workspace

    ws = Workspace(toy_spec_dir(tmp_path))
    vers = ws.component_versions()
    led = L(tmp_path)
    for t in range(3):  # agent:join and edge:a->join both always blamed; same F, L, cost
        rec(led, f"t{t}", [vote("agent:join", -0.3, ver=vers["agent:join"]), vote("edge:a->join", -0.9, ver=vers["edge:a->join"])],
            parts=vers)
    pr = priorities(led, ws.spec, vers, "f")
    assert pr[0]["priority"] == pytest.approx(pr[1]["priority"]) and pr[0]["component_id"] == "edge:a->join"


def test_d025_upstream_cause_beats_terminal_symptom(tmp_path):
    """Pilot regression (D025): an upstream agent blamed more often must outrank the terminal agent even though the
    terminal agent is cheaper to probe (only itself runs live)."""
    from tests_support import toy_spec_dir

    from agentkarma.programming.selection import priorities
    from agentkarma.runtime.registry import Workspace

    ws = Workspace(toy_spec_dir(tmp_path))
    vers = ws.component_versions()
    led = L(tmp_path)
    for t in range(6):  # agent:a blamed in 5/6 tasks, agent:final (symptom) in 3/6
        votes = [vote("agent:a", -0.5 if t < 5 else 0.3, ver=vers["agent:a"]),
                 vote("agent:final", -0.4 if t < 3 else 0.2, ver=vers["agent:final"])]
        rec(led, f"t{t}", votes, parts=vers)
    pr = {r["component_id"]: r for r in priorities(led, ws.spec, vers, "f")}
    assert pr["agent:a"]["priority"] > pr["agent:final"]["priority"]
    assert pr["agent:final"]["cost"] < pr["agent:a"]["cost"] <= 1.0


def test_d025_failed_attempt_demotes_target(tmp_path):
    """A component whose repair attempt showed zero uplift must become less optimistic than an untried one."""
    from tests_support import toy_spec_dir

    from agentkarma.programming.selection import priorities
    from agentkarma.runtime.registry import Workspace

    ws = Workspace(toy_spec_dir(tmp_path))
    vers = ws.component_versions()
    led = L(tmp_path)
    for t in range(4):
        rec(led, f"t{t}", [vote("agent:join", -0.6, ver=vers["agent:join"]), vote("agent:b", -0.6, ver=vers["agent:b"])],
            parts=vers)
    before = {r["component_id"]: r for r in priorities(led, ws.spec, vers, "f")}
    led.record_patch_attempt(targets=["agent:join"], operator="context", family="f", uplift=0.0, healthy_regression=None,
                             outcome="probe_rejected", reason="no effect", parent_version="n", candidate_hash="h",
                             versions=vers)
    after = {r["component_id"]: r for r in priorities(led, ws.spec, vers, "f")}
    assert after["agent:join"]["mu"] + after["agent:join"]["sigma"] < before["agent:join"]["mu"] + before["agent:join"]["sigma"]
    assert after["agent:join"]["mu"] + after["agent:join"]["sigma"] < after["agent:b"]["mu"] + after["agent:b"]["sigma"]
    assert after["agent:join"]["mu_source"].startswith("patch_uplift")
