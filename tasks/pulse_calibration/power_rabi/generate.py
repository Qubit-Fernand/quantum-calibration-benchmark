"""Build the single-qubit Power Rabi trial with its public example and oracle."""
from pathlib import Path
import tempfile

from tasks.common.harbor import bundle, write_task

HERE = Path(__file__).resolve().parent
TASK = "rabi-calibration-001"


def prepare(parent):
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="trial-", dir=parent)).resolve()
    (run / "private").mkdir(mode=0o700)
    template = HERE / "template"
    files = bundle(template, "singlequbit_rabi",
                   ("rabi_env", "rabi_demo", "rabi_overdispersed", "rabi_power"),
                   instruction=HERE / "prompts/instruction.md", oracle=True)
    case = (template / "environment/simulator/case.json").read_bytes()
    files["environment/simulator/case.json"] = files["tests/case.json"] = case
    write_task(run / TASK, files)
    return run
