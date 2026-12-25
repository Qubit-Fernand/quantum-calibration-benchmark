import json
from simulators.common.sweep import InvalidAction, Sweep


class Episode(Sweep):
    def __init__(self, root):
        super().__init__(json.loads((root / "private_case.json").read_text()))
