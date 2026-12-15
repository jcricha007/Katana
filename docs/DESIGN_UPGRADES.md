# Blade design upgrades

Current application: 0.4. Native project schema: 10; CFD handoff/result schema: 3. Earlier project schemas migrate on open.

## Planform and tip

Open **Stations > Edit planform and tip**. Leading/trailing-edge X coordinates update the same chord and quarter-chord sweep values used by the ordinary station editor. Positive X runs from leading to trailing edge. These are untwisted construction coordinates; the 3D top view also reflects section twist and thickness. Lengths follow the project display units.

Linear mode preserves explicit kinks. Smooth mode uses shape-preserving cubic laws for chord, thickness ratio, twist, sweep and height, sampled at 2–8 subdivisions per station interval. CAD remains a ruled loft through those samples; this is not a curvature-continuous surface guarantee. Increase sampling and compare exported geometry when convergence matters.

Tip rake shears the outermost control interval into an angled termination. The longest tip edge remains at the specified span. The model rejects rake that folds back through the preceding station. Positive rake shortens the leading-edge side; negative rake shortens the trailing-edge side. Legacy analytic ellipse models must first receive a coordinate airfoil to enable rake.

Drafts validate before acceptance and become one undo step. Planform controls were introduced in schema 4; schemas 1–3 migrate without changing their default geometry or historical geometry hash. Smooth chord/twist samples also feed hover BEMT. BEMT still ignores sweep, height and tip rake; the result warnings identify these limitations.

Validation: numeric edge conversions, monotonic interpolation bounds, radial ordering, native Tk editing in inches, undo and invalid-input retention, and swept/raked STEP closure/volume readback.

## Spanwise airfoils and camber

Open **Blade > Spanwise airfoils and camber**. Assign embedded Selig DAT profiles or generated parametric profiles at up to 16 increasing r/R keyframes. The assigned profiles blend linearly between keyframes and clamp outside them. Keyframe radii are inserted into the shared loft station list so a profile change is never skipped between control stations.

The blend resamples each surface at the same 41 cosine-spaced X coordinates. Imported surfaces must be monotonic in X, reach x/c=0 and 1, and have a finite trailing edge. Unsupported profiles are rejected before CAD; existing global-airfoil imports retain their previous behavior. Section t/c scales upper/lower separation while preserving camber. The parametric generator exposes maximum camber, camber location and reference trailing-edge thickness; it uses a vertical thickness construction, not a certified NACA or measured airfoil.

Spanwise profiles were introduced in schema 5 and are embedded in current projects. Existing projects with no keyframes retain their original geometry hash. Airfoil names do not alter geometry identity. The CAD preview and STEP use identical sections. Without an assigned polar CSV, BEMT uses assumed linear lift/drag and warns that CAD airfoil shape is not aerodynamic data. Static polar assignment is documented below.

Validation includes keyframe insertion, consistent topology, independent camber/thickness behavior, winding invariance, save/reopen and undo, and smooth/raked/blended STEP round-trip checks.

## Helicopter blade assemblies and axes

The Blade tab now supports 1–8 helicopter blades, assembly root offset, precone, rotor azimuth and a section twist-axis chord fraction. The untwisted quarter-chord sweep datum stays fixed when changing the twist axis; a station rotates about its selected local chord fraction. This is a section construction axis, not a modeled mechanical feathering joint.

Placement order is section twist, precone about local +X at the blade root, radial root-offset translation, then azimuth and equal blade spacing about +Z. For helicopter blades, span remains the local blade span; root offset adds to the rotor's radial envelope. Precone is positive toward +Z. Root bores move with each blade. Root offset and precone are currently restricted to helicopter geometry; fused propellers support azimuth and section twist-axis changes.

Helicopter STEP files contain one closed solid per blade, with optional hub/fork/pin bodies described below. Assembly mates are not exported. Fused propeller STEP files still contain one solid including the hub. Native overlap checks reject intersecting helicopter blades. Export independently reimports the STEP and verifies every body's closure, volume and bounds, as well as the aggregate values. The solid preview uses the same placements.

Assembly controls were introduced in schema 6 with unchanged default geometry hashes. Current CFD handoff verifies body count and collective pose; older CFD bundles/results must be re-exported/revalidated and are not silently relabeled. Multi-body CFD reception and meshing still need downstream acceptance. Helicopter assemblies remain CAD-only for BEMT until blade-root and rotor-radius mapping is implemented. Operating collective is now captured automatically in the exported pose.

Open `samples/swept-tip-rotor.katana` for a two-blade study combining curved sweep, an angled tip, blended camber and precone. It is a generic editable example, not a dimensionally reconstructed or aerodynamically validated version of the reference image.

