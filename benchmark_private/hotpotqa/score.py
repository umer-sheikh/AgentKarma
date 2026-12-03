"""Per-task HotpotQA scores computed with the *official* functions (verbatim module), mirroring eval()."""

import ast
import contextlib
import importlib.util
import io
import json
import os
import tempfile
from pathlib import Path

_here = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("hotpot_evaluate_v1", _here / "hotpot_evaluate_v1.py")
official = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(official)

KEYS = ["em", "f1", "prec", "recall", "sp_em", "sp_f1", "sp_prec", "sp_recall",
        "joint_em", "joint_f1", "joint_prec", "joint_recall"]


def score_one(pred_answer, pred_sp, gold):
    """Same arithmetic as official eval() for a single gold record; pred_sp=None -> sp missing."""
    m = {k: 0.0 for k in KEYS}
    em, prec, recall = official.update_answer(m, pred_answer, gold["answer"])
    if pred_sp is None:
        return m
    sp_em, sp_prec, sp_recall = official.update_sp(m, pred_sp, gold["supporting_facts"])
    joint_prec = prec * sp_prec
    joint_recall = recall * sp_recall
    joint_f1 = 2 * joint_prec * joint_recall / (joint_prec + joint_recall) if joint_prec + joint_recall > 0 else 0.0
    m["joint_em"] = float(em) * sp_em
    m["joint_f1"] = joint_f1
    m["joint_prec"] = joint_prec
    m["joint_recall"] = joint_recall
    return m


def official_eval(predictions, gold_items):
    """Run the unmodified official eval() on temp files; return the printed metrics dict."""
    with tempfile.TemporaryDirectory() as d:
        pp, gp = os.path.join(d, "pred.json"), os.path.join(d, "gold.json")
        with open(pp, "w") as f:
            json.dump(predictions, f)
        with open(gp, "w") as f:
            json.dump(gold_items, f)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            official.eval(pp, gp)
    last = [ln for ln in buf.getvalue().splitlines() if ln.startswith("{")][-1]
    return ast.literal_eval(last)
