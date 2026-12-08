# CFD handoff and matched load comparison

Katana exports a versioned geometry handoff for an external CFD workflow. It
does not create a fluid domain, mesh, rotating-zone setup, solver configuration,
or solved flow field. WHISPER can receive `geometry.step` through its ordinary
STEP intake; this is not an automatic WHISPER solver integration.

## Export

Choose a **new** output folder. Export stages every artifact and publishes the
completed folder only after CAD STEP readback has passed. Existing folders are
never replaced. The bundle contains:

| File | Purpose |
| --- | --- |
| `geometry.step` | Checked solid CAD, in millimeters |
| `project.katana` | Exact project and operating-point snapshot |
| `manifest.json` | Source version, geometry identity, operating conditions, units, coordinate/load conventions, STEP byte hash, CAD check report |
| `cfd-result-template.json` | Empty result form, explicitly unconverged |
| `README.txt` | Receiving-workflow instructions |

The source frame is +Y along the first blade, +X chordwise, and +Z along the
shaft. Positive rotation follows the right-hand rule about +Z. Positive thrust
is the fluid force on the rotor in +Z. Positive reported shaft torque equals
the negative of the fluid's moment on the rotor about +Z. This distinction
prevents comparing a negative resisting fluid moment directly with positive
shaft power.

The CAD currently encodes station twist, while the hover model also adds an
operating collective. To avoid exporting a different orientation from the
analyzed rotor, CFD handoff **requires collective = 0**. Apply the desired
collective to all CAD station twist values and reset the operating collective
before exporting and rerunning BEMT. Unapplied collective is refused rather
than silently omitted from geometry.

## External solve and import

1. Import the STEP into the chosen CFD preprocessor. Confirm millimeter scale;
   convert to solver SI lengths when required.
2. Configure and record the fluid domain, rotation, boundary conditions,
   turbulence model, mesh, and operating conditions from the manifest.
3. Run the solver and evaluate residuals, stabilized loads, and mesh sensitivity.
4. Copy `cfd-result-template.json` to `cfd-result.json` **in the same folder**.
   Supply the actual solver name/version, finite thrust and signed shaft torque,
   and convergence status. Optionally supply shaft power; if absent/null,
   Katana derives it from `P = Q*Omega`. A supplied power must satisfy this
   identity within the documented import tolerance (1e-5 relative, 1e-8 W
   absolute). Leave the identity, units, and load-convention fields unchanged.
5. Import `cfd-result.json` into the matching active Katana project.

Import verifies the sibling manifest, saved project, and actual STEP SHA-256;
it then checks the result's geometry, operating point, units, frame, and
handoff hashes. A changed geometry, changed operating value, modified STEP,
missing manifest, nonfinite load, or unconverged result is refused. Numeric
representation differences such as `3000` and `3000.0` do not change identity;
different values do. The template is not accepted as a solved result.

Hashes establish consistency and change detection, not an authenticated
signature. Solver convergence is reported by the external solver/user;
Katana does not independently certify it. Imported evidence is a historical
record, and later project edits make it stale.

## Comparison

Only accepted, converged BEMT and imported CFD records with identical geometry
and operating conditions can be compared. The comparison reports both raw
loads, the signed difference `CFD - BEMT`, and
`100 * (CFD - BEMT) / abs(BEMT)` in percent. A zero BEMT baseline produces no
percentage rather than division by zero. It compares thrust, shaft torque,
and shaft power; it does not claim experimental accuracy or mesh independence.

The automated CFD exchange tests use mocked STEP generation and explicitly
synthetic scalar loads to exercise the file and identity contracts. They are
not evidence of a flow solve, native WHISPER intake, or CFD validation.

## Assembly handoff revision

Handoff/result schema 2 supports separate helicopter blade solids and a generalized assembly coordinate frame. The CAD evidence records expected body count and per-body bounds/volume. Helicopter hub/grips are not included. Earlier CFD result contracts require re-export and revalidation; existing result records remain stored but are not accepted under the new contract. SolidWorks/WHISPER multi-body import and meshing remain downstream acceptance tasks.

## Collective handoff revision

Schema 3 exports the captured collective pose directly. CAD validation records collective and a pose hash, and import verifies those against the saved project/operating point. Prior zero-collective-only restrictions are superseded. Re-export earlier schema 1/2 bundles under this contract before importing new CFD results.
