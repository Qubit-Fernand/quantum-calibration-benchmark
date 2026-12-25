"""Prepare a local single-qubit Harbor trial."""
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tasks.common.harbor import ROOT
from tasks.pulse_calibration.power_rabi.generate import prepare


if __name__ == "__main__":
    print(prepare(ROOT / ".harbor"))
