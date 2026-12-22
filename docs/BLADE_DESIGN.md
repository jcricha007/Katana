# Blade design in KATANA 0.6

Open [layered-swept.katana](../samples/layered-swept.katana) for a curved blade with three example skin entries and a core. Open [quad-hub.katana](../samples/quad-hub.katana) for a swept four-blade propeller with a boss, mounting pattern and root blends. Both projects use illustrative dimensions and materials.

## Inspect the design

Pan with the left mouse button and orbit with the right. The wheel zooms toward the pointer. Click a cube face to align the camera or right-click to see the opposite face. ISO restores the isometric view. **Fit** or **F** frames the model. Use **Focus** or **F11** to hide or restore the side panels in Blade design.

The **Wireframe** view follows the selected theme. **Surface** shows shaded faces and **Both** overlays the wireframe. The scale bar and optional grid follow the display units. XYZ dimensions measure the displayed vertices in the current assembly pose. Changing the camera leaves those dimensions unchanged.

The section preview draws bore outlines and simplified hardware. Use **Solid preview** to rebuild the CAD boundary with actual cuts, fillets and joins. Changing display modes only changes rendering. STEP export runs its own solid and readback checks.

## Shape and pitch

Open [three-loop.katana](../samples/three-loop.katana) or start from a plain propeller with no material assignments. In **Design → Shape and pitch controls**, select **Use closed loops**. Edit spacing between the two arm centerlines, the elliptical chord or the return arm twist offset. The editor previews changes as you type. Apply the draft to save those dimensions and the current hand. Turning loops off restores the conventional station geometry. Undo restores the previous loop settings.

The two elliptical arms follow station twist. The return offset blends through the bend. Each arm can have its own root chord, tip chord and thickness ratio. Zero return root uses the outbound root. Zero tip uses that arm's root. Zero thickness ratio follows the stations. Hub flare adds chord to each root and fades over the first quarter of the straight arm. A sampled cubic taper varies chord to the bend. The sections blend through the bend. The wider tip sets the bend clearance envelope.

For a two-blade starter in mm try 7 spacing, 3 and 3.4 root chords, 2 and 2.6 tip chords, thickness ratios 0.15 and 0.21 and 0.4 flare. Inspect the fused hub transitions in Solid preview. The flare uses ruled intervals. Exact surface continuity and continuous clearance require further checks.

Conventional profile, planform, sweep, tip and loft settings remain stored for switching back. Use a plain cylindrical hub. Bolt holes, bosses, root fillets and ply assignments are unsupported on loops.

**Bend reach** measures the radial distance from the end of the parallel arms to the farthest point on the bend centerline. Zero uses half the arm spacing for a circular path. With 7 mm spacing and 3 mm chord, try 4.25 mm for a longer elliptical bend. The bend starts farther inboard to maintain tip reach. Reduce chord or adjust reach if the inside arm would fold back on itself.

Use regular STEP export for the current loop design. Solid preview measures the fused CAD body. The STEP reader repeats the check on the reopened solid, verifies the bore and checks the closed shell. Each loop gets a centerline trace and 19 transverse sections in the Z = 0 plane. The reported minimum uses the 16 parallel-arm sections. The other three follow the narrowing bend, where the opening closes by design. Inspect `loop_openings` for individual radii and widths. These are samples, so a narrower point between cuts or off the mid-plane can go undetected. Hover analysis, layer scheduling and conventional section exchanges are disabled for these projects. The separate toroidal study command below can still explore other dimensions without editing the active project.

**Propeller hand** uses the original right-hand geometry as the reference. Left mirrors the fused propeller and its mounting pattern across the local YZ plane after collective and before azimuth. Set per-station pitch in root-to-tip order in the current display units. For a five-station twin in mm, try `12, 20, 35, 50, 60`. Leave constant pitch blank. Apply stores the resulting station angles and hand. Later span edits preserve angles. Mirrored STEP readback needs the tooling extra. OpenVSP export rejects mirrored blades.

