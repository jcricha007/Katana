# Detailed laminate studies

Select a helicopter blade or use one local blade from an assembly. Define the core and plies in the layup editor. Use a matched C1 or C2 loft for a trimmed shoulder, root fillet or a tapered partial skin. The same options are available through the desktop, package worker and CLI.

| Study | Geometry |
| --- | --- |
| Ply and core STEP | Depth along corresponding upper and lower sections |
| Normal thickness | Depth corrected by the sampled skin normal, capped at twice nominal depth |
| Bonded core and edge closeouts | Normal projection, full-span adhesive film on both sides and two adhesive edge bands |
| Bonded stack with full-depth edge fill | Plies and core end inboard of both thin edges. The final adhesive fills both bands through the blade depth. |

A bonded stack needs a core and a final adhesive layer spanning both sides from root to tip. Place any partial or single-sided tape before the film. Each interior start and end needs room for the drop taper. Two ramps must fit inside a ply with two interior ends. Closeout widths are specified at the root and follow the corresponding section parameters through the blade.

## What to inspect

1. Compare the reopened core, skins, adhesive and closeouts to finished-blade.step. Each layer must be one valid solid. Interior points in the remaining core identify the material regions.
2. Check layer-sections.csv for missing material, overlap and material outside the blade. The detailed study includes cuts through the bore and on both sides of every drop and taper break. Unresolved lines or errors above 0.001 mm keep the package on HOLD. The separate 3D intersection check uses the reopened STEP bodies and a 0.00001 mm³ review threshold.
3. Inspect layer-limits.csv and material-balance.csv. A closed stack can still be too thin. The matched spline construction reserves 15% of the available depth at paired control poles. Pole compression is a control-net diagnostic. The retained fraction estimates local compression. Verify the minimum draped thickness independently. A compression or edge termination keeps the study on HOLD.

Plain ruled skins keep the section workflow, with the outside spline using the same chord-length interpolation as the blade. A trimmed ruled loft still uses the full-span section-depth workflow. Choose a matched smooth loft to combine those trims with partial, normal or bonded layers. Unpaired skins, disconnected bodies and ambiguous closeouts are rejected.

## Reproducible example

Start with the two-blade cyclic head and extract one blade. Use C2, a 1 mm quintic shoulder and a 0.15 mm root fillet. Assign a 0.08 mm full-span skin, a 0.04 mm tape from 25% to 70% span and a 0.05 mm full-span adhesive film. At 6 mm taper length and 0.8 mm edge width this creates nine material bodies. The test checks 205 section lines, STEP readback and independent volumes. The example retains an edge review hold.

## Full-depth edge fill

Use this alternate design when the available depth near a thin edge cannot fit the selected plies. The original layer studies keep their diagnostics. Choose **Bonded stack with full-depth edge fill** in the desktop or run either command from a checkout with the CAD dependencies installed. Choose a fresh output folder for each run.

```powershell
python -m katana_app layer-edge samples/layup/edge-fill-swept.katana --output swept-study
python -m katana_app layer-edge samples/layup/edge-fill-tapered.katana --output tapered-study --drop-length-mm 6 --closeout-mm 0.8
```

The minimum root width starts at 0.8 mm per edge. The study uses a common band across the span. It moves the cuts inward to exclude compression and offset fallback locations, including the affected cubic basis support on matched skins. It rejects insufficient chord and a cut reaching the root bore allowance. The remaining skins, film and core share the new trim. The finished exterior stays fixed. The example assumes the adhesive can also serve as bulk fill. Verify the material and the mass penalty before adopting this design.

| Example | Root leading / trailing fill (mm) | Chord retained | Fill mass (g) | Total STEP mass (g) | Retained ply checks | Section checks |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Swept ruled](../samples/layup/edge-fill-swept.katana) | 0.872 / 3.820 | 70.7% | 4.054 | 13.393 | 804 | 152 and 86 refined |
| [Partial taper C2](../samples/layup/edge-fill-tapered.katana) | 0.872 / 1.528 | 85.0% | 1.672 | 6.807 | 114 | 205 |

Inspect these outputs together.

- `edge-fill.csv` gives nominal widths at design stations. `edge-replaced.csv` preserves the original compression and projection fallback samples outside the retained stack. The swept and C2 examples replace 441 and 293 compression locations respectively.
- `ply-depth.csv` records the actual line and scheduled ramp thickness for every active side near both trims and mid-chord between successive stations and ramp breaks. The line follows the local upper-to-lower section pair. Shortfalls over 0.001 mm, unresolved intersections and unmeasured plies keep the study on HOLD.
- `layer-sections.csv` checks the full envelope independently. A finished edge termination is intentional only where reopened fill accounts for the entire corresponding section line. Unexplained material loss remains visible in `layer-limits.csv`.
- The trimmed C2 case also checks all nine reopened solids in their saved STEP frame. Each subtraction must remove the expected material volume. Separate checks bound missing, overlapping and excess volume. All three were zero in the partial taper example.

Both examples returned **Study only**. Section depth can exceed actual normal thickness on a sloping surface. Evaluate fiber drape, load transfer at the abrupt chordwise ends, cured resin thickness, shrinkage and the physical edge detail separately.

## Drape, ply ends and a lighter edge

Start with either edge-fill sample under `samples/layup`. In the layup editor enter a spacing in millimeters and select **Stagger partial skins**. Start points and end points are handled separately on each side. Conflicting partial skin boundaries move inward. The film and existing full-length skins stay in place. Inspect the draft before Apply. The change is a single undo step.

Use the encapsulated trailing insert export or run

```
python -m katana_app layer-insert samples/layup/edge-fill-tapered.katana --output tapered-review --drop-length-mm 6 --closeout-mm 0.8 --insert-cover-mm 0.05
```

The last adhesive supplies the closeout. A 29-section insert uses the lighter fill material from 12% to 82% span. The exporter tests the jacket, closed volumes, STEP shell distance, 27 interior sections and the stack ledger. A failed fit cannot silently fall back to an unprotected edge. Review `trailing-insert.step` and `insert-sections.csv` alongside the original edge study. The supplied swept and C2 examples saved 0.785 g and 0.142 g per blade against their all-resin closeouts. Their measured cover was 0.09481 mm and 0.06848 mm.

The `fiber-map.csv` rows describe warp direction, length ratios and signed shear by skin, ply and cell. The map uses span and skin arc measured from a middle trace on a flat blank, transported onto the sampled outside skin without slip. Inspect the largest distortion in the desktop study. For partial plies `ply-ends.csv` lists the tip coordinate, full-depth coordinate, taper ratio and nearest other termination on that side. Confirm forming limits, compaction, reinforcement direction after forming, wet-out and adhesive compatibility with material and process data.
