import json
from simulators.common.sweep import InvalidAction, make_sweep


def Episode(root):
    return make_sweep(json.loads((root / "private_case.json").read_text()))