**Toroidal propeller STEP study** (`toroidal`) creates a separate single-solid concept from a plain propeller hub. Start with the twin, tri or quad preset, 7 mm arm spacing and 3 mm section chord. Each pair of parallel arms connects around a circular or elliptical bend, with ruled elliptical sections driven by local twist, thickness ratio and collective. The original airfoils, taper, sweep, dihedral, tip and materials are excluded. The original project remains in the folder with a manifest containing the study dimensions. Reopening that project displays the source propeller. Inspect toroidal.step for the actual loop geometry. The manifest includes the same mid-plane measurements. No aerodynamic, structural or manufacturing qualification is implied.

For helicopter blades, including mounted main and tail rotors, use **Heli shoulder radius** for both external corners in plan view. Start at 1 mm on the curved starter. Keep the two inboard sections within ±20 degrees with straight or outward flaring sides. Use the CAD preview to inspect trims. The nominal cylindrical rounds use 0.0001 mm less center inset to avoid coincident tangencies. Exact tangency at the cutter intersections remains unverified. The root fillet control separately blends the bore rims. Ply-solid studies require both trims disabled.

In **Shape and pitch controls** choose the original circular cutter or a quintic shoulder. Quintic interprets the radius as a setback scale. Three collinear, equally spaced control points at each end give zero endpoint curvature on the nominal plan-view cutter. The Boolean uses a 0.0001 mm allowance to cross the blade boundary. Inspect the actual trimmed intersection in Solid preview and STEP. Exact curvature matching to the 3D skin remains unverified. Repeated blades are trimmed before placement and checked for interference. STEP readback compares each body's integrated volume and bounds.

On C1 and C2 blades the first strip is ruled to localize both cuts. The next strip matches the root strip's span derivative and, for C2, its zero spanwise second derivative. That junction takes precedence over tangent scale. The second interval must be at most four times the first. Adding the shoulder can therefore change the skin up to the third effective section. Check the bore and surrounding loft after changing the radius.

With rake set to zero, choose **smooth** for a finite tip with a quintic chord multiplier. Its first two derivatives vanish at both ends. The adjoining station slopes and the closing face can still introduce a break in the final surface.

Open **Blade & hub → Shape and pitch controls**. Change the draft and choose **Preview shape**. The preview always starts from the stations present when the window opened. **Apply to stations** commits all station changes as one undo step. The resulting stations remain independently editable.

| Control | Effect |
| --- | --- |
| Chord multiplier | Scales every section about its reference axis |
| Tip chord multiplier | Scales chord progressively from 1 at the first station to the entered factor at the tip |
| Thickness ratio multiplier | Scales each station's thickness-to-chord ratio |
| Added tip sweep and rise | Add chordwise and vertical offsets that grow linearly along the modeled span |
| Twist offset and washout | Add a common angle, then subtract the specified washout progressively toward the tip |
| Propeller pitch per revolution | A blank entry retains the local angles. An entered length sets each angle to atan2(pitch, 2πr), using hub radius as the minimum r. Offset and washout apply afterward |

The two-, three- and four-blade starting geometries share the propeller model. Edit blade count from 2 to 8. The upper boss grows from the +Z hub face. Set both boss dimensions to zero to remove it. The hole pattern starts on +Y and rotates about +Z with the hub. Specify 2 to 12 holes, circle diameter, hole diameter and phase. Set all four values to zero to remove the pattern. Holes must clear one another, the bore, boss and outer rim.

The section preview shows hole locations and boss outlines. Use **Solid preview** for cut geometry. The [loft guide](LOFT.md) describes root blending and the available surface controls.

## Mounted blades and clearances

Use **Blade design > Blade** to set the shoulder radius and bore rim fillet. Select **Shape and pitch** to change the shoulder profile. Apply the rotor assembly before measuring it. In **Hardware**, choose **Check fit in Solid preview**. Editing geometry or collective clears the previous readings.

