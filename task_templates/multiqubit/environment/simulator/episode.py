"""Serve observable scans only. Defer terminal measurements to the verifier."""
from simulators.multiqubit.environment import CalibrationEnv, strict_loads


class InvalidAction(ValueError):
    pass


class Episode:
    def __init__(self, root):
        case = strict_loads((root / "private_case.json").read_text())
        self.identity = {"case_id": case["case_id"]}
        self.env = CalibrationEnv.restore(case["initial"])

    def view(self):
        return self.env.public()

    def apply(self, text):
        try:
            action = strict_loads(text)
            self.env.validate(action)
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            raise InvalidAction("invalid_action") from exc
        if action["action"] == "scan":
            result = self.env.step(text)
            if result["status"] != "scan":
                raise RuntimeError("Unexpected scan result")
        return action
