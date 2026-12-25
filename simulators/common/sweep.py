"""Budgeted scans and deterministic replay for synthetic development cases."""
from importlib import import_module
import json
import numpy as np


class InvalidAction(ValueError):
    pass


def fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise InvalidAction("duplicate_key")
    return value


def vector(x, size):
    if (not isinstance(x, list) or len(x) != size or
            any(type(v) not in (int, float) or not -1e9 <= v <= 1e9 for v in x)):
        raise InvalidAction("invalid_numeric_vector")


def point_ok(point, axes):
    vector(point, len(axes))
    for x, axis in zip(point, axes):
        if not axis["min"] <= x <= axis["max"]:
            raise InvalidAction("out_of_range")
        if "step" in axis:
            pos = (x - axis["min"]) / axis["step"]
            if abs(pos - round(pos)) > 1e-9:
                raise InvalidAction("off_grid")


class Sweep:
    def __init__(self, case):
        self.spec = case["public"]
        self.kind = self.spec["kind"]
        self.model = import_module("simulators." + self.spec["category"] + ".model")
        self.level = case["level"]
        self.device = case["device"]
        self.rng = np.random.default_rng(case["scan_seed"])
        self.identity = {"case_id": self.spec["case_id"]}
        self.history = []
        self.remaining = self.spec["budget"]
        self.answer = None

    def view(self):
        return dict(**self.spec, remaining=self.remaining, history=self.history)

    def apply(self, text):
        try:
            action = json.loads(text, object_pairs_hook=fields)
        except (ValueError, RecursionError):
            raise InvalidAction("invalid_json") from None
        if self.answer is not None or not isinstance(action, dict):
            raise InvalidAction("invalid_action")
        if action.get("action") == "scan":
            points = action.get("points")
            if (not isinstance(points, list) or not 1 <= len(points) <= min(128, self.remaining)
                    or len(self.history) >= self.spec.get("max_scans", 8)):
                raise InvalidAction("invalid_scan_budget")
            self.scan(action)
        elif action.get("action") == "submit" and set(action) == {"action", "answer"}:
            if not self.history:
                raise InvalidAction("scan_required")
            self.validate_answer(action["answer"])
            self.answer = action["answer"]
        else:
            raise InvalidAction("unknown_action")
        return action

    def acquire(self, kind, points, axes, **metadata):
        for point in points:
            point_ok(point, axes)
        values = [self.model.measure(kind, self.device, p, self.level, self.rng) for p in points]
        self.remaining -= len(points)
        self.history.append(dict(points=points, values=values, **metadata))

    def scan(self, action):
        if set(action) != {"action", "points"}:
            raise InvalidAction("unknown_scan_field")
        self.acquire(self.kind, action["points"], self.spec["axes"])

    def validate_answer(self, answer):
        vector(answer, self.spec["answer_size"])
        if self.kind == "optimization":
            point_ok(answer, self.spec["axes"])

    def grade(self, rng):
        return self.model.grade(self.kind, self.device, self.answer, rng)


def make_sweep(case):
    if case["public"]["kind"] == "end_to_end":
        from simulators.resonator.workflow import Calibration
        return Calibration(case)
    return Sweep(case)


def score(case, record):
    env = make_sweep(case)
    if record["case_id"] != env.identity["case_id"] or record["status"] not in (
            "finished", "open", "invalid"):
        raise ValueError("Missing or mismatched trial")
    for act in record["actions"]:
        env.apply(json.dumps(act, allow_nan=False))
    if (env.answer is not None) != (record["status"] == "finished"):
        raise ValueError("Inconsistent submission")
    metrics = dict(**env.identity, status=record["status"], scans=len(env.history),
                   points=env.spec["budget"]-env.remaining)
    if env.answer is None:
        return False, metrics
    passed, details = env.grade(np.random.default_rng(case["verification_seed"]))
    return bool(passed), dict(**metrics, **details)
