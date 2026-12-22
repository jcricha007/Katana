# Blade tooling and manufacturing review

## Individual skin layers and core

Open the [layered blade](../samples/layered-swept.katana), choose **Ply and core STEP study** (`layer-solids`) and set the drop length. Each internal ply boundary ramps to zero over this span. The stack follows paired upper and lower coordinates on a ruled blade with a finite trailing edge and no fillets. Each side receives its own STEP file. The core represents the remaining space and has zero mass if unassigned.

Read the manifest alongside layers.csv. The CSV uses gross area and nominal thickness. The manifest multiplies each reopened solid volume by cured density after drilling. The example gives 11.30 g with a 6 mm taper after adaptive integration of individual trimmed solids. This supersedes the earlier 11.59 g estimate. These values use illustrative materials. At thin sections the algorithm proportionally reduces the stack to reserve 15% of local depth for core. Inspect compressed sample counts before drawing conclusions. Summed volume must agree within 1% but cannot prove absence of local gaps, overlaps or drape problems.

**Normal thickness ply STEP study** (`layer-normal`) estimates upper and lower surface normals from the span and chord samples. Depth along the matched section direction increases by the reciprocal absolute projection onto the local normal, limited to twice the nominal thickness before edge thinning. It gives 11.42 g on the same blade. This first-order correction still uses the outer normal for buried plies.

In the layer editor enter a source and revision together. Optional in-plane constants are longitudinal E1, transverse E2 and shear G12 in GPa plus dimensionless major Poisson ratio. All four are required together if any is set. Values travel with the ply, CSV and STEP manifest. Changing the source or properties changes the material identity while leaving the outer geometry identity intact. No strength or load prediction is made.

### Inspecting the stack

- `material-balance.csv` groups nominal and measured volume and mass by material, density, source and revision. The adhesive total includes the measured closeouts. The nominal core is the volume left after subtracting nominal skins and film.
- `layer-limits.csv` appears when the stack compresses or a section normal needs a fallback. Each row identifies the span fraction and sample index from the trailing edge. The retained fraction applies to the combined depth. Fallback rows identify the ply and side.
- `layer-sections.csv` compares the reopened finished blade with the reopened layer bodies in setup millimeters. Each strip between adjacent station or taper planes gets one chordwise trace and three through-thickness traces. A line can encounter several material intervals, including either side of a bore. Missing, multiply covered and protruding lengths are reported separately. If a surface query returns an odd number of intersections, KATANA intersects the same line with the solid. The replacement intervals must be complete, ordered and agree with each original hit to 0.00001 mm. The rechecked column identifies those bodies. Inspect the worst traces even when total volumes agree.

A HOLD flags unresolved traces or a sampled discrepancy above 0.001 mm. This is a numerical review threshold. The 1% aggregate volume rejection still applies independently. These traces cannot establish full 3D coverage or drape feasibility.

## Nonplanar STEP study

**Continuous mold withdrawal study** (`mold-sweep`) adds separate root extension, raked cap allowance and requested axial clearance to the fitted study. Choose the allowances for the process under review. The example defaults are 0.02 mm root extension, 0.04 mm cap allowance, zero minimum axial gap and 0.07 mm chord relief. The reference blade stays unchanged.

Revision 3 retains the mesh algorithm introduced in revision 2. It reads the absolute OpenCASCADE triangulation directly from each STEP face. Shared trim edges use a 0.00045 mm deflection setting. On curved faces, the mesher compares each interior chord midpoint with the surface at the corresponding parameter midpoint. It bisects chords above 0.001 mm deviation, updating both incident triangles together. It refines triangles whose XY bounds reach the blade bounds plus 1 mm. Z withdrawal preserves that footprint. The collision check still uses the entire shell.

Inspect `mold.withdrawal_mesh` in the manifest for the blade and each half. It records starting and final triangle counts, the largest observed midpoint error and the final sampled error. Each edge must have two opposite uses. Missing faces, degenerate triangles, open seams, nonconvergence or more than 500,000 triangles per shell stop export. The midpoint check samples interior edges only. It gives no global error bound for trims or surfaces.

Use the fitted study with signed station twist within ±25 degrees. For a negative angle the projected nose can lie on the upper surface. A flat tip gets a translated end section for span clearance. The raked tip keeps its local allowance. For a mounted tail, **Continuous mold withdrawal study** starts with 0.045 mm total chord relief. An explicit relief overrides this starting value.

