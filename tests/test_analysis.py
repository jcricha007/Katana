"""Numerical verification against analytic hover cases and physical scaling."""
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
import unittest

from katana_app.analysis import AnalysisError, AnalysisResult, ConvergenceError, solve_hover


@dataclass(frozen=True)
class _Station:
    radius_fraction: float
    chord_mm: float
    twist_deg: float
    sweep_mm: float = 0.0
    dihedral_mm: float = 0.0


@dataclass(frozen=True)
class _Project:
    stations: tuple
    span_mm: float = 1000.0
    blade_count: int = 2
    hub_radius_mm: float = 200.0

    def geometry_hash(self):
        payload = json.dumps(asdict(self), sort_keys=True, allow_nan=False)
        return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class _Operating:
    rpm: float = 900.0
    collective_deg: float = 0.0
    density_kg_m3: float = 1.225
    axial_velocity_m_s: float = 0.0

    def to_dict(self):
        return asdict(self)


def _rectangular(pitch_deg=10.0):
    # Two blades, 1 m radius, 0.1 local solidity.
    chord_mm = 0.1 * math.pi * 1000 / 2
    return _Project((_Station(0.0, chord_mm, pitch_deg),
                     _Station(1.0, chord_mm, pitch_deg)))


class HoverTests(unittest.TestCase):
    def test_ideal_annular_rotor_matches_momentum_solution(self):
        # On an annulus with ideal twist, uniform induced inflow is analytic:
        # CT = 2*lambda^2*(1-r0^2), CPi = lambda*CT.
        # Supply exact ideal pitch at each midpoint, independently of the
        # solver's piecewise-linear CAD interpolation.
        count, root, inflow, sigma = 40, 0.2, 0.035, 0.1
        a = 2 * math.pi
        theta_tip = inflow + 8 * inflow ** 2 / (sigma * a)
        chord = sigma * math.pi * 1000 / 2
        radii = [root] + [root + (i + 0.5) * (1 - root) / count for i in range(count)] + [1.0]
        stations = tuple(_Station(r, chord, math.degrees(theta_tip / r)) for r in radii)
        result = solve_hover(_Project(stations), _Operating(), elements=count,
                             tip_loss=False, cd0=0, cd2=0)
        expected_ct = 2 * inflow ** 2 * (1 - root ** 2)
        self.assertAlmostEqual(result.ct, expected_ct, places=13)
        self.assertAlmostEqual(result.cpi, inflow * expected_ct, places=14)
        self.assertAlmostEqual(result.figure_of_merit, math.sqrt(1 - root ** 2), places=12)
        for row in result.stations:
            self.assertAlmostEqual(row["inflow_ratio"], inflow, places=13)

    def test_rpm_and_density_scaling_and_power_torque_identity(self):
        project = _rectangular()
        first = solve_hover(project, _Operating())
        double_rpm = solve_hover(project, _Operating(rpm=1800))
        double_density = solve_hover(project, _Operating(density_kg_m3=2.45))
        self.assertAlmostEqual(double_rpm.thrust_n / first.thrust_n, 4)
        self.assertAlmostEqual(double_rpm.torque_nm / first.torque_nm, 4)
        self.assertAlmostEqual(double_rpm.power_w / first.power_w, 8)
        self.assertAlmostEqual(double_density.thrust_n / first.thrust_n, 2)
        self.assertAlmostEqual(double_density.power_w / first.power_w, 2)
        self.assertAlmostEqual(first.power_w, first.torque_nm * 900 * math.pi / 30)

    def test_profile_drag_converges_to_analytic_integral(self):
        project = _rectangular(pitch_deg=0)
        coarse = solve_hover(project, _Operating(), elements=20, cd0=0.02, cd2=0, tip_loss=False)
        fine = solve_hover(project, _Operating(), elements=80, cd0=0.02, cd2=0, tip_loss=False)
        # Integral (sigma*Cd/2)*r^3 dr over [0.2,1].
        expected = 0.1 * 0.02 * (1 - 0.2 ** 4) / 8
        self.assertEqual(fine.ct, 0)
        self.assertEqual(fine.figure_of_merit, 0)
        self.assertLess(abs(fine.cp0 - expected), abs(coarse.cp0 - expected) / 15)
        self.assertAlmostEqual(fine.cp0, expected, delta=2e-8)

    def test_tip_loss_is_bounded_and_converged(self):
        result = solve_hover(_rectangular(), _Operating())
        without = solve_hover(_rectangular(), _Operating(), tip_loss=False)
        self.assertTrue(result.converged)
        self.assertLessEqual(result.residual, result.settings["tolerance"])
        self.assertLessEqual(result.iterations, result.settings["max_iterations"])
        self.assertLess(result.ct, without.ct)
        self.assertTrue(all(0 < row["tip_loss_factor"] <= 1 for row in result.stations))
        self.assertTrue(all(math.isfinite(v) for row in result.stations for v in row.values()))

    def test_unconverged_case_is_not_accepted(self):
        with self.assertRaisesRegex(ConvergenceError, "No result was accepted"):
            solve_hover(_rectangular(), _Operating(), max_iterations=1)

    def test_unsupported_operating_conditions_are_explicit(self):
        for condition in (_Operating(axial_velocity_m_s=1), _Operating(rpm=0),
                          _Operating(rpm=float("nan")), _Operating(density_kg_m3=-1)):
            with self.subTest(condition=condition), self.assertRaises(AnalysisError):
                solve_hover(_rectangular(), condition)
        with self.assertRaisesRegex(AnalysisError, "single blade"):
            solve_hover(replace(_rectangular(), blade_count=1), _Operating())
        with self.assertRaisesRegex(AnalysisError, "Local pitch"):
            solve_hover(_rectangular(pitch_deg=-1), _Operating())

    def test_invalid_settings_are_rejected(self):
        for settings in ({"elements": True}, {"elements": 7}, {"tip_loss": 1},
                         {"lift_slope_per_rad": float("inf")}, {"cd0": -0.1},
                         {"tolerance": 0}, {"max_iterations": 0}):
            with self.subTest(settings=settings), self.assertRaises(AnalysisError):
                solve_hover(_rectangular(), _Operating(), **settings)

    def test_analysis_hash_tracks_operating_and_solver_settings(self):
        project = _rectangular()
        a = solve_hover(project, _Operating())
        again = solve_hover(project, _Operating())
        self.assertEqual(a.to_dict(), again.to_dict())
        for condition, settings in ((_Operating(rpm=1000), {}),
                                    (_Operating(), {"elements": 61}),
                                    (_Operating(), {"cd0": 0.012})):
            other = solve_hover(project, condition, **settings)
            self.assertEqual(a.geometry_hash, other.geometry_hash)
            self.assertNotEqual(a.analysis_hash, other.analysis_hash)

    def test_result_roundtrip_and_corruption_rejection(self):
        result = solve_hover(_rectangular(), _Operating())
        record = result.to_dict()
        self.assertEqual(AnalysisResult.from_dict(record), result)
        record["warnings"].append("changed copy")
        self.assertNotIn("changed copy", result.warnings)
        for field, bad in (("converged", False), ("power_w", float("nan")),
                           ("analysis_hash", "0" * 64), ("schema_version", 99)):
            record = result.to_dict()
            record[field] = bad
            with self.subTest(field=field), self.assertRaises(AnalysisError):
                AnalysisResult.from_dict(record)
        record = result.to_dict()
        record["stations"][0]["dct"] *= 2
        with self.assertRaisesRegex(AnalysisError, "integrated loads"):
            AnalysisResult.from_dict(record)

    def test_sweep_and_dihedral_approximation_is_reported(self):
        project = _rectangular()
        project = replace(project, stations=tuple(replace(s, sweep_mm=5, dihedral_mm=2)
                                                  for s in project.stations))
        result = solve_hover(project, _Operating())
        self.assertTrue(any("Sweep and dihedral" in message for message in result.warnings))


if __name__ == "__main__":
    unittest.main()
