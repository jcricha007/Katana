# Finished split and withdrawal

Use the finished-surface split on a single helicopter blade. For a mounted rotor, select one local blade. The **Cavity allowance per side** edits the cutting master. The **Minimum axial separation** sets the acceptance test. Both default to zero. Raising the test value alone cannot create clearance.

For the supplied tail rotor or the two-blade sample with a C2 loft, 1 mm quintic shoulder and 0.15 mm root fillet, try 0.020 mm allowance and 0.010 mm separation. The same options are available as `--cavity-allowance-mm` and `--axial-gap-mm` on the mold-exact export. Leave the allowance at zero to check the nominal split.

The extra master expands the section in local X and Z, eases depth at the nose, extends the span and reduces the bore. This is a directional machining allowance. Local surface-normal distances vary with curvature and twist. The finished blade is unchanged. Review relieved-master.step and actual cavity excess separately from Boolean volume closure. Excess, missed volume, sampled surface deviations, motion and mesh resolution remain independent checks.

Open the study summary and inspect both opening pulls and reverse strokes. A positive requirement needs room to move back toward the blade, within the mesh resolution margin. A nominal contact can therefore remain on HOLD even with good mesh quality. The mesh checker measures distance to the local CAD surface, correcting for nonuniform spline parameters. It retains the 0.001 mm midpoint limit and triangle budget. These are sampled engineering checks. Verify the tool in receiving CAD before fabrication.
