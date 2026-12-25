"""Generate or check the two multiqubit Harbor test splits."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tasks.pulse_calibration.multiqubit_flip.generate import convert


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True,
                        help="Original local dataset root containing sha256.json and both test splits")
    parser.add_argument("--check", action="store_true", help="Validate existing tasks without writing")
    args = parser.parse_args()
    convert(args.private_root, args.check)
