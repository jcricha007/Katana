# KATANA 0.7 workbench

This build follows the design and tooling checks in [#49](https://github.com/jcricha007/Katana/pull/49). Use the desktop launcher from this checkout. **About** and `python -m katana_app doctor` identify version 0.7.0 and project schema 26. The desktop preserves older originals by requiring Save As when upgrading. Keep the earlier worktrees for projects that still need an older build.

## Inspect the model

Choose **View → Inspect components and sections**. The first request builds a solid preview in a cancellable worker. This can take tens of seconds on a full cyclic head. Generated preview replies have their own 96 MiB ceiling. Input projects retain their 16 MiB limit. Dense models use reduced geometry while rotating and the full tessellation when stopped. Checks and export always use the CAD bodies.

Choose one or more rows, then **Isolate**, **Hide** or **Show all**. A plane cut displays the intersection with the visible triangles. The inspector reports size and volume for the selected components. Two selected boxes also give a lower bound on separation. Use Hardware for actual grip and pin fit. A pose edit invalidates prior fit readings. Reopen the inspector to export the new pose.

**Export selected STEP and manifest** uses the selected rows, including any hidden ones. **Export → Named STEP assembly** includes all parts. Part IDs follow roles and station numbers. The exporter matches measured geometry to source roles, then reopens the named STEP to check IDs, closed shells, volumes and bounds. It fails on ambiguous associations.

| File | Contents |
| --- | --- |
| `rotor.step` | Named solids already in millimetres in the rotor shaft frame |
| `components.csv` | IDs, names, groups, centroids, volumes and pose revision |
| `manifest.json` | Included and omitted IDs, placement, units, shaft axis, mounting reference, hand, pose, bounds and checksums |

The nominal mounting reference is the lower face of the hub envelope. A design without a hub has a reference plane only. Rotor rotation sense remains unspecified on helicopter projects. Part coordinates already include placement, so each part-to-shaft transformation is the identity. Do not apply the collective, azimuth or precone a second time. Receiving-CAD verification remains open.

## Edit the blade or propeller

For C1 and C2 blades, the root and tip multipliers control the local chordwise and height derivatives. A trimmed root keeps a ruled shoulder strip and matches its derivative into the smooth skin. In this case the root multiplier acts on the next free knot and needs at least four sections.

The source and independent STEP reports cover the first blade in local coordinates. They sample root strip, bore rim, shoulder trim, root and tip caps, and span edges where present. Review the worst tangent change, normal curvature change, local coordinates and unresolved count. Sharp caps have intentional breaks. A low sampled value cannot establish continuity everywhere.

For a closed propeller use **Shape and pitch controls**. The airfoil option is an analytic rounded section with chordwise thickness bias. It has no associated polar. The construction CSV follows the outbound arm, bend and return arm before hand mirroring or azimuth placement. The passage check tests a central rectangular volume through the full axial depth from 0.001 mm beyond the hub to 0.001 mm before the bend. The width is the smaller of one quarter of arm spacing and half the smallest sampled straight-arm opening. This is a verified lower bound for that corridor. The [bend inspection](#checking-a-loop-bend) continues from the straight passage into the closure.

## Read the tooling results

Select the design package and export to a new directory. **View → Review latest mold or layer study** reopens the latest result. **View → Open study folder** also reads previously saved packages. Keep each manifest and its files together.

| Local check | Result and interpretation (initial layer results precede the follow-up below) |
| --- | --- |
| Tail blade, 0.045 mm chord relief, zero requested axial gap | Both halves cleared the triangle sweep and ten sampled STEP pulls. |
| Same blade, 0.010 mm requested axial gap | HOLD. Lower and upper reverse contacts were approximately 0.00083 and 0.00065 mm. The contact distances approach the mesh resolution. |
| Swept blade, unrelieved | HOLD. The upper half produced 1.103 mm³ overlap in a sampled pull. |
| C2 cyclic blade, 1 mm quintic shoulder, 0.15 mm bore fillet | The reopened blade and halves meet the 0.001 mm mesh limit. The nominal split remains on HOLD. With 0.020 mm per side, both halves clear a 0.010 mm reverse stroke. See [finished mold setup](FINISHED_MOLD.md). |
| Layered swept blade, normal thickness | The lowest retained depth was 5.80% at the tip. Of 398 compression samples, the worst is selected first. A 0.00582 mm gap remained after a separate solid intersection. HOLD. |
| Detailed C2 blade with a 0.08 mm full-span layer on each side | Both skins and the core reopened. The three-dimensional check found zero missing, excess and overlapping volume. All 141 local lines resolved. HOLD. A thin edge retained only 29.30% of the combined requested depth. |

The layer chart shows where thickness is lost. Select a row to see its span, profile location and local measurements. The profile is sampled from the saved design. The table uses reopened solids. The additional lines around bores and drops are in `layer-refined.csv`. A disagreement above 0.001 mm triggers a separate solid intersection on the same line. The CSV preserves the original measurement and the recheck.

**[Detailed layer follow-up](DETAILED_LAYERS.md)** — The swept skin now uses chord-length interpolation on exposed faces. The earlier 0.00582 mm gap is below the 0.001 mm review limit on repeat checks. Edge compression still triggers HOLD. Matched C1 and C2 skins support tapered partial plies, projected normal depth and bonded closeouts. Trimmed ruled blades retain the full-span local Z partition. The independent STEP intersections can take several minutes. The desktop allows 20 minutes for detailed stacks. During full-depth edge-fill verification the status bar counts completed removal, overlap and excess checks. Each new count renews the 20-minute inactivity limit. A stalled check still times out. Cancel remains available throughout.

Open either [edge-fill sample](../samples/layup) and select **Bonded stack with full-depth edge fill**. Use **View → Open study folder** to inspect the result. The chart shows the nominal edge bands in gold. Select a depth row to compare its scheduled and measured values. Compare fill mass and retained chord before considering this change in the layup. The earlier bonded command still tests the full-width skin.

## Check linkage motion

Choose **View → Linkage motion** with the two-blade cyclic head or a mounted tail slider. Enter three servo angles in degrees or one signed slider displacement in millimetres. The optional rod angle limit is measured from vertical. Use **Sweep +/- travel** to evaluate neutral, half and full command in both directions at 12 azimuths. Select a row to see the rod centerlines and the nearest pair. Save JSON to retain the inputs, endpoints, closure error and flagged samples.

The solver uses a zero-collective reference. Each horn tip rotates around its blade axis and the rods retain their neutral lengths. The study bounds pitch to ±45 degrees and plate tilt to 30 degrees. These are numerical study limits. The quick gap covers rod shafts and mast. **Check moving solids** adds the reopened assembly, including joints, guides, housings, grips and blades. Select a pair to view the contact witness. See [moving assembly checks](MOVING_ASSEMBLY.md) for CLI examples and assumptions. The saved project stays unchanged.

For an A/B comparison, open a copy of a tail or cyclic rotor and select **Hardware → Use articulated travel hardware**, apply, then run **Check moving solids**. The [three travel examples](../samples/travel) are already configured. Old files retain their original hardware. The separate tail grips increase the exported part count by one per blade. Detaching the control assembly clears the option.

## Command examples

Run these from the checkout with the tooling environment active. Choose unused output paths. The separate report file remains machine-readable even when the native STEP writer prints transfer logs.

```powershell
python -m katana_app export samples/two-blade-cyclic-head.katana --step head.step --report head.json
python -m katana_app assembly samples/two-blade-cyclic-head.katana --output grip --part blade-grip-1 --part retention-pin-1
python -m katana_app motion samples/two-blade-cyclic-head.katana --inputs 5 -5 3 --rod-limit 12 --output cyclic.json
python -m katana_app motion samples/tail-rotor.katana --inputs 1 --steps 24 --output tail.json
python -m katana_app mold-sweep samples/tail-rotor.katana --blade-only --relief-mm 0.045 --axial-gap-mm 0.010 --output tail-study
python -m katana_app layer-normal samples/layered-swept.katana --output layered-study
```

## Checking a loop bend

Run **Solid preview** or export a loop STEP to see the full-depth straight passage, narrowest sampled bend opening, loop number, radius and verified bend passage. The toroidal study package also includes `bend-clearance.csv` and the per-loop measurements under `loop_openings` in `manifest.json`. All saved dimensions use millimeters. The display follows the project's unit setting.

1. Each reopened loop is aligned to its local radial axis. A longitudinal plane through the shaft and the window measures where material first closes the centerline at any axial depth. A separate obstruction before the closing wall fails the check.
2. Transverse planes cut the solid at 0%, 25%, 50%, 75%, 90%, 95% and 99% of the distance from bend entry to that closure. Each cut projects material through the entire axial depth. The opening is the distance between the nearest left and right obstructions. The centered width is twice the smaller side clearance. An offset arm can reduce the centered width while leaving the total opening unchanged.
3. A stepped solid spans the entire axial depth and overlaps the straight passage by 0.001 mm. Each segment uses 80% of the smaller centered opening at its ends, capped by the straight passage width. A Boolean intersection checks for material anywhere inside the proposed passage, including between planes. In the CSV, each noninitial row includes the segment ending at that station.

The smallest measured opening is a sample. The verified width is a conservative geometric bound through the tested region. The final 1% runs into the intentional closure. Allow for fabrication tolerances separately.
