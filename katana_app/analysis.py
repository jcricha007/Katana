"""Bounded, headless hover BEMT for preliminary rotor comparisons.

The hover equations follow the standalone routines in John Richards'
BEMT-Solver at 71b7265. See docs/BEMT_PROVENANCE.md for assumptions and
verification scope. This module neither launches MATLAB nor loads code from
project files. All lengths cross the CAD/analysis boundary in SI units.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import re
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .model import OperatingPoint, Project

SOLVER_NAME = "Katana hover BEMT"
SOLVER_VERSION = "1.1.0"
RESULT_SCHEMA_VERSION = 1
_HASH = re.compile(r"^[0-9a-f]{64}$")


class AnalysisError(ValueError):
    """Inputs or a numerical result do not satisfy the hover model contract."""


class ConvergenceError(AnalysisError):
    """The bounded tip-loss iteration did not converge; no result is accepted."""


def _finite(value: Any, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise AnalysisError(f"{label} must be a finite number.")
    return float(value)


def _positive(value: Any, label: str) -> float:
    result = _finite(value, label)
    if result <= 0:
        raise AnalysisError(f"{label} must be greater than zero.")
    return result


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _analysis_hash(geometry_hash: str, operating: dict, settings: dict, solver_version=SOLVER_VERSION) -> str:
    content = {"geometry_hash": geometry_hash, "operating_point": operating,
               "settings": settings, "solver_name": SOLVER_NAME,
               "solver_version": solver_version}
    return hashlib.sha256(_canonical(content).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AnalysisResult:
    geometry_hash: str
    analysis_hash: str
    operating_point: dict[str, float]
    thrust_n: float
    torque_nm: float
    power_w: float
    ct: float
    cp: float
    figure_of_merit: float
    converged: bool
    warnings: list[str]
    stations: list[dict[str, float | int]]
    settings: dict[str, Any]
    cpi: float
    cp0: float
    iterations: int
    residual: float
    solver_name: str = SOLVER_NAME
    solver_version: str = SOLVER_VERSION
    schema_version: int = RESULT_SCHEMA_VERSION

    def to_dict(self) -> dict:
        """Return detached JSON-compatible data; never serialize NaN or infinity."""
        return json.loads(_canonical(asdict(self)))

    @classmethod
    def from_dict(cls, record: dict) -> AnalysisResult:
        """Read saved evidence, rejecting unsupported or internally invalid data.

        A stored result is historical evidence. The caller must compare its
        geometry and operating point with the active project before displaying
        it as current. The input hash is provenance, not a signature.
        """
        expected = set(cls.__dataclass_fields__)
        if not isinstance(record, dict) or set(record) != expected:
            raise AnalysisError("Unsupported BEMT result fields.")
        if (record["schema_version"] != RESULT_SCHEMA_VERSION
                or type(record["schema_version"]) is not int
                or record["solver_name"] != SOLVER_NAME
                or record["solver_version"] not in ("1.0.0",SOLVER_VERSION)):
            raise AnalysisError("Unsupported BEMT result schema or solver version.")
        for field in ("geometry_hash", "analysis_hash"):
            if not isinstance(record[field], str) or not _HASH.fullmatch(record[field]):
                raise AnalysisError(f"Invalid {field} in BEMT result.")
        if record["converged"] is not True:
            raise AnalysisError("An unconverged BEMT result cannot be accepted.")
        operating = _operating_dict(record["operating_point"])
        settings = _settings_from_dict(record["settings"])
        expected_hash = _analysis_hash(record["geometry_hash"], operating, settings, record["solver_version"])
        if record["solver_version"]=="1.0.0" and "polar_data_hash" in settings:
            raise AnalysisError("Legacy solver results cannot contain tabulated polar settings.")
        if record["analysis_hash"] != expected_hash:
            raise AnalysisError("BEMT input hash does not match saved settings.")
        for field in ("thrust_n", "torque_nm", "power_w", "ct", "cp", "cpi", "cp0",
                      "figure_of_merit", "residual"):
            if _finite(record[field], field) < 0:
                raise AnalysisError(f"Saved {field} must be nonnegative.")
        if (type(record["iterations"]) is not int
                or not 0 <= record["iterations"] <= settings["max_iterations"]):
            raise AnalysisError("Invalid saved iteration count.")
        if record["residual"] > settings["tolerance"]:
            raise AnalysisError("Saved result exceeds the convergence tolerance.")
        warnings = record["warnings"]
        if (not isinstance(warnings, list) or len(warnings) > 50
                or any(not isinstance(w, str) or len(w) > 2000 for w in warnings)):
            raise AnalysisError("Invalid BEMT warning list.")
        stations = record["stations"]
        if not isinstance(stations, list) or len(stations) != settings["elements"]:
            raise AnalysisError("Saved radial diagnostics do not match element count.")
        previous = -1.0
        diagnostic_fields = {"radius_fraction", "radius_m", "chord_m", "pitch_deg",
                             "inflow_ratio", "inflow_angle_deg", "alpha_deg", "cl", "cd",
                             "tip_loss_factor", "dct", "dcpi", "dcp0", "dcp",
                             "dthrust_n", "dtorque_nm", "iterations", "residual"}
        if "polar_data_hash" in settings:
            diagnostic_fields.update(("reynolds","mach","polar_clamped"))
        for row in stations:
            if not isinstance(row, dict) or set(row) != diagnostic_fields:
                raise AnalysisError("Invalid saved radial diagnostic fields.")
            for name, value in row.items():
                _finite(value, name)
            if "polar_data_hash" in settings and (row["reynolds"]<=0 or row["mach"]<0 or type(row["polar_clamped"]) is not int or row["polar_clamped"] not in (0,1)):
                raise AnalysisError("Invalid saved polar query diagnostics.")
            radius = row["radius_fraction"]
            if not previous < radius < 1:
                raise AnalysisError("Saved radial positions must increase inside the disk.")
            previous = radius
            if not 0 < row["tip_loss_factor"] <= 1:
                raise AnalysisError("Invalid saved tip-loss factor.")
            if (type(row["iterations"]) is not int
                    or not 0 <= row["iterations"] <= settings["max_iterations"]
                    or not 0 <= row["residual"] <= settings["tolerance"]):
                raise AnalysisError("Invalid saved radial convergence evidence.")
        close = lambda a, b: math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
        if not close(record["cp"], record["cpi"] + record["cp0"]):
            raise AnalysisError("Saved power components are inconsistent.")
        if not close(record["power_w"], record["torque_nm"] * operating["rpm"] * math.pi / 30):
            raise AnalysisError("Saved power and torque are inconsistent.")
        for total, radial in (("ct", "dct"), ("cpi", "dcpi"), ("cp0", "dcp0"),
                              ("thrust_n", "dthrust_n"), ("torque_nm", "dtorque_nm")):
            if not close(record[total], math.fsum(row[radial] for row in stations)):
                raise AnalysisError("Saved integrated loads disagree with radial diagnostics.")
        return cls(**json.loads(_canonical(record)))


def _operating_dict(operating: Any) -> dict[str, float]:
    record = operating.to_dict() if hasattr(operating, "to_dict") else operating
    fields = {"rpm", "collective_deg", "density_kg_m3", "axial_velocity_m_s"}
    if not isinstance(record, dict) or set(record) != fields:
        raise AnalysisError("Operating point must specify RPM, collective, density and axial velocity.")
    record = {key: _finite(value, key) for key, value in record.items()}
    _positive(record["rpm"], "RPM")
    _positive(record["density_kg_m3"], "Density")
    if record["rpm"] > 1_000_000 or record["density_kg_m3"] > 100:
        raise AnalysisError("RPM or air density is outside the supported numerical range.")
    if record["axial_velocity_m_s"] != 0:
        raise AnalysisError("This solver supports hover only; axial velocity must be zero.")
    return record


def _settings_from_dict(settings: dict) -> dict:
    fields = {"elements", "lift_slope_per_rad", "cd0", "cd2", "tip_loss",
              "max_iterations", "tolerance", "relaxation", "tip_loss_floor"}
    if isinstance(settings,dict) and "polar_data_hash" in settings:
        fields.update(("polar_data_hash","polar_source_sha256","polar_source","kinematic_viscosity_m2_s","speed_of_sound_m_s","polar_model"))
        for key in ("polar_data_hash","polar_source_sha256"):
            if not isinstance(settings.get(key),str) or not _HASH.fullmatch(settings[key]):
                raise AnalysisError("Invalid polar provenance hash.")
        if not isinstance(settings.get("polar_source"),str) or not 1<=len(settings["polar_source"])<=300:
            raise AnalysisError("Invalid polar source label.")
        if settings.get("polar_model")!="tabulated-small-angle-v1": raise AnalysisError("Unsupported polar formulation.")
        if not 1e-8<=_finite(settings.get("kinematic_viscosity_m2_s"),"Kinematic viscosity")<=.01 or not 50<=_finite(settings.get("speed_of_sound_m_s"),"Speed of sound")<=2000:
            raise AnalysisError("Invalid polar fluid properties.")
    if not isinstance(settings, dict) or set(settings) != fields:
        raise AnalysisError("Unsupported hover solver settings.")
    for key, low, high in (("elements", 8, 4000), ("max_iterations", 1, 10000)):
        if type(settings[key]) is not int or not low <= settings[key] <= high:
            raise AnalysisError(f"{key} must be an integer between {low} and {high}.")
    if type(settings["tip_loss"]) is not bool:
        raise AnalysisError("tip_loss must be true or false.")
    if not 0 < _finite(settings["lift_slope_per_rad"], "Lift slope") <= 20:
        raise AnalysisError("Lift slope must be in (0, 20] per radian.")
    for key, high in (("cd0", 1), ("cd2", 10)):
        if not 0 <= _finite(settings[key], key) <= high:
            raise AnalysisError(f"{key} must be in [0, {high}].")
    if not 1e-12 <= _finite(settings["tolerance"], "Tolerance") <= 1e-3:
        raise AnalysisError("Tolerance must be between 1e-12 and 1e-3.")
    if settings["relaxation"] != 0.5 or settings["tip_loss_floor"] != 1e-6:
        raise AnalysisError("Unsupported iteration formulation.")
    return dict(settings)


def _interpolate(stations: tuple, radius: float, name: str) -> float:
    for left, right in zip(stations, stations[1:]):
        if radius <= right.radius_fraction:
            fraction = (radius - left.radius_fraction) / (right.radius_fraction - left.radius_fraction)
            return getattr(left, name) + fraction * (getattr(right, name) - getattr(left, name))
    return getattr(stations[-1], name)


def _inflow(theta: float, radius: float, solidity_slope: float, factor: float) -> float:
    # Rationalized Glauert expression avoids cancellation for small pitch.
    return 2 * theta * radius / (math.sqrt(1 + 32 * factor * theta * radius / solidity_slope) + 1)


def _tip_factor(blades: int, radius: float, inflow: float, floor: float) -> float:
    phi = inflow / radius
    if phi <= 0:
        return 1.0
    f = blades * (1 - radius) / (2 * radius * math.sin(phi))
    return max(floor, 2 * math.acos(math.exp(-f)) / math.pi)


def solve_hover(project: Project, operating: OperatingPoint, *, elements: int = 60,
                lift_slope_per_rad: float = 2 * math.pi, cd0: float = 0.01,
                cd2: float = 0.02, tip_loss: bool = True,
                max_iterations: int = 500, tolerance: float = 1e-9) -> AnalysisResult:
    """Solve a positive-loading hover rotor, or raise without accepting a result.

    Pitch is the interpolated CAD twist plus operating collective. The model
    uses supplied static polar grids when assigned, otherwise linear lift and
    Cd = cd0 + cd2 * alpha_rad**2. Airfoil shape alone does not supply a polar. A single displayed helicopter blade needs a rotor blade count before
    analysis. Advancing flow and negative local pitch require a different model.
    """
    op = _operating_dict(operating)
    settings = _settings_from_dict({"elements": elements, "lift_slope_per_rad": lift_slope_per_rad,
                                   "cd0": cd0, "cd2": cd2, "tip_loss": tip_loss,
                                   "max_iterations": max_iterations, "tolerance": tolerance,
                                   "relaxation": 0.5, "tip_loss_floor": 1e-6})
    if type(project.blade_count) is not int or not 2 <= project.blade_count <= 16:
        raise AnalysisError("Hover analysis requires a rotor with 2–16 blades; a single blade CAD model is not a rotor assembly.")
    if getattr(project,"loop_spacing_mm",0):
        raise AnalysisError("Toroidal loops require a different analysis model.")
    if getattr(project, "family", None) == "rc-heli-blade":
        raise AnalysisError("Detached helicopter blade assemblies are CAD-only; lifting-root and rotor-radius mapping is not yet supported by BEMT.")
    rotor_radius = _positive(project.span_mm, "Rotor radius") / 1000
    root_radius = _finite(project.hub_radius_mm, "Hub radius") / 1000
    if not 0 <= root_radius < rotor_radius:
        raise AnalysisError("Hub radius must be inside the rotor tip.")
    from .planform import effective_stations
    stations = effective_stations(project)
    if not 2 <= len(stations) <= 1000:
        raise AnalysisError("A rotor needs 2–1000 ordered span stations.")
    previous = -1.0
    for station in stations:
        r = _finite(station.radius_fraction, "Station radius")
        if not previous < r <= 1 or r < 0:
            raise AnalysisError("Station radii must increase from root to tip within [0, 1].")
        previous = r
        _positive(station.chord_mm, "Station chord")
        for name in ("twist_deg", "sweep_mm", "dihedral_mm"):
            _finite(getattr(station, name), name)
    if not math.isclose(stations[-1].radius_fraction, 1, abs_tol=1e-12):
        raise AnalysisError("The final span station must reach radius fraction 1.")
    r_start = max(root_radius / rotor_radius, stations[0].radius_fraction)
    if r_start >= 0.95:
        raise AnalysisError("The active lifting span must extend inward of 95% radius.")
    geometry_hash = project.geometry_hash()
    if not isinstance(geometry_hash, str) or not _HASH.fullmatch(geometry_hash):
        raise AnalysisError("Project does not provide a valid geometry revision hash.")

    polar = getattr(project,"polar_data",None)
    if polar is not None:
        if polar.geometry_hash != geometry_hash:
            raise AnalysisError("Polar assignment is stale after a geometry edit. Review the section data and reimport the CSV for this design.")
        settings.update(polar_data_hash=polar.data_hash,polar_source_sha256=polar.source_sha256,polar_source=polar.source,
                        kinematic_viscosity_m2_s=polar.kinematic_viscosity_m2_s,speed_of_sound_m_s=polar.speed_of_sound_m_s,polar_model="tabulated-small-angle-v1")
        settings=_settings_from_dict(settings)
    warnings = ["Preliminary hover model: linear lift and assumed drag coefficients; no Reynolds, compressibility, stall, or experimental calibration."]
    if polar is not None:
        warnings=["Static user-assigned spanwise polars; small-angle, no-swirl hover momentum. No dynamic stall or experimental calibration of this rotor model.",
                  "Polars are assigned by CSV radius; Katana does not infer them from CAD airfoil shape. Fluid viscosity and speed of sound are user inputs."]
    if any(abs(st.sweep_mm) > 1e-9 or abs(st.dihedral_mm) > 1e-9 for st in stations):
        warnings.append("Sweep and dihedral are ignored; analysis uses projected radial station geometry.")
    if getattr(project, "airfoil_sections", ()) and polar is None:
        warnings.append("Spanwise airfoil shapes and camber do not change this solver's assumed linear lift/drag laws; no tabulated polar data is assigned.")
    if getattr(project, "tip_rake_deg", 0):
        warnings.append("Tip rake is not represented by this radial blade-element model.")
    if r_start > 0:
        warnings.append(f"The inner {100 * r_start:.3g}% of radius is excluded from lifting-area integration; hub/root losses are not modeled.")
    dr = (1 - r_start) / elements
    omega = op["rpm"] * math.pi / 30
    tip_speed = omega * rotor_radius
    area = math.pi * rotor_radius ** 2
    thrust_scale = op["density_kg_m3"] * area * tip_speed ** 2
    power_scale = thrust_scale * tip_speed
    if not all(math.isfinite(v) for v in (thrust_scale, power_scale)):
        raise AnalysisError("Operating conditions overflow the supported numerical range.")
    rows = []
    max_alpha = max_phi = 0.0
    max_residual = 0.0
    peak_iterations = 0
    for index in range(elements):
        radius = r_start + (index + 0.5) * dr
        chord = _interpolate(stations, radius, "chord_mm") / 1000
        pitch_deg = _interpolate(stations, radius, "twist_deg") + op["collective_deg"]
        if not 0 <= pitch_deg <= 45:
            raise AnalysisError(f"Local pitch at r/R={radius:.4f} is {pitch_deg:.3g}°. Hover model supports 0–45°; adjust collective or use a model for this operating regime.")
        theta = math.radians(pitch_deg)
        solidity = project.blade_count * chord / (math.pi * rotor_radius)
        if polar is not None:
            from .polars import solve_polar_annulus
            inflow,factor,residual,iteration,lift,drag,reynolds,mach,clamped = solve_polar_annulus(
                polar,radius,theta,chord,tip_speed,solidity,project.blade_count,tip_loss,max_iterations,tolerance)
            phi=inflow/radius
            alpha=theta-phi
        else:
            slope_product = solidity * lift_slope_per_rad
            if not math.isfinite(slope_product) or slope_product <= 0:
                raise AnalysisError("Invalid local solidity or lift slope.")
            inflow = _inflow(theta, radius, slope_product, 1)
            factor, residual, iteration = 1.0, 0.0, 0
            if tip_loss and theta > 0:
                for iteration in range(1, max_iterations + 1):
                    factor = _tip_factor(project.blade_count, radius, inflow, settings["tip_loss_floor"])
                    target = _inflow(theta, radius, slope_product, factor)
                    residual = abs(target - inflow)
                    if residual <= tolerance:
                        break
                    inflow += settings["relaxation"] * (target - inflow)
                else:
                    raise ConvergenceError(f"Tip-loss iteration did not converge at r/R={radius:.4f} after {max_iterations} iterations (residual {residual:.3g}). No result was accepted.")
            phi = inflow / radius
            alpha = theta - phi
            lift = lift_slope_per_rad * alpha
            drag = cd0 + cd2 * alpha ** 2
        dct = 0.5 * solidity * lift * radius ** 2 * dr
        dcpi = inflow * dct
        dcp0 = 0.5 * solidity * drag * radius ** 3 * dr
        dcp = dcpi + dcp0
        row = {"radius_fraction": radius, "radius_m": radius * rotor_radius,
               "chord_m": chord, "pitch_deg": pitch_deg, "inflow_ratio": inflow,
               "inflow_angle_deg": math.degrees(phi), "alpha_deg": math.degrees(alpha),
               "cl": lift, "cd": drag, "tip_loss_factor": factor,
               "dct": dct, "dcpi": dcpi, "dcp0": dcp0, "dcp": dcp,
               "dthrust_n": dct * thrust_scale, "dtorque_nm": dcp * power_scale / omega,
               "iterations": iteration, "residual": residual}
        if polar is not None:
            row.update(reynolds=reynolds,mach=mach,polar_clamped=clamped)
        if not all(math.isfinite(value) for value in row.values()) or dct < 0:
            raise AnalysisError("The hover model produced nonfinite or negative local loading.")
        rows.append(row)
        max_alpha = max(max_alpha, abs(row["alpha_deg"]))
        max_phi = max(max_phi, abs(row["inflow_angle_deg"]))
        max_residual = max(max_residual, residual)
        peak_iterations = max(peak_iterations, iteration)
    ct = math.fsum(row["dct"] for row in rows)
    cpi = math.fsum(row["dcpi"] for row in rows)
    cp0 = math.fsum(row["dcp0"] for row in rows)
    cp = cpi + cp0
    fm = (ct ** 1.5 / math.sqrt(2) / cp) if cp > 0 else 0.0
    if polar is not None and any(row["polar_clamped"] for row in rows):
        warnings.append("Reynolds/Mach values were clamped to table boundaries under the explicitly selected range policy.")
    if max_alpha > 12 and polar is None:
        warnings.append(f"Peak modeled angle of attack is {max_alpha:.1f}°; linear lift may overpredict loading near or beyond stall.")
    if max_phi > 15:
        warnings.append(f"Peak inflow angle is {max_phi:.1f}°; the small-angle hover approximation is weak in those inner sections.")
    if fm > 1 + 1e-6:
        warnings.append("Figure of merit exceeds one; review model assumptions and radial convergence before using the result.")
    if ct == 0:
        warnings.append("Zero thrust: figure of merit is reported as zero.")
    result = AnalysisResult(geometry_hash=geometry_hash,
                            analysis_hash=_analysis_hash(geometry_hash, op, settings),
                            operating_point=op, thrust_n=ct * thrust_scale,
                            torque_nm=cp * power_scale / omega, power_w=cp * power_scale,
                            ct=ct, cp=cp, figure_of_merit=fm, converged=True,
                            warnings=warnings, stations=rows, settings=settings,
                            cpi=cpi, cp0=cp0, iterations=peak_iterations, residual=max_residual)
    return AnalysisResult.from_dict(result.to_dict())