Each row reports minimum separation on the posed source solids in the current display units. **To grip** measures the individual fork on the two-blade cyclic head. On integrated hubs it measures the whole hub and fork body, so the back of a slot may be closest. **To pin** measures one-sided separation to the matching retention pin. A centered pin with 0.10 mm diametral clearance typically reads 0.05 mm. Zero indicates contact within numerical precision. Interference blocks publication. This check covers one static pose and does not establish tolerances, travel, or load capacity.

**Export project STEP** retains the installed hardware. **Export one blade STEP** places one blade at the local root and retains collective, airfoil, loft and root trims. Assembly placement, other blades, hub, grips, pins and control linkage are excluded. From a rotor project, the desktop uses this same blade for single-blade manufacturing and tooling packages, preserving the material schedule. Individual tools still enforce their own geometry limits. The saved assembly and its undo history stay unchanged.

For the CLI, opt in explicitly with `--blade-only`. Without it, STEP keeps the complete project and tooling still requires a single blade. Full assembly STEP reports include per-blade measurements under `root_fit` in millimeters. These distances are measured before STEP transfer.

```powershell
python -m katana_app export samples/two-blade-cyclic-head.katana --blade-only --step main-blade.step
python -m katana_app export samples/eight-blade-tail-rotor.katana --step tail-assembly.step
```

## Material and layer workflow

1. Choose **Blade & hub → Materials and layers**. Enter a bulk material or core name and density in kg/m³. Leave both blank to estimate skins only.
2. Enter a cured ply grade, density, thickness in the display units, fiber angle in degrees from span, start and end radius fractions, and upper, lower or both skins. Select **Add ply**. The first entry lies on the outside. **Both** applies a separate copy to each skin.
3. Select a row to edit, move or remove it. Choose **Update selected** to commit edited fields to that row. **View ply in 3D** shows the selected outer-surface coverage. The two strip diagrams show relative thickness on each skin and span coverage. They are schematic.
4. Choose **Update estimate** after changing bulk material. Review the per-blade and repeated mass totals. **Export CSV** saves the current draft schedule. **Apply stack** commits the stack and bulk material to the project. Save the project to persist it.

Supply your own traceable material properties. The example densities are synthetic inputs. A material-only change updates the material and manufacturing package identities while preserving the exterior geometry identity.

### Estimation limits

The editor clips triangulated outer skin strips at each ply boundary. It multiplies gross area by cured thickness and density. It checks combined thickness against interpolated maximum section thickness at stations and ply drops. This screen cannot establish fit at thin edges. Angles record orientation for the schedule. No stiffness, strength or failure analysis is performed.

The editor estimates fill from integrated section areas less skin volume. A single-blade manufacturing review uses finished STEP volume less estimated skin volume. The two estimates can differ due to the bore, loft, fillets and tip cuts. The skin estimate excludes trimming, overlaps, flanges, adhesive and waste. Propeller totals represent repeated modeled blades and exclude the hub and root fusion corrections. A model with no entered material contributes no estimated mass.

The regular CAD shape remains the blade exterior. See the [tooling guide](TOOLING.md) for individual core and ply STEP studies, normal thickness correction, sourced elastic constants and material volume checks. Edge closeouts, overlaps and drape still need verification.

## Reproduce the example

Use a Python environment with the tooling extra. Choose unused destination folders.

```powershell
python -m katana_app materials samples/layered-swept.katana
python -m katana_app release-conformal samples/layered-swept.katana --output swept-review
python -m katana_app verify-release swept-review
python -m katana_app export samples/quad-hub.katana --step quad-hub.step
python -m katana_app export samples/three-loop.katana --step three-loop.step
python -m katana_app layer-normal samples/layered-swept.katana --output normal-study
python -m katana_app mold-fit samples/layered-swept.katana --output fitted-study
```

Schema 25 adds the loop bend reach. Schema 24 added tail rotors. Schema 23 introduced the three-servo cyclic head. Older builds may reject shoulder rounds with hardware. Earlier projects preserve existing loop dimensions, circular shoulders and skin assignments. Missing arm profiles inherit the original section settings. Default exterior geometry hashes remain unchanged. Keep an older-format copy if you need to return to a previous installation.
