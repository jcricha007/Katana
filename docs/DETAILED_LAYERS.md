# Detailed laminate studies

Select a helicopter blade or use one local blade from an assembly. Define the core and plies in the layup editor. Use a matched C1 or C2 loft for a trimmed shoulder, root fillet or a tapered partial skin. The same options are available through the desktop, package worker and CLI.

| Study | Geometry |
| --- | --- |
| Ply and core STEP | Depth along corresponding upper and lower sections |
| Normal thickness | Depth corrected by the sampled skin normal, capped at twice nominal depth |
| Bonded core and edge closeouts | Normal projection, full-span adhesive film on both sides and two adhesive edge bands |

A bonded stack needs a core and a final adhesive layer spanning both sides from root to tip. Place any partial or single-sided tape before the film. Each interior start and end needs room for the drop taper. Two ramps must fit inside a ply with two interior ends. Closeout widths are specified at the root and follow the corresponding section parameters through the blade.

## What to inspect

1. Compare the reopened core, skins, adhesive and closeouts to finished-blade.step. Each layer must be one valid solid. Interior points in the remaining core identify the material regions.
2. Check layer-sections.csv for missing material, overlap and material outside the blade. The detailed study includes cuts through the bore and on both sides of every drop and taper break. Unresolved lines or errors above 0.001 mm keep the package on HOLD. The separate 3D intersection check uses the reopened STEP bodies and a 0.00001 mm³ review threshold.
3. Inspect layer-limits.csv and material-balance.csv. A closed stack can still be too thin. The matched spline construction reserves 15% of the available depth at paired control poles. Pole compression is a control-net diagnostic. The retained fraction estimates local compression. Verify the minimum draped thickness independently. A compression or edge termination keeps the study on HOLD.

Plain ruled skins keep the section workflow, with the outside spline using the same chord-length interpolation as the blade. A trimmed ruled loft still uses the full-span section-depth workflow. Choose a matched smooth loft to combine those trims with partial, normal or bonded layers. Unpaired skins, disconnected bodies and ambiguous closeouts are rejected.

## Reproducible example

Start with the two-blade cyclic head and extract one blade. Use C2, a 1 mm quintic shoulder and a 0.15 mm root fillet. Assign a 0.08 mm full-span skin, a 0.04 mm tape from 25% to 70% span and a 0.05 mm full-span adhesive film. At 6 mm taper length and 0.8 mm edge width this creates nine material bodies. The test checks 205 section lines, STEP readback and independent volumes. The example retains an edge review hold.