Validation includes axis invariants, placement order, native desktop controls in inches, three-body STEP readback and volume conservation, collision rejection, and a two-body CFD handoff with a synthetic result used only to test matching.

## Remaining design roadmap

The design/manufacturing scope in [BUILD_PLAN.md](BUILD_PLAN.md) supersedes earlier analysis expansion plans. Existing analysis features remain supported at their present scope.

- Bearing/joint detail, cyclic pitch and mechanical feathering mechanisms.
- Independent per-transition continuity beyond the global [loft controls](LOFT.md).
- Exact curvature-continuous tip surfaces, bolt patterns, threads and fillets.
- Downstream CAD/CFD acceptance across the collective and hardware envelope.
- Nonplanar mold splits, continuous removal checks and shop validation of the [0.5 tooling](TOOLING.md).

The **Curved swept blade** starting preset reuses the swept-tip study's seven stations, smooth interpolation and blended sections as one blade without precone/root-offset/azimuth placement. Its CLI ID is `curved-swept-blade`; its geometry family remains `rc-heli-blade`, so existing files and CAD behavior need no schema migration. Choose it from **Starting geometry** or open `samples/curved-swept-blade.katana`.

## Embedded image overlays

In the planform editor, choose **Calibrated image reference**. Import PNG/JPEG/WebP, set the full-image physical width, span/chord center, screen-counterclockwise rotation and opacity. Lengths follow mm/in display units. Apply the reference to the draft, then apply the planform draft to the project. Images are embedded as bounded PNGs with metadata removed; the source file is no longer needed. Overlay changes support undo/save/recovery and do not change CAD geometry hashes. References are only in the untwisted 2D planform editor, not exported CAD. Schema 7 migrates older projects.

## Rounded and custom tip terminations

The planform editor supports flat/raked, rounded and custom terminations. Rounded tips use an elliptic chord taper over the specified tip length and finish with a finite closing section; they are sampled ruled lofts, not exact hemispherical or G2 caps. The last control station defines the cap-base section, and the outer control interval compresses to leave room for the cap while keeping the specified blade span. Closing chord must remain at least 0.1 mm. Rounded/custom caps require zero rake.

Custom CSV header: `fraction,chord_scale,sweep_mm`. Use 2–32 increasing rows, beginning `0,1,0` and ending at fraction 1. Sweep is always mm; chord scales must remain positive. Custom offsets are relative to the cap-base mid-chord. Curves, 3D previews, BEMT chord laws and STEP use the same generated sections. Schema 8 migrates older projects. Native tests export and independently reimport rounded and custom tip solids.

## Hub, fork grips and retention pins

**Blade > Hub and grip hardware** adds an integrated hub/fork frame plus one headed retention pin per helicopter blade. Set shaft bore, fork width/gap, plate thickness, pin end margin and diametral clearance. Existing hub radius/thickness, root offset and blade bore parameters define the shared interfaces. Pins are unthreaded concept solids; bearings, nuts, threads, tolerances beyond entered clearance, materials and structural ratings are not supplied.

For N blades the assembly contains 2N+1 checked solids. Hub/forks are fused, blades and pins remain separate. The fast preview shows primitive hardware intent; native solid preview and STEP perform booleans and reject positive-volume component interference. Surface contact is allowed. CAD readback checks every body, and CFD handoff records the same expected count. Schema 9 migrates older projects with hardware disabled.

## Collective pose in previews and exports

Operating collective now rotates each blade rigidly around the straight local radial axis through its root construction-axis point. This preserves authored station twist, sweep and section geometry. Collective is applied before precone, root offset and azimuth. Grip forks and pins follow their blade; the hub remains on the shaft. Propeller blades rotate before hub fusion. Unsupported/interfering hardware poses fail native CAD validation.

The live preview, solid worker, STEP CLI and CFD bundle capture the same operating collective. STEP evidence includes `collective_deg` and `cad_pose_hash`; RPM/density changes do not alter the CAD pose hash. Late solid-preview results are rejected if collective changed. CFD handoff/result schema 3 accepts nonzero collective and validates pose evidence against the saved project and operating point. Earlier CFD contracts require re-export/revalidation. Collective is no longer copied into station twist to export. Native tests cover pitched single blades, five-body hardware, pitched fused props, CFD identity and stale-preview rejection.

## Aerodynamic polar integration

**Analysis > Aerodynamic polar data** imports a complete span/Re/Mach/angle grid of Cl/Cd. Coefficients drive the bounded hover inflow solve. The data, source checksum, fluid properties and range policy are saved in the project. Re/Mach queries outside the table are rejected unless boundary clamping is explicitly enabled; angle extrapolation is always rejected. Geometry edits invalidate assignments, and data edits mark earlier BEMT results stale. See [POLAR_DATA.md](POLAR_DATA.md) for the exact CSV contract, equations, numerical verification and operating limits.
