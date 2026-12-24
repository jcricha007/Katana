# Finished split and withdrawal

Use the finished-surface split on a single helicopter blade. For a mounted rotor, select one local blade. The **Cavity allowance per side** edits the cutting master. The **Minimum axial separation** sets the acceptance test. Both default to zero. Raising the test value alone cannot create clearance.

For the supplied tail rotor or the two-blade sample with a C2 loft, 1 mm quintic shoulder and 0.15 mm root fillet, try 0.020 mm allowance and 0.010 mm separation. The same options are available as `--cavity-allowance-mm` and `--axial-gap-mm` on the mold-exact export. Leave the allowance at zero to check the nominal split.

The extra master expands the section in local X and Z, eases depth at the nose, extends the span and reduces the bore. This is a directional machining allowance. Local surface-normal distances vary with curvature and twist. The finished blade is unchanged. Review relieved-master.step and actual cavity excess separately from Boolean volume closure. Excess, missed volume, sampled surface deviations, motion and mesh resolution remain independent checks.

Open the study summary and inspect both opening pulls and reverse strokes. A positive requirement needs room to move back toward the blade, within the mesh resolution margin. A nominal contact can therefore remain on HOLD even with good mesh quality. The mesh checker measures distance to the local CAD surface, correcting for nonuniform spline parameters. It retains the 0.001 mm midpoint limit and triangle budget. These are sampled engineering checks. Verify the tool in receiving CAD before fabrication.

## Machining variation and returned STEP

The finished split offers **Diametral core guide clearance**. A positive value opens both guide holes while leaving the core and blade at the requested bore size. It requires a relieved cutting master. Zero preserves the original nominal geometry and package identity. Check the resulting flash path separately.

1. Create a finished split from a local blade. For the tail example try 0.020 mm cavity allowance per side, 0.010 mm minimum axial separation and 0.020 mm diametral core guide clearance. These values are test inputs.
2. Retain the original folder. Import the lower half, upper half and core into the receiving CAD application and export the three solids again in the same frame. Put `study-lower.step`, `study-upper.step` and `study-core.step` in a second folder.
3. Select **View → Check returned mold**. Choose both folders, enter the allowed machining variation per face from process data and set the dimensional exchange tolerance. Save the report to a new JSON file. The active blade document is unchanged.

For the same example from the command line use

```
python -m katana_app mold-exact samples/tail-rotor.katana --blade-only --output original --cavity-allowance-mm 0.020 --axial-gap-mm 0.010 --core-fit-mm 0.020
python -m katana_app verify-mold original returned --surface-mm 0.002 --exchange-mm 0.001 --output inspection.json
```

The verifier checks source hashes, setup, pose and options, then compares each returned part with both CadQuery and Gmsh. It measures volume, bounds, centroid, three guide axes and the core axis in each half. Radial margin subtracts the measured offset and twice the per-face variation. The requested reverse stroke grows by the same two deviations. Review closed and reverse STEP intersections, cavity probes and sampled opening margins including mesh resolution.

The example is a sensitivity study. At 0.002 mm per face the returned tail guides had 0.006 mm radial core margin. At 0.007 mm per face the core and the withdrawal checks were held. The original zero-clearance core also remains held. A changed file alone cannot establish the receiving application or shop capability. Both readers use Open CASCADE. Record actual receiver, tool geometry, machine limits, guide position tolerances and flash control before manufacturing. An unchanged file or original HOLD keeps the result on HOLD. CLI exit codes are 0 for review, 2 for a held report and 1 for input or processing errors.
