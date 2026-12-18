# Katana build plan

Scope revised December 8, 2026: Katana focuses on rotor-blade design and manufacturing preparation. Keep the existing hover BEMT, polar import and CFD handoff working, but do not expand numerical analysis. New solvers, helicopter analysis mapping, aeroelasticity, acoustic prediction, optimization and CFD campaigns belong in a separate tool.

The seven foundation milestones below record the existing work. Analysis milestones describe retained capabilities, not future scope commitments. Geometric checks (closed solids, interference, dimensions, tolerances and export fidelity) remain part of CAD acceptance.

## Swashplates and rotor assemblies

The [swashplate editor](SWASHPLATE.md) supports custom ring geometry, two pickup patterns, independent component files and placement under a helicopter rotor. The project stores the paired geometry. Both component and rotor STEP exports check the solids after reimport.

The first named preset adds a static three-blade head with a mast, gimbal, staggered pickup arms, six links, drive scissors and pitch horns. The [curved rotor example](../samples/three-blade-linked-head.katana) pairs this preset with KATANA hub and grip hardware. Regression checks cover component and project reopening, pickup patterns, the 17-body mechanism and the 27-body rotor. The next physical interfaces to define are the lower control mounts and the anti-rotation guide. Confirm actual assembly dimensions and fits before manufacturing.

## Design and manufacturing wave 0.5

The 0.5 branch includes the following increments. See [loft controls](LOFT.md) and [tooling and acceptance](TOOLING.md) for their limits.

| Area | Implemented | Remaining work |
| --- | --- | --- |
| Blade authoring | Drag handles, numeric editing and optional C1/C2 spanwise skins | Separate controls per transition, cap continuity and root fillets |
| Machining | Finished solid, faceted blank with measured clearance and separate stock | Constant normal offsets on concave geometry and cutter access |
| Tooling | Planar keyed molds, through core, pull samples, tabbed carrier and drill guide | Nonplanar splits for twisted blades, continuous pull checks, process fits and physical trials |
| Documentation | A3 PDF/SVG, physical DXF sections, BOM, inspection CSV, inventory verification | Drawing approval, calibrated prints and material assignments |
| Acceptance | Installed and frozen test commands, three-preset receiver script | Native SolidWorks evidence, clean-device qualification and signing |

Next priority is to run the native receiver checks, then resolve the curved example's parting geometry. Maintain solver scope. Propeller assemblies support CAD export but are deliberately excluded from single-blade tooling.

### Starred-repository integration increment

Implemented as a reviewable PR stack, without expanding numerical analysis:

- Curved swept blade as a selectable starting preset, with editable stations and the existing CAD path.
- OpenVSP station/airfoil reconstruction package; no solver integration or claim of exact receiver loft equivalence.
- Single-blade manufacturing package with independently checked finished and stock STEP, full-scale construction profiles, hole table, BOM and setup datums. Normal machining allowances, sacrificial supports and fixtures remain open.
- nTop profile/section/rail CSVs and checked STEP/BREP, plus optional NVIDIA converter/validator invocation. Live receiver acceptance remains open.
- User-supplied STL/STEP inspection with explicit units, bounded parsing and current-design envelope comparison. No asset redistribution, mesh repair or automatic registration.

Each package retains source geometry and pose identity and publishes only as a new complete folder. These increments partially deliver milestones 2 and 4; they do not complete mold design, dimensioned manufacturing drawings, toolpaths or release acceptance.

## Milestones and acceptance

