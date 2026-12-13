# Katana project brief

## Why Katana

Katana is a standalone parametric CAD workbench for civilian hobby rotor-blade design and manufacturing preparation. Its editor and exchange workflow develop independently of SKYFALL and WHISPER. HELIX is the interaction reference, not a runtime dependency. As of December 8, 2026, the existing analysis features are retained without scope expansion; new analysis belongs in a separate tool.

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
- **Now:** the selectable curved swept blade, using the earlier generic swept-tip study with single-blade placement.
- **Next:** refined surfaces and roots, machining blanks, molds/fixtures, dimensioned drawings and revision-linked manufacturing exports after representative geometry checks.

The public references establish dimensional classes. Sample airfoils, station distributions, and root geometry are modeled assumptions. See [civilian benchmarks](CIVILIAN_BENCHMARKS.md).

## Current foundation

The foundation expanded the original calibration-block prototype into a shared project model, desktop station editor, native file workflow, checked blade STEP export, headless hover BEMT, and CFD exchange. Three starting presets use two geometry families in the desktop and CLI. The original block remains a regression fixture.

The [build plan](BUILD_PLAN.md) records all seven milestones and distinguishes implemented foundations from remaining acceptance. [Architecture](ARCHITECTURE.md) describes the module boundaries. The current validation record belongs to the PR and CI run for the revision being reviewed; historical prototype test counts do not establish coverage of later features.

## Next acceptance gates

Run the CAD/UI checks, import all preset exports into SolidWorks, and exercise the built Windows artifact. Develop manufacturing outputs against the accepted blade revision and measured CAD dimensions. Retain existing numerical regression checks; broader numerical validation and CFD studies belong in the separate analysis tool.

