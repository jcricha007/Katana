# Katana build plan

The 0.2 foundation spans all seven milestones. It establishes one editable project model and working paths through the desktop, CAD, preliminary hover analysis, and CFD handoff. It does not close every acceptance gate in the long-term roadmap.

## Milestones and acceptance

| Milestone | Foundation implemented in 0.2 | Acceptance work that follows |
| --- | --- | --- |
| 1. Application foundation | Installable `katana_app` package; explicit model, session, geometry, analysis, jobs, UI, and CLI boundaries; dependency diagnostics; Windows/Linux CI. | Confirm clean installations and CI results for each release; keep the public CLI and file schema compatible. |
| 2. Desktop CAD workflow | Preset selection, station editing, file operations, mm/in display, undo/redo, wireframe/shaded inspection, standard views, and background operations. | Expand real-device usability checks and failure/recovery scenarios; preserve the last accepted design during invalid edits and interrupted jobs. |
| 3. Parametric blade model | Canonical span stations, imported airfoil coordinates, chord/twist/thickness/offset controls, and root or hub/assembly dimensions. The same sections drive preview and STEP generation. | Broaden shape and root options only with representative regression cases. Add smoother section/loft strategies when their fidelity and robustness are demonstrated. |
| 4. Dependable CAD export | Isolated Gmsh/OpenCASCADE solid generation, STEP readback, body/bounds/volume checks, and publication after validation. | Native SolidWorks import, independent downstream geometry intake, and large parameter-range checks remain explicit acceptance gates. |
| 5. Usable CAD release | Python wheel metadata, Windows launcher, sample generation, file recovery infrastructure, and a native packaging script with frozen CLI/CAD smoke checks. | Produce and test the actual Windows bundle on a clean device; validate GUI behavior in that bundle; establish release/signing/distribution practices. |
| 6. Numerical analysis | Headless hover BEMT derived from the inspected BEMT-Solver routines; operating conditions, spanwise outputs, convergence information, and result provenance. | Complete broader reference-data validation, validate user-supplied polar data against measured rotor cases, and expand beyond the implemented hover assumptions before treating other operating regimes as supported. |
| 7. CFD comparison and design studies | Geometry/operating-point manifests and a reproducible CFD export handoff, with comparison identity checks. | Run a real downstream solver, document mesh/time convergence, and compare matching cases against BEMT and measurements. Automated sweeps and optimization follow validated cases. |

## Release sequence

1. **Foundation PR:** review the architecture and run the automated model, session, geometry, analysis, UI, and exchange checks. Keep the original calibration block as a regression fixture.
2. **CAD acceptance:** on Windows, load both examples, edit stations in mm and inches, save/reopen, undo/redo, and export. Import the STEP files into SolidWorks; verify expected solid count, envelope, bore dimensions, and absence of repair requests.
3. **Desktop release:** run the frozen-bundle workflow, smoke-test the executable and graphical editor, then publish a versioned artifact with its validation record.
4. **Numerical validation:** verify hover cases with documented inputs and independent benchmark calculations. Preserve model assumptions and convergence failures alongside successful results.
5. **CFD validation:** consume the exact exported geometry and operating point in the selected CFD workflow. Record solver version, mesh, boundary conditions, convergence evidence, and integrated loads before comparison.

## Data rules

- A `.katana` project is the editable source of truth. STEP, previews, analysis outputs, and CFD bundles are derived artifacts.
- Geometry is canonical in millimeters; numerical analysis receives SI quantities through an explicit conversion boundary.
- Unit changes affect presentation. Geometry edits change the geometry fingerprint and make earlier results visibly stale.
- A background result is accepted only for its matching project state. Cancellation or failure must preserve the last accepted model and saved files.
- The fast section preview shares inputs with the solid generator; it is not a substitute for solid validation or a proof that Boolean operations succeeded.
- Imported analysis and CFD results must identify their geometry and operating conditions. A filename alone is not sufficient provenance.

## Scope of the first examples

The first example is a single conventional hobby helicopter main blade. The second repeats a blade around a hub to form a three-blade FPV propeller. Public commercial dimensions establish approximate classes; section definitions and editable features are modeled assumptions. See [civilian benchmarks](CIVILIAN_BENCHMARKS.md).

Additional blade families, toroidal geometry, structural sizing, manufacturing tools, and automated optimization belong after this foundation and its validation work.


## Follow-on design PRs

See [DESIGN_UPGRADES.md](DESIGN_UPGRADES.md) for implemented planform controls, validation evidence and the remaining fidelity roadmap.

## Design-fidelity PR set (0.4)

| PR | Implemented increment | Remaining acceptance |
| --- | --- | --- |
| #6 | Embedded calibrated image overlays with unit-aware alignment and undo | Reference scale/proportion review on actual drawings |
| #7 | Rounded/custom sampled tip terminations | Broader cap parameter sweeps; exact curvature-continuous surfaces |
| #8 | Parametric hub/fork/pin bodies and interference checks | Bearings/threads, materials, structural sizing and manufacturing details |
| #9 | Collective pose in preview, STEP and CFD with pose identity | Downstream SolidWorks/CFD acceptance across the pitch envelope |
| #10 | Static polar grids in hover BEMT, bounded interpolation, provenance and stale-data rejection | Measured benchmarks, helicopter root/radius analysis mapping, non-hover and unsteady models |
