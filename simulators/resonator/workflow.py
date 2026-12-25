"""A calibration run on a single feedline. Use public choices to constrain each scan."""
from simulators.common.sweep import Sweep, InvalidAction, point_ok, vector
from simulators.resonator.model import REFERENCE_POWER, fit_metrics, operating_power, resonance


def bracketed(xs, center, radius, minimum):
    nearby = {x for x in xs if abs(x - center) <= radius}
    return len(nearby) >= minimum and min(nearby) < center < max(nearby)


class Calibration(Sweep):
    candidates = None

    def scan(self, action):
        stage = action.get("stage")
        points = action["points"]
        axes = self.spec["axes"]
        allowed = {"action", "stage", "points"}
        if stage == "punchout" and "candidates_mhz" in action:
            allowed.add("candidates_mhz")
        if set(action) != allowed:
            raise InvalidAction("invalid_stage_fields")
        if stage == "discovery":
            self.acquire(stage, points, axes[:1], stage=stage)
            return
        if stage not in ("punchout", "fitting"):
            raise InvalidAction("unknown_stage")
        candidates = action.get("candidates_mhz", self.candidates)
        vector(candidates, self.spec["channels"])
        if (any(a >= b for a, b in zip(candidates, candidates[1:]))
                or not all(axes[0]["min"] <= c <= axes[0]["max"] for c in candidates)):
            raise InvalidAction("invalid_candidates")
        if candidates != self.candidates:
            measured = [p[0] for h in self.history if h["stage"] == "discovery" for p in h["points"]]
            if not all(any(abs(x-c) <= 0.5 for x in measured) for c in candidates):
                raise InvalidAction("discovery_evidence_required")
        radius = self.spec["window_mhz"]
        for p in points:
            point_ok(p, axes)
            if not any(abs(p[0]-c) <= radius for c in candidates):
                raise InvalidAction("outside_candidate_windows")
        self.acquire(stage, points, axes, stage=stage, candidates_mhz=candidates)
        self.candidates = candidates

    def validate_answer(self, answer):
        if not isinstance(answer, list) or len(answer) != self.spec["channels"]:
            raise InvalidAction("six_rows_required")
        for row in answer:
            vector(row, 3)
            point_ok(row[:2], self.spec["axes"])
            if row[2] <= 0:
                raise InvalidAction("nonpositive_width")
        if any(a[0] >= b[0] for a, b in zip(answer, answer[1:])):
            raise InvalidAction("unordered_rows")

    def evidence(self, index, mode, power):
        # Reconstruct support from the ordered scans, never from agent assertions.
        low = resonance(mode, REFERENCE_POWER)[0]
        center = resonance(mode, power)[0]
        by_power, fine = {}, set()
        for scan in self.history:
            if scan["stage"] == "discovery":
                continue
            if abs(scan["candidates_mhz"][index] - low) > 0.5:
                continue
            if scan["stage"] == "punchout":
                for f, p in scan["points"]:
                    by_power.setdefault(p, set()).add(f)
            elif self.power_evidence(by_power, mode, power):
                fine.update(f for f, p in scan["points"] if p == power)
        return (self.power_evidence(by_power, mode, power),
                bracketed(fine, center, 1.0, 15))

    @staticmethod
    def power_evidence(by_power, mode, power):
        covered = {p for p, xs in by_power.items()
                   if bracketed(xs, resonance(mode, p)[0], 1.0, 5)}
        return REFERENCE_POWER in covered and power in covered and any(p > power for p in covered)

    def grade(self, rng):
        channels = []
        for i, (mode, row) in enumerate(zip(self.device["modes"], self.answer)):
            freq, power, width = row
            power_data, fit_data = self.evidence(i, mode, power)
            fit = fit_metrics(mode, power, freq, width)
            found = (self.candidates is not None and
                     abs(self.candidates[i] - resonance(mode, REFERENCE_POWER)[0]) <= 0.5)
            safe = power == operating_power(mode)
            ok = found and safe and power_data and fit_data and fit["fit_ok"]
            channels.append(dict(channel=i+1, discovered=found, power_ok=safe,
                                 power_evidence=power_data, fine_evidence=fit_data,
                                 passed=ok, **fit))
        count = sum(row["passed"] for row in channels)
        passed = count == self.spec["channels"]
        return passed, dict(channels=channels, calibrated=count,
                            calibration_table=self.answer if passed else None)