For each half, `first_pull_contact` records the earliest forward mesh obstruction, signed setup travel and both triangles. `closing_contact_mm` measures the first contact when closing from the seated position, up to the larger of 0.1 mm and the requested axial gap. A null value means the probe did not reach contact. The report keeps the requested gap and any `clearance_shortfall_mm` separate. A contact during the extra reverse probe alone does not trigger a HOLD.

The manifest records a continuous collision check on the tessellated STEP surfaces in local setup coordinates. A hierarchy of swept bounding boxes selects triangle pairs. Intersecting the travel intervals on separating axes tests every intermediate Z translation until the half fully clears the blade. Negative distances check the requested axial gap. The report includes the last contact interval, blade triangle and a STEP overlap check at its midpoint. Contact at the closed position alone is allowed with zero clearance. Sliding contact, mesh error and true interference can all flag a pair. A flag keeps the study on HOLD even when the STEP overlap at that one distance is zero. This test cannot certify continuous clearance on the exact CAD surfaces.

**Edge-fitted STEP mold study** (`mold-fit`) is an alternative for ruled, untrimmed blades with paired upper and lower samples, finite trailing edge, twist within ±25 degrees and flat or back-raked tips. Each rail follows the span coordinates of its own projected edge. The reference blade stays unchanged. The cavity master grows by the requested chord relief around 32% chord, gains 0.18% section height and receives extra spanwise room at the cap, up to four sevenths of chord relief. These are study assumptions. They require process-specific review.

The tool checks master containment, reopened half volumes, paired interference and signed pulls at 0.25, 1, 5, 25 and 100% of blade height. A 0.5% cavity volume limit still applies. Check the local distances and signed pulls in the manifest. Passing discrete samples leaves continuous withdrawal and process qualification open.

### Nominal cavity

Choose **Nonplanar STEP study** or use `mold-study` on a single blade. Set the parting offset along local Z. Two spline rails following the twist stations define a shared ruled flange. The blade is subtracted from drilled stock before splitting. The two STEP halves and nominal removable core are editable boundary solids without a feature history.

Check READ-ME-FIRST.txt. The swept starter is on **HOLD**. With the default offset, the upper half overlaps about 1.10 mm³ at 5% travel. Both halves reopen and match the cavity volume within 0.5%, which alone cannot establish release. The manifest records local bounds at four signed pulls per half. The CSV measures distances from selected blade edge midpoints to the nearest mold shell. These samples cannot bound the full surface error or rule out intermediate interference. This command is separate from all release packages.

Install with Python 3.12 and pip install ".[tooling]" or use the Windows launcher. CAD-only installs retain the earlier manufacturing command. Select one helicopter blade with grip hardware disabled. The project stays editable. Tool dimensions are independent of the design, shown in the current display units and captured in millimetres.

## Try the two routes

From a checkout with the tooling environment active:

~~~powershell
python -m katana_app sample --preset rc-heli-blade --output straight.katana
python -m katana_app release-mold straight.katana --output straight-review
python -m katana_app verify-release straight-review
python -m katana_app sample --preset curved-swept-blade --output swept.katana
python -m katana_app release swept.katana --output swept-review --allowance-mm 0.75
python -m katana_app verify-release swept-review
~~~

Use a fresh destination for each run. In the desktop, select the same operations under CAD & manufacturing or Export. The original manufacturing command still produces construction templates and rectangular stock only.

| Command | Purpose and checks |
| --- | --- |
| blank | Intersect three convex prisms using 24 support directions per view. Read back the finished solid, blank and raw stock. Check nesting by Boolean subtraction and minimum shell distance. The allowance is a minimum, with extra material across recesses and the bore. |
| mold | Split at blade-local Z=0. The two flanges use a three-hole pattern and removable nominal bore core. Check mating plane, overlap and pulls at 5%, 25%, 50% and 100% of blade height. The conventional blade passes. The swept example has an undercut and is rejected. Discrete samples cannot guarantee continuous release. |
| fixture | A base, sacrificial tabbed carrier and removable guide share two locating holes. The guide uses the root bore axis. Check collisions, carrier containment and the drilling path. Use the manifest carrier stock dimensions for this route. External clamps, dowels and fits require selection. |
| drawing | A3 PDF/SVG with plan, side and three physical sections. DXF section loops use millimetres at 1:1 with a separate layer for each cut. Sheet X translations are recorded in the manifest. The root cut intersects the through hole. Check the 100 mm bar after printing. |
| release | Combine blank, fixture, drawings, project snapshot, original construction profiles, hole table, inspection worksheet and BOM. |
| release-mold | Include the split mold and core as well. Any failed check stops the entire export. |
| verify-release | Recheck the manifest checksum, exact inventory, file sizes and hashes, project geometry and pose. Revision 2 covers setup, drawing, fixture and solid metadata. This detects accidental edits. Anyone able to replace both data and checksums can recompute them. |

