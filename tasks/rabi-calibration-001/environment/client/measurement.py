"""Read the public state, or send one action verbatim on stdin."""
import json
import os
import sys
from urllib.request import urlopen


def measure(action=None):
    base = os.getenv("QCAL_URL", "http://simulator:8000")
    path = "/state" if action is None else "/action"
    data = None if action is None else action.encode()
    with urlopen(base + path, data=data, timeout=120) as response:
        return json.load(response)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["act"]):
        sys.exit("usage: python measurement.py [act]")
    result = measure(sys.stdin.read() if len(sys.argv) > 1 else None)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    if "error" in result:
        sys.exit(1)
