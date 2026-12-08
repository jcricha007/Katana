# Hover analysis provenance and verification

Katana's first numerical analysis layer is a pure Python hover BEMT model. It
adapts the equations and data flow in John Richards' **BEMT-Solver**, reviewed at
commit [`71b7265cb5e242988ebb75ef090c804957cae916`](https://github.com/jcricha007/BEMT-Solver/tree/71b7265cb5e242988ebb75ef090c804957cae916).
No MATLAB process, downloaded code, or solver executable runs during a solve.

The reference files are `do_geom.m`, `do_bemt_given_theta0.m`, and `calc_power.m`.
The monolithic `BEMT_master.m` is deliberately not used: it combines plotting and
workspace-clearing scripts with older duplicate functions, including a different
elemental-thrust normalization. The standalone routines consistently include
the radial integration width in elemental `dCT`.

## Supported calculation

- Hover, with axial velocity exactly zero and two through sixteen rotor blades.
- CAD span stations supply radius, chord, and local geometric pitch. A separate
  operating collective is added to every section.
- Canonical CAD millimeters are converted to meters once. Density is kg/m³ and
  rotational speed is RPM. Radial coordinates are normalized by tip radius.
- Sectional solidity is `B*c/(pi*R)`. Lift is linear in angle of attack, with the
  slope specified **per radian**. The upstream MATLAB input instead used a
  per-degree slope and converted it internally.
- Profile drag is `Cd = cd0 + cd2*alpha_rad²`. The initial adapter does not expose
  the upstream linear drag term or the requested-CT collective-trim iteration.
- Prandtl tip loss is optional. Its fixed-point iteration has a configured
  maximum count, explicit residual, and under-relaxation. Failure raises an
  error and creates no accepted result. Invalid roots are not coerced into real
  values.
- Midpoint integration begins outside both the hub and the first available
  lifting station. The full rotor disk remains the coefficient reference area.

The solver returns integrated CT, CP, induced/profile power components, thrust,
torque, power, figure of merit, and radial diagnostics. It also records the
geometry hash, full operating point, all solver settings, solver version, and
an analysis hash. These hashes identify inputs; they are not signatures and do
not establish external validation. A saved result is current only when its
inputs match the active project.

## Applicability

This is a preliminary, positive-loading hover approximation. It rejects
nonzero axial velocity, single-blade assemblies, negative local pitch, invalid
inputs, and unconverged iterations. Local pitch is limited to 0–45 degrees.
Warnings identify modeled angle of attack above 12 degrees and inflow angles
above 15 degrees, where the linear-lift or small-angle assumptions become weak.

Airfoil geometry does not generate aerodynamic polars. The default lift and
drag coefficients are assumptions, not measurements or fitted airfoil data.
Reynolds-number dependence, compressibility, stall, blade interference,
hub/root losses, and structural behavior are not modeled. Sweep and dihedral
are ignored in the projected radial approximation and generate a warning.

The stored figure of merit uses the conventional full-disk ideal-hover power
reference, including when a root cutout excludes part of the lifting span.
Zero-thrust cases report zero figure of merit. A value above one is retained
with an explicit warning for investigation, not silently clipped.

## Verification included in this PR

`tests/test_analysis.py` checks:

1. An ideal-twist annulus against independently evaluated momentum identities:
   `CT = 2*lambda²*(1-r_root²)` and `CPi = lambda*CT`.
2. RPM and density scaling, and the dimensional identity `P = Q*Omega`.
3. Convergence of the profile-drag integral to its analytical value.
4. Bounded tip-loss convergence, explicit failure, and operating-range rejection.
5. Deterministic results, input-sensitive analysis hashes, serialization, and
   refusal of malformed or internally inconsistent saved evidence.

These checks verify numerical implementation and data handling. They do not
claim MATLAB execution parity, experimental agreement, or CFD validation.
Those comparisons require recorded reference cases and matching operating
conditions in later validation work.

## Further integration

Next work should add regression exports from a reviewed MATLAB reference run,
airfoil polar tables with Reynolds/Mach provenance, supported axial-flow
equations, bounded collective trim, and comparisons with mesh-converged CFD.
Operating conditions and geometry revisions must match before comparing loads.