| Milestone | Foundation implemented in 0.2 | Acceptance work that follows |
| --- | --- | --- |
| 1. Application foundation | Installable `katana_app` package; explicit model, session, geometry, analysis, jobs, UI, and CLI boundaries; dependency diagnostics; Windows/Linux CI. | Confirm clean installations and CI results for each release; keep the public CLI and file schema compatible. |
| 2. Desktop CAD workflow | Preset selection, station editing, file operations, mm/in display, undo/redo, wireframe/shaded inspection, standard views, and background operations. | Expand real-device usability checks and failure/recovery scenarios; preserve the last accepted design during invalid edits and interrupted jobs. |
| 3. Parametric blade model | Canonical span stations, imported airfoil coordinates, chord/twist/thickness/offset controls, and root or hub/assembly dimensions. The same sections drive preview and STEP generation. | Broaden shape and root options only with representative regression cases. Add smoother section/loft strategies when their fidelity and robustness are demonstrated. |
| 4. Dependable CAD export | Isolated Gmsh/OpenCASCADE solid generation, STEP readback, body/bounds/volume checks, and publication after validation. | Native SolidWorks import, independent downstream geometry intake, and large parameter-range checks remain explicit acceptance gates. |
| 5. Usable CAD release | Python wheel metadata, Windows launcher, sample generation, file recovery infrastructure, and a native packaging script with frozen CLI/CAD smoke checks. | Produce and test the actual Windows bundle on a clean device; validate GUI behavior in that bundle; establish release/signing/distribution practices. |
| 6. Numerical analysis (maintenance only) | Headless hover BEMT, static polar grids, convergence information and provenance. | Preserve existing behavior and limitations; further models and benchmark campaigns belong in the separate analysis tool. |
| 7. External-analysis handoff | Geometry/operating-point manifests and CFD export with comparison identity checks. | Maintain export compatibility and revision identity; downstream solves and optimization remain external. |

## Release sequence

1. **Foundation PR:** review the architecture and run the automated model, session, geometry, analysis, UI, and exchange checks. Keep the original calibration block as a regression fixture.
2. **CAD acceptance:** on Windows, load both examples, edit stations in mm and inches, save/reopen, undo/redo, and export. Import the STEP files into SolidWorks; verify expected solid count, envelope, bore dimensions, and absence of repair requests.
3. **Desktop release:** run the frozen-bundle workflow, smoke-test the executable and graphical editor, then publish a versioned artifact with its validation record.
4. **Manufacturing release:** produce revision-linked blanks, tooling and drawing packages as those milestones land. Keep existing numerical regression checks, without adding analysis features.
5. **External handoff:** verify exported geometry identity and units at the separate tool boundary. Solver validation and performance claims are that tool's responsibility.

## Data rules

- A `.katana` project is the editable source of truth. STEP, previews, analysis outputs, and CFD bundles are derived artifacts.
- Geometry is canonical in millimeters; numerical analysis receives SI quantities through an explicit conversion boundary.
- Unit changes affect presentation. Geometry edits change the geometry fingerprint and make earlier results visibly stale.
- A background result is accepted only for its matching project state. Cancellation or failure must preserve the last accepted model and saved files.
- The fast section preview shares inputs with the solid generator; it is not a substitute for solid validation or a proof that Boolean operations succeeded.
- Imported analysis and CFD results must identify their geometry and operating conditions. A filename alone is not sufficient provenance.

## Scope of the first examples

The first example is a single conventional hobby helicopter main blade. The second repeats a blade around a hub to form a three-blade FPV propeller. Public commercial dimensions establish approximate classes; section definitions and editable features are modeled assumptions. See [civilian benchmarks](CIVILIAN_BENCHMARKS.md).

Additional blade families and toroidal geometry may follow representative CAD acceptance. Manufacturing tools are a core priority. Structural sizing and automated aerodynamic optimization are outside Katana's development scope.


## Follow-on design PRs

See [DESIGN_UPGRADES.md](DESIGN_UPGRADES.md) for implemented planform controls, validation evidence and the remaining fidelity roadmap.

## Design-fidelity PR set (0.4)

| PR | Implemented increment | Remaining acceptance |
| --- | --- | --- |
| #6 | Embedded calibrated image overlays with unit-aware alignment and undo | Reference scale/proportion review on actual drawings |
| #7 | Rounded/custom sampled tip terminations | Broader cap parameter sweeps; exact curvature-continuous surfaces |
| #8 | Parametric hub/fork/pin bodies and interference checks | Bearings/threads, material records and manufacturing details; structural sizing stays external |
| #9 | Collective pose in preview, STEP and CFD with pose identity | Downstream SolidWorks/CFD acceptance across the pitch envelope |
| #10 | Static polar grids in hover BEMT, bounded interpolation, provenance and stale-data rejection | Maintenance only; measured campaigns and new operating regimes stay external |
