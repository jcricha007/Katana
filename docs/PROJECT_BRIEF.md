# Katana project brief

## Why Katana

Katana is a standalone parametric CAD workbench for civilian hobby rotor and propeller design. It starts in its own repository so its editor and geometry handoff can develop independently of SKYFALL and WHISPER. HELIX is the interaction reference, not a runtime dependency.

## What using it should feel like

1. Open an editable starter geometry rather than a blank canvas.
2. Change a dimension in the left panel and see the wireframe update on the right. Keep pan, orbit, zoom and Fit easy to reach.
3. Save the project and reopen it with the same parameters and units. The Katana project is the editable source of truth.
4. Export the same geometry as a watertight STEP solid. SolidWorks should open it as a solid body, not as a native parametric feature tree. A CFD preprocessor should accept it as geometry it can use to build a fluid domain. STEP is not a fluid mesh or solver case.

If an edit produces invalid geometry, keep the last valid preview and explain why export is blocked. The preview and the export must both represent the same accepted parameter set.

## Scope and sequence

- **First:** one main blade for a conventional civilian RC helicopter, using the Align HD320E (325 mm class) as the public reference. This is a single blade from a main-rotor assembly, not a one-bladed rotor system. It isolates the long-blade editing and STEP handoff before adding an assembly.
- **Second:** a five-inch-class FPV tri-blade, using the commercial Gemfan Hurricane 51433 as the reference. It exercises three linked blades joined to one hub. Amazon stock was not verified.
- **Later:** conventional props for smaller civilian fixed-wing models and additional multirotor families, including toroidal and four-blade concepts. These are roadmap ideas, not implemented geometry or acceptance commitments.

Both benchmarks are public-reference software fixtures, not exact replicas or flight-ready parts. Keep published dimensions separate from assumed geometry. Geometry checks establish export validity, not structural integrity, aerodynamic performance or fitness for flight. See [civilian benchmarks](CIVILIAN_BENCHMARKS.md) for case-specific acceptance and the [build plan](BUILD_PLAN.md) for the development sequence.

## What exists now

[Draft PR #1](https://github.com/jcricha007/Katana/pull/1) adds a standalone desktop prototype with a non-flight calibration block. Its dimensions drive the wireframe and validated STEP export. Four local Linux tests passed. OpenCASCADE reimported the exported block as one solid with six faces and the expected dimensions and volume. A separate Gmsh check produced an external-domain mesh with 2,141 volume elements. No CFD solve was run.

The Windows desktop controls, native SolidWorks import and WHISPER intake have not yet been verified. The [CAD-only milestone](CAD_FIRST.md) adds both synthetic civilian presets and a versioned project file through the command line. The desktop still opens the calibration block; preset viewing and project controls are not yet wired into it.

## Next acceptance gate

CAD comes first: wire both presets into the editor and display the same geometry used for STEP export. Keep formal acceptance checks and analysis for a later phase.
