# Static aerodynamic polar data

Open **Analysis > Aerodynamic polar data** to import a CSV. Assigned data is embedded in the project and used by Run BEMT and the `analyze` CLI. Removing the assignment restores the assumed linear-lift/drag model.

Required header, in this order:

```csv
radius_fraction,reynolds,mach,alpha_deg,cl,cd
```

Every combination of radius, Reynolds number, Mach number and angle must appear exactly once: a complete rectangular grid. Use 2–32768 rows; at least two angles; at most 16 radial positions, 32 Reynolds levels, 16 Mach levels and 721 angles. Lift/drag are dimensionless; angles are degrees; radial positions are r/R for the supported propeller geometry. Cd must be nonnegative. Imported CSVs are limited to 4 MiB.

Coefficients interpolate linearly in angle, Mach and radial position, and linearly in log(Re). Radial assignment clamps outside its first/last keyframes; a single radial keyframe assigns the same table across the lifting span. The user assigns these data to blade sections: Katana does not infer polars from CAD coordinates, airfoil names or thickness changes. Geometry changes invalidate the assignment until the CSV is reviewed and reimported. Reference-image alignment and project renaming do not invalidate it.

Angle extrapolation is always refused. Reynolds/Mach queries outside the data are refused by default. The optional **Allow Reynolds/Mach boundary clamping** control explicitly enables constant boundary coefficients and records a warning if used. A single-Re or single-Mach table generally needs this option to cover changing local flow; that is a modeling assumption, not newly generated aerodynamic data.

Kinematic viscosity and speed of sound are explicit SI inputs. Katana does not derive them from temperature or density. Local relative speed is `Omega*R*sqrt(r*r + lambda*lambda)`; Reynolds number is speed times local chord divided by kinematic viscosity, and Mach number is speed divided by sound speed. Radial diagnostics retain Re, Mach and whether a boundary value was used.

## Numerical formulation

The existing positive-loading, small-angle, no-swirl hover equations are retained. For each annulus, the polar branch balances

```text
4 F lambda^2 r = 0.5 sigma Cl(alpha, Re, Mach, r) r^2
alpha = theta - lambda/r
dCT = 0.5 sigma Cl r^2 dr
dCPi = lambda dCT
dCP0 = 0.5 sigma Cd r^3 dr
```

`theta` includes built-in twist and collective. Prandtl tip loss is evaluated within the inflow solve when enabled. Candidate brackets are searched over the admissible data interval and angle knots, followed by bounded bisection. Detected multiple roots, negative local loading, lack of data coverage and nonconvergence reject the run. The polar residual is the absolute annular momentum-balance residual; the legacy branch retains its inflow fixed-point residual. Small-angle and no-swirl assumptions still apply, including to polars containing nonlinear or stalled coefficients. This is not a dynamic-stall, compressible-wake or general flight-regime solver.

The solver currently supports the propeller family in hover. Detached helicopter assemblies remain CAD-only pending correct lifting-root and rotor-radius mapping. Hub/grip aerodynamic loads are not computed by BEMT. CFD handoff is available for those CAD assemblies, but no CFD solve is performed by Katana.

## Provenance and verification

Projects retain the source CSV checksum, source label, assigned geometry hash, coefficient rows, fluid properties and range policy. Results retain the data hash, source checksum/label and Re/Mach diagnostics. Changing polar data or fluid properties makes previous BEMT results stale without changing the CAD geometry hash. Project schema 10 migrates earlier projects with no polar assignment. Solver 1.1.0 accepts historical 1.0.0 linear-model evidence without relabeling its version.

Verification uses synthetic data: analytic multi-axis interpolation, equality to the original closed-form linear-lift path with and without tip loss, lift sensitivity, out-of-range and multi-root rejection, forced nonconvergence, source-file removal/save/reopen, GUI import/undo and captured CLI analysis. These checks verify numerical implementation, not measured rotor performance.

`samples/synthetic-linear-polars.csv` contains `Cl=2*pi*alpha_rad` and `Cd=0.01` at all Re/Mach/radial grid points. It is deliberately synthetic and must not be treated as measured or computed airfoil performance. `samples/tabulated-fpv-prop.katana` demonstrates the workflow with this data, a rounded tip and nonzero collective.

The logarithmic Reynolds interpolation convention is also documented in [OpenFAST AeroDyn input documentation](https://openfast.readthedocs.io/en/main/source/user/aerodyn/input.html). Katana uses its own CSV contract and hover solver; it does not implement AeroDyn's file format, corrections or unsteady models. The original hover-model provenance remains in [BEMT_PROVENANCE.md](BEMT_PROVENANCE.md).
