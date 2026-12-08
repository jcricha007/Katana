# Foundation validation

Validation performed on Windows with Python 3.12.10 and Gmsh 4.15.2 for the 0.2 foundation.

## Completed

- 71 package tests passed with `KATANA_REQUIRE_CAD=1` and `KATANA_UI_TESTS=1`; no skips. This includes project migration, undo/recovery, airfoil inputs, CAD, numerical analysis, background jobs, CFD exchange, and native Tk desktop actions.
- All four original calibration-block tests passed, including a real STEP round trip.
- Both default blade families exported as one closed solid and reimported with matching bounds and volume. Edited geometry, units, through-bores, failed exports, and target collisions have regression coverage.
- Legacy version-1/2 reference geometry was compared against the original analytic-ellipse exporter for both presets. Reimported bounds and volume match within the test tolerances.
- Native Windows desktop actions exercised solid preview, STEP export, BEMT, project lifecycle, units, station editing, retained result freshness, and CFD import/comparison. The visible workbench, solid preview, and BEMT result/plot were also inspected manually through desktop controls.
- The hover solver passed independent analytic annular-hover and profile-power cases, RPM/density scaling, radial-refinement, serialization, and convergence-failure checks.
- CFD exchange tests use explicitly synthetic results. They verify metadata/STEP identity, units, operating conditions, convergence declaration, publication races, and comparison arithmetic.
- A wheel was built and installed offline, then exercised outside the source checkout: dependency diagnostics, sample generation, project validation, BEMT, STEP export, and CFD handoff.
- PowerShell scripts parsed, packaging metadata was checked, and Python sources compiled.

## Remaining acceptance

- Native SolidWorks import and independent WHISPER intake have not been performed for these blade exports.
- No real CFD solve, mesh-convergence study, wind-tunnel/bench comparison, or experimental aerodynamic validation was performed.
- The default hover model uses assumed linear lift/drag; assigned static polar grids override those coefficients. Imported airfoil geometry alone does not supply aerodynamic data. Polar validation uses synthetic numerical cases; measured rotor validation remains pending.
- The PyInstaller Windows executable was not built locally because PyInstaller was unavailable. The build script and optional CI bundle job must pass before distributing a frozen application; the packaged GUI and worker lifecycle also require acceptance.
- Windows/Ubuntu GitHub Actions results are separate from these local results. Check the PR's latest checks before merging.

## Reproduce

```powershell
python -m pip install ".[cad]"
$env:KATANA_REQUIRE_CAD = "1"
$env:KATANA_UI_TESTS = "1"
python -m unittest discover -s tests -v
python -m unittest test_katana -v
python -m katana_app doctor
```

On Linux, run the desktop suite under `xvfb-run -a` with Tk and the native libraries installed, as specified by the CI workflow.

## Version 0.4 upgrade verification

The five-PR upgrade stack passes 112 package tests plus four legacy tests on Windows with native Gmsh 4.15.2 and Tk enabled. Coverage includes image persistence/calibration, tip STEP readback, hardware interference rejection, collective pose identity, and synthetic polar verification with and without tip loss. The combined hardware sample independently reimports as five solids at 8 degrees collective; the rounded FPV sample reimports as one fused solid at 5 degrees and passes CFD bundle validation. These are geometry/software checks, not flight qualification or experimental aerodynamic validation.
