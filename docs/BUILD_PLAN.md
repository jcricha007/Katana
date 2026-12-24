# KATANA build plan

## December 22, 2026 review

KATANA owns editable blade and rotor geometry, CAD exchange and manufacturing studies. Keep hover analysis, polar data and CFD handoff working. Structural sizing, dynamics and new solvers stay outside this phase. Native SolidWorks acceptance remains deferred.

### Baseline and review order

| Revision | Delivered or under review | Acceptance boundary |
| --- | --- | --- |
| Main through [#44](https://github.com/jcricha007/Katana/pull/44) and [#45](https://github.com/jcricha007/Katana/pull/45) | Adaptive mold triangulation, embedded assembly tabs and monochrome wireframe | The relieved swept starter cleared the mesh sweep and ten sampled pulls at 0 and 8 degrees collective. The separate unrelieved study remains on HOLD. |
| [#46](https://github.com/jcricha007/Katana/pull/46) on main | Faster navigation, Hardware tab and [two-blade cyclic head](SWASHPLATE.md) with three servos | Open. Schema 23. The head and paired assembly passed 40- and 48-body STEP readback. The links represent individual static poses. |
| [#47](https://github.com/jcricha007/Katana/pull/47) on #46 | [Tail rotor](TAIL_ROTOR.md) with two to eight blades and direct station inputs | Open. Schema 24. Review the two- and eight-blade examples, change the blade count and confirm the slider follows it. |
| Mounted blade work on #47 | [Root clearances and isolated blade exports](BLADE_DESIGN.md#mounted-blades-and-clearances) | Keep the live assembly intact. Compare each finished blade to its grip and retention pin. Keep solid interference and STEP checks independent. |

At review time main was at 13d0042. The two open branches were 8d8161b and 4a23662. Review in dependency order. After each merge, verify the next base and diff before retargeting. Keep the original projects for older builds. Schema 24 is unchanged here, but older builds reject shoulder rounds on mounted blades.

### Four development priorities

| Priority | Working now | Next acceptance test |
| --- | --- | --- |
| 1. Nonplanar molds | [Withdrawal studies](TOOLING.md) preserve shared trims and check a continuous triangle sweep. Blade-only tooling can use an assembled project's blade. | Compare straight, swept and tail profiles at several collective angles. Record local undershoot, clearance and the first contact. Keep true undercuts on HOLD. Extend fitted splits to blends and smooth lofts only after bounding local error. |
| 2. Materials and layers | Ordered skins, adhesive, trimmed core and edge closeouts retain the stack on blade extraction. Ply solids require unfilleted ruled blades. | Compare physical volume and mass by material. Measure overlap and gaps independently at drops and closeouts. Report where normal offsets fall back or thin edges compress. |
| 3. Root and loft fidelity | Check both shoulder styles with installed grips. Show CAD gaps by blade in the Hardware tab. | Sweep root twist, taper, setback and bore fillets. Inspect actual surface tangents and curvature near shoulders and tip caps. Check additional poses and validate the hub interfaces separately from linkage travel. |
| 4. Parametric propellers | Independent loop arm chord, thickness, taper and flare, mirrored hands and direct station controls | Measure minimum opening along the entire loop for both hands and two to four blades. Then add non-elliptical profiles and a smooth transition to the hub. |

### Mounted blade verification

- Reopen [hardware-rotor.katana](../samples/hardware-rotor.katana), [two-blade-cyclic-head.katana](../samples/two-blade-cyclic-head.katana) and [eight-blade-tail-rotor.katana](../samples/eight-blade-tail-rotor.katana). Change one root dimension at a time. Check the counts, pose, fit table and blade-only result.
- The circular shoulder test used 1 mm setback, C2 and a 0.15 mm bore blend on the five-body hardware rotor. The two-blade tail used a 0.5 mm quintic shoulder, C1 and a 0.08 mm bore blend. The eight-blade tail used 0.5 mm circular shoulders and a ruled loft. All three passed STEP readback.
- A 1 mm quintic shoulder with a C2 loft and a 0.15 mm bore fillet exposed an invalid lower fillet face after STEP transfer. Moving the circular bore seam to the span side kept the bore dimensions intact. The isolated blade and the full 48-body cyclic head passed readback after this change.
- Test touching, overlapping and enclosed solids. Reject an interfering assembly before publication, retain the prior file, and suppress measurements for an obsolete pose.

### Release gates

Check cutter access, draft, vents, shrinkage, stock, registration and process allowances with measured data and a fixture trial. Repeat the installed-package checks on a clean Windows machine, including graphics, model recovery and signing. Neither a mesh result nor a static fit report qualifies a part for manufacture or flight.

## Earlier development evidence

The entries below describe the named revisions. Use the table above for current priorities.

### 0.6 development status

PRs #21–35 merged in order. The resulting [main revision](https://github.com/jcricha007/Katana/commit/e80af94714bd8d18ce449d7832bb01eb8b07535b) had no file changes relative to the locally tested #35 head. The audit checked the dependency chain, per-file additions and deletions against local history, review threads, packaging, release checks and CAD limitations. The 246 local tests and 39 installed-package commands passed on that baseline. Native SolidWorks acceptance remains deferred.

### Merged through #43 and follow-up checks

PRs #36–43 merged at [7fdc901](https://github.com/jcricha007/Katana/commit/7fdc901c4608c083bd9b20caa777af26947ad649). The Windows baseline passed 255 regression tests, four legacy tests and 41 installed-package commands. Native SolidWorks acceptance remains deferred.

| Priority | Increment | Evidence and open checks |
| --- | --- | --- |
| 1 · [Mold withdrawal](https://github.com/jcricha007/Katana/pull/40) | Continuous triangle sweep, root and cap allowances, axial separation | Adaptive refinement cleared the swept starter at 0.001 and 0.0005 mm interior midpoint targets. The separate unrelieved split still has a measured undercut. Exact continuous CAD clearance and process validation remain open. |
| 2 · [Bonded stack](https://github.com/jcricha007/Katana/pull/41) | Section-normal solver, separate adhesive films and two edge closeouts | Windows prototype produced 12 STEP bodies including the reference. Recheck the published version for gaps, thin-edge fallback and adhesive mass. |
| 3 · [Blade shoulders](https://github.com/jcricha007/Katana/pull/42) | Quintic plan-view option, repeated detached blades and per-body volume checks | Test both shoulder profiles in posed assemblies. Measure actual curvature where trims meet the blade skin. |
| 4 · Variable loop arms | Separate root and tip chords, thickness ratios and a sampled hub flare | Check inch editing, old projects and STEP windows on two-, three- and four-loop designs. Measure clearance and hub joins before accepting the shape. |

### Earlier review stack through #39

| Area | Evidence | Remaining limit |
| --- | --- | --- |
| [Fitted mold](https://github.com/jcricha007/Katana/pull/36) | Swept starter with 0.07 mm chord relief passed ten discrete pulls. Cavity volume grew 0.4193%. Largest of 39 sampled gaps was 0.04251 mm | Nominal study stays on hold. Continuous release and full cavity accuracy remain open |
| [Lamina properties](https://github.com/jcricha007/Katana/pull/37) | Revisioned material source and four in-plane constants. Adaptive integration corrected the layered example to 11.30 g. Outer normal correction gave 11.42 g | Projection is bounded near sharp edges. No physical validation of material data or drape |
| [Twisted shoulders](https://github.com/jcricha007/Katana/pull/38) | Straight and swept starter roots at 6 degrees with 1 mm shoulders passed ruled, C1 and C2 STEP tests | Single blades only. Inspect the ruled root strip and the adjacent transition |
| Live loops | [Three-loop example](../samples/three-loop.katana), saved spacing, chord, return twist, hand, draft preview and regular STEP | Constant elliptical chord, semicircular bend and plain hub. No loop performance predictions |

See the [design guide](BLADE_DESIGN.md) for controls and the [tooling guide](TOOLING.md) for assumptions. Schema 21 adds adhesive roles, shoulder styles and arm profiles with defaults for earlier designs.

### Merged baseline through #35

| Area | Delivered for review | Local evidence |
| --- | --- | --- |
| [Nonplanar split](https://github.com/jcricha007/Katana/pull/32) | Editable STEP halves, adjustable parting height, through core, local probe CSV and signed pull tests | Swept default at zero collective passed 39 surface samples and volume comparison. **HOLD** for overlap of 1.10 mm³ on the upper half at 5% travel |
| [Ply solids](https://github.com/jcricha007/Katana/pull/33) | Shared section interfaces, selectable drop length, bore trimming and an independent core | Six skin solids plus core on the layered example. Total volume discrepancy 0.202%. Computed mass 11.59 g versus 11.95 g nominal |
| [Root and tip](https://github.com/jcricha007/Katana/pull/34) | Independent external shoulder radius and quintic closing chord | Both starter blades reopened with closed shells at 0.25, 0.5, 1, 1.5 and 2 mm radii. The straight blade also passed at 2 mm with a smooth tip |
| Propeller authoring on `codex/katana-prop-authoring` | Hand selection, per-station pitch, separate toroidal STEP study | Twin, tri and quad starters reopened as mirrored solids and as loop concepts. Checked bore, closed shells and each loop opening |

The [distribution check](../scripts/Check-Distribution.py) exercises the three new export commands from an installed package with `--tooling`. It verifies file hashes and size, checks that the swept mold stays on hold and counts the layer solids. Regression tests additionally exercise station pitch in inches, handedness, invalid dimensions and STEP window checks. That baseline used schema 16. Older projects reopen with zero shoulder round and the original hand.

### Foundation before the four follow-ups

| Priority | Implemented locally | Evidence and limits |
| --- | --- | --- |
| Nonplanar tooling | Two closed, registered STL halves projected from finished STEP, removable STEP core and verified review folder | Default swept cavity volume differs by 0.31%. VTK found one connected region and zero open or non-manifold edges on each half at 8° collective. Local deviation and physical release remain open |
| Material and layer model | Bulk or core density, ordered skins, ply drops, angle, side, cured thickness, 3D surface coverage, mass estimates, CSV and BOM | The three-layer [sample](../samples/layered-swept.katana) passed 20-file verification. Skin thickness is screened at maximum section height. Individual ply solids and mechanical properties remain open |
| CAD quality | Root-bore rim blends on helicopter blades, root-to-hub fillets on propellers, C1/C2 authored-station tangent scale and independent blend checks | The 0.15 mm cases reopened with valid shells on two smooth helicopter geometries and three ruled propellers. Other radii and loft combinations can fail |
| Design controls | Live draft of chord, taper, thickness, sweep, rise, twist, washout and geometric pitch with one-step undo | Geometric pitch sets station angles. No aerodynamic performance claims |
| Propellers | Two- and four-blade starters alongside the tri-blade, upper boss and bolt pattern | [Quad example](../samples/quad-hub.katana) exercises the boss, bore, four mounting holes and root blends |

**Deferred by request.** Native SolidWorks acceptance and multi-body receiver automation are parked. Maintain local CAD readback, dimensional comparisons and automated desktop tests.

## Audit of December 17, 2026

KATANA owns blade and rotor geometry, CAD exchange, manufacturing preparation and geometric checks. Maintain the existing hover BEMT, polar data and CFD handoff. Keep new solvers, structural sizing and optimization outside this application.

**Development baseline.** GitHub main was at [#20](https://github.com/jcricha007/Katana/pull/20) (`c67ff0c`). The table distinguishes the ten open changes from what ships on main. All 38 changed files in the local stack matched the GitHub blob IDs at [#30](https://github.com/jcricha007/Katana/pull/30) (`649e5cd`). Local history uses different commit IDs. Windows, Python 3.12.10, Gmsh 4.15.2 and CadQuery 2.8.0 passed 224 discovered tests with Tk and CAD enabled plus four legacy tests before this iteration.

| Scope | Working behavior at baseline | Audit findings before this iteration |
| --- | --- | --- |
| Main through #20 | Editable blades and props, hardware, posed STEP, 1:1 profiles, reference inspection, OpenVSP and nTop exchange | Native receiver acceptance and physical templates still need review |
| #21–22 | Planform handles and bounded C1/C2 lofts with legacy ruled mode | Cap continuity, local transitions and root fillets need parameter sweeps |
| #23–25 | Clearance-checked blank, stock, planar mold, removable core and registered drill fixture | Swept preset fails the planar pull test. Four sampled translations cannot prove continuous release |
| #26–27 | A3 drawings, DXF sections and 16 or 19 review files | A changed setup origin, guide diameter or solid record each passed verification in a reproduced test |
| #28 | Windows packaging, distribution checks and receiver scripts | Preparation loads SolidWorks interop unnecessarily. No live SolidWorks session during audit. The regular CAD test install omits the tooling extra |
| #29–30 | Custom rings and a static linked head with a 17-body component and 27-body rotor | Lower eyes have no mounts. The stationary pickup has no guide. Preserve the existing examples |

## Earlier 0.5 development results

- [x] **Review package integrity.** Revision 2 covers the complete manifest and keeps the individual file checks. Tests reject modified setup, fixture, drawing and solid records. Older archives require explicit limited verification. See [tooling](TOOLING.md).
- [x] **Receiver preparation.** All three presets passed preparation without COM. The receiver and tooling readers now reject extra STEP roots. A prepared file still needs native acceptance.
- [x] **Stationary head interfaces.** The [guided example](../samples/guided-three-blade-head.katana) adds an adjustable base, lower control mounts and anti-rotation guide. The original linked head remains available. All eight sample projects reopened. Independent STEP inspection found 18 component solids and 28 rotor solids. The default guide and lower socket gaps measured 0.25 mm and 0.13 mm respectively. These are static model dimensions.
- [x] **Mold diagnosis.** The swept example interferes with the lower half at the first 5% pull. The [diagnostic](TOOLING.md#swept-blade-mold-diagnosis) identifies side, displacement, overlap and span. Failure leaves no output folder.
- [x] **Installed distribution.** The Windows wheel and standalone Windows executable each passed 31 checks including desktop startup, guided STEP inspection, straight mold and swept machining packages, and invalid assembly refusal. The workflow now requests the tooling extra. GitHub Actions was not run.

## Local acceptance

For 0.6, the application code at `c0625e4` passed 237 tests with native CAD and Tk enabled plus four legacy checks. The installed wheel and standalone Windows executable each passed 35 distribution commands, including the full 20-file nonplanar review, material query and filleted quad export. All ten sample projects reopened. The two-, three- and four-blade propellers each exported one valid solid after changing pitch, chord, taper, thickness, sweep, rise and washout together. The packaging warnings listed below also appeared in 0.6. No GitHub Actions or native SolidWorks tests ran.

The earlier 0.5 development run passed 231 discovered tests and four legacy tests. Keep Tk and native CAD enabled so a skipped integration cannot count as acceptance.

The Windows packages used the application code at local commit `5c8dbb0`. PyInstaller warned about collection of `OCP.TopoDS.TopoDS`, `scipy.special._cdflib` and Numba's `tbb12.dll` dependency. The exercised workflows passed on this machine. Keep these warnings on the clean-device checklist.

Install `.[tooling]` in a Python 3.12 environment with Tk. From the repository root run these checks in PowerShell.

```powershell
$env:KATANA_REQUIRE_CAD = "1"
$env:KATANA_UI_TESTS = "1"
python -m unittest discover -s tests -v
python -m unittest test_katana -v
```

Check [lofts](LOFT.md), [swashplates](SWASHPLATE.md), [tooling](TOOLING.md) and [exchange](INTEGRATION_ACCEPTANCE.md) for the individual workflows. A passing geometric check does not qualify a design for fabrication or flight.

## Data rules

- A `.katana` project is the editable source of truth. STEP, previews, analysis outputs, and CFD bundles are derived artifacts.
- Geometry is canonical in millimeters; numerical analysis receives SI quantities through an explicit conversion boundary.
- Unit changes affect presentation. Geometry edits change the geometry fingerprint and make earlier results visibly stale.
- A background result is accepted only for its matching project state. Cancellation or failure must preserve the last accepted model and saved files.
- The fast section preview shares inputs with the solid generator; it is not a substitute for solid validation or a proof that Boolean operations succeeded.
- Imported analysis and CFD results must identify their geometry and operating conditions. A filename alone is not sufficient provenance.

## Scope of the first examples

The first example is a single conventional hobby helicopter main blade. The second repeats a blade around a hub to form a three-blade FPV propeller. Public commercial dimensions establish approximate classes; section definitions and editable features are modeled assumptions. See [civilian benchmarks](CIVILIAN_BENCHMARKS.md).

Additional blade families and toroidal geometry may follow representative CAD acceptance. Manufacturing tools are a core priority. Structural sizing and automated aerodynamic optimization are outside Katana's development scope.


## Follow-on design PRs

See [DESIGN_UPGRADES.md](DESIGN_UPGRADES.md) for implemented planform controls, validation evidence and the remaining fidelity roadmap.

## Design-fidelity PR set (0.4)

| PR | Implemented increment | Remaining acceptance |
| --- | --- | --- |
| #6 | Embedded calibrated image overlays with unit-aware alignment and undo | Reference scale/proportion review on actual drawings |
| #7 | Rounded/custom sampled tip terminations | Broader cap parameter sweeps; exact curvature-continuous surfaces |
| #8 | Parametric hub/fork/pin bodies and interference checks | Bearings/threads, material records and manufacturing details; structural sizing stays external |
| #9 | Collective pose in preview, STEP and CFD with pose identity | Downstream SolidWorks/CFD acceptance across the pitch envelope |
| #10 | Static polar grids in hover BEMT, bounded interpolation, provenance and stale-data rejection | Maintenance only; measured campaigns and new operating regimes stay external |
