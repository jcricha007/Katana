# Katana project brief

## Why Katana

Katana is a standalone parametric CAD workbench for civilian hobby rotor and propeller design. Its editor and exchange workflow develop independently of SKYFALL and WHISPER. HELIX is the interaction reference, not a runtime dependency.

## Working experience

1. Open an editable starter blade or propeller instead of a blank canvas.
2. Change dimensions and stations beside the live model. Keep pan, orbit, zoom, Fit, and standard views easy to reach.
3. Save the project and reopen the same parameters, airfoil coordinates, and display units. Undo/redo operates on accepted project edits.
4. Export the design as a checked STEP solid. SolidWorks receives exchange geometry rather than a native parametric feature tree.
5. Evaluate a supported preliminary hover case, then export the same geometry revision and operating conditions for downstream CFD work.

Invalid input preserves the last accepted design and explains what must be corrected. The fast section preview and native exporter share the accepted section definition; native CAD performs the final joins and bore cuts.

## Scope and sequence

- **First:** one main blade for a conventional RC helicopter in the Align HD320E 325 mm reference class. This is a single blade from a main-rotor assembly, not a one-bladed rotor system.
- **Second:** a five-inch-class FPV propeller in the Gemfan Hurricane 51433 reference class. It exercises linked blade copies joined to one hub.
- **Later:** other conventional propeller families, additional root details, and more advanced blade shapes after representative geometry and numerical cases are validated.

The public references establish dimensional classes. Sample airfoils, station distributions, and root geometry are modeled assumptions. See [civilian benchmarks](CIVILIAN_BENCHMARKS.md).

## Current foundation

Version 0.2 expands the original calibration-block prototype into a shared project model, desktop station editor, native file workflow, checked blade STEP export, headless hover BEMT, and CFD exchange foundation. Both preset families are available in the desktop and through the command line. The original block remains a regression fixture.

The [build plan](BUILD_PLAN.md) records all seven milestones and distinguishes implemented foundations from remaining acceptance. [Architecture](ARCHITECTURE.md) describes the module boundaries. The current validation record belongs to the PR and CI run for the revision being reviewed; historical prototype test counts do not establish coverage of later features.

## Next acceptance gates

Run the complete CAD/UI checks, import both preset exports into SolidWorks, and exercise the built Windows artifact. Validate the supported numerical model against independent reference cases before expanding its operating regimes. Complete downstream CFD meshing and convergence studies before interpreting BEMT/CFD differences as physical validation.

