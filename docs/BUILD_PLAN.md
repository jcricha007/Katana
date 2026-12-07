# Katana build plan

## First milestone: edit, preview, export
- Run a standalone HELIX-style desktop: dimensions on the left, 3D wireframe on the right, left-drag pan, right-drag orbit, wheel zoom.
- Use a rectangular CAD calibration block, not a flight component. Keep the preview and export tied to the same validated dimensions in millimeters.
- Write a STEP solid using Gmsh/OpenCASCADE. Reimport it into a fresh model and verify one volume, six boundary faces, matching dimensions and volume before publishing.
- On Windows, open the exported STEP in SolidWorks and confirm one solid body and the expected dimensions. STEP is an exchange solid, not a native editable feature tree.
- Separately admit the fixture into a CFD preprocessor and verify that it can form an external fluid domain. The solid STEP is input geometry, not a fluid mesh or a solver case.

## Next milestones
1. Add a versioned project format and save/reopen the exact parameter set. Add acceptance checks for invalid values, changed dimensions and repeated exports.
2. Scope a clearly civilian example and build one preset fully before adding other design families. Keep the model and export checks independent of the viewer.
3. Validate each new geometry type separately. Do not assume that successfully displaying a wireframe proves that its CAD solid is closed or meshable.

This prototype does not generate flight hardware, evaluate aerodynamic performance, or provide any manufacturing or flight qualification.