Regenerate older review folders from the saved project for full coverage. For a revision 1 archive, `verify-release FOLDER --allow-legacy` checks the original file and project evidence and reports `manifest_verified: false`. This option never bypasses revision 2 checks.

The manifest setup stores the blade-local origin and unit basis in STEP coordinates. All tooling shares the finished pose. Construction profiles are untwisted, unlike the physical cuts. The sheet tolerance is an editable proposal. Copy the inspection worksheet elsewhere before entering measurements. Review materials, stock alternatives, tool access, mold process compensation, inspection criteria and safety before any shop release. No cutting paths are generated.

## Swept-blade mold diagnosis

At the default pose, the curved swept preset fails on the lower half at the first sampled translation, 5% of blade height. The measured setup Z displacement is -0.306 mm and the intersection volume is about 740 cubic millimeters. The intersection bounds extend from setup Y 20.224 to 318.860 mm. These are the limits of the combined interference regions, not proof of continuous contact between them. KATANA reports the first failed sample and discards the staged output. Use the machining review route for this example while the nonplanar split remains open.

## Nonplanar mold review

Use **Nonplanar mold meshes and bore core** for an isolated tool set or **Manufacturing review with nonplanar mold** for the complete package. The equivalent commands are `mold-conformal` and `release-conformal`. The latter includes the [material schedule](BLADE_DESIGN.md) when a blade has assigned materials. The registration dimensions, flange, backing thickness and fit use the same inputs as the planar route.

KATANA tessellates the reopened finished STEP. It projects the triangles onto the setup XY plane and computes lower and upper Z envelopes at shared mesh vertices. The two surfaces share connectivity and coincide outside the sampled footprint. Linear interpolation preserves their vertical ordering within every triangle. This construction supports separation of the mesh halves along setup Z after the core is removed. A projection can bridge an overhang in the actual blade.

Both binary STL meshes are in millimeters in the same captured pose as the finished blade and nominal STEP core. KATANA checks the four hole loops, triangle area, opposing edge pairs, orientation, volume and binary readback. It rejects a relative cavity-volume difference above 0.5% against the completed blade. This is an internal review threshold. It cannot bound local surface error. For the layered swept sample the unposed cavity measured about 26,991 cubic millimeters versus 27,074 for the blade.

Before machining or printing production tooling, inspect local normal deviations, trapped regions on the source solid, core extraction, guide fit, draft, shrinkage and ventilation. The mesh halves are faceted. Editable B-rep halves remain open. The planar STEP route is unchanged.

## Receiver and distribution checks

On Windows, open SolidWorks, finish sign-in, then run the following from the checkout in Windows PowerShell 5.1. The script uses an existing COM session and unique sample filenames. It checks one solid, runs the native body check and writes a separate STEP. The comparison checks the bore diameter, envelope drift up to 0.02 mm and relative volume drift up to 0.01%. These are exchange checks, not part tolerances.

~~~powershell
.\scripts\Check-SolidWorks.ps1 -Python .\.venv\Scripts\python.exe
~~~

The optional `-PrepareOnly` switch needs the Python tooling environment and skips SolidWorks interop. It compares each original file with itself and records prepared status. It cannot establish a receiver pass. Review any repair prompts independently. For distribution tests, use scripts/Check-Distribution.py with --tooling and either --python or --executable, plus --output pointing to a new folder. The Windows build runs this automatically. A local isolated environment does not establish clean-machine or signed-installer acceptance.

## Bonded blade study

Choose a ruled blade with no fillets. Assign a core, add skins and finish the stack with an adhesive on both sides from 0 to 1. Export **Bonded core and edge closeouts**. The last adhesive also fills the leading and trailing edge bands. Enter each band's width at the root in the active length unit. The cuts use the same section parameters down the blade.

The solver works in section planes. It solves for cumulative normal distances on section splines, falls back to bounded projection where the solve fails or turns back, and thins the stack at thin edges. Review normal, fallback and compressed sample counts in the manifest. These counts describe sampling before lofting and trimming. Inspect the separate STEP films, core and closeouts. Adhesive mass includes both edge bands. The CSV shows nominal coverage before edge trimming. Full 3D offsets, drape and bondline acceptance remain open.
