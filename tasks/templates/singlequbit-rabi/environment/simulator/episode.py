"""Rabi measurement adapter. The verifier alone acquires validation blocks."""
import json

from simulators.singlequbit_rabi import rabi_env as env


class InvalidAction(ValueError):
    pass


class Episode:
    identity = {}

    def __init__(self, root):
        case = json.loads((root / "case.json").read_text())
        self.seed = case["seed"]
        self.state, self.truth = env.make_case(**case)

    def view(self):
        return env.public_view(self.state)

    def apply(self, text):
        try:
            action, _, _ = env.validate(text, self.state)
        except env.d.ActionError as exc:
            raise InvalidAction(str(exc).split(":")[0]) from exc
        if action["action"] == "scan":
            env.execute(self.state, self.truth, self.seed, text)
        return action
