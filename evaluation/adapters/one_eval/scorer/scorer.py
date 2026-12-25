"""Agent Eval code scorer. The operator supplies the snapshot and trusted log."""
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qcal_verify import score as replay
from simulators.multiqubit.environment import strict_loads


def score(output, expected, context=None):
    """Ignore agent text. Missing evidence is a setup error, never a model failure."""
    if isinstance(expected, str):
        expected = strict_loads(expected)
    if (not isinstance(expected, dict) or set(expected) != {"case_id"}
            or not isinstance(expected["case_id"], str)
            or not re.fullmatch("[0-9a-f]{24}", expected["case_id"])):
        raise ValueError("Expected one public case_id")
    if not context or not context.get("artifacts_dir"):
        raise ValueError("Missing trusted artifacts_dir")
    root = Path(context["artifacts_dir"])
    record = root / "output" / "record.json"
    if record.parent.is_symlink() or record.is_symlink() or not record.is_file():
        raise ValueError("Missing or unsafe measurement record")
    # This mount belongs to the verifier, never to the agent's workspace.
    case = strict_loads(Path(os.environ["QCAL_PRIVATE_CASE"]).read_bytes())
    if case["case_id"] != expected["case_id"]:
        raise ValueError("Wrong verifier snapshot")
    passed, metrics = replay(case, strict_loads(record.read_bytes()))
    return {"score": float(passed), "passed": passed, "metadata": metrics,
            "reasoning": f"{metrics['population']}: {metrics['status']}"}
