# nTop and USD BRep geometry handoff

Katana can export one revision-linked CAD package for nTop construction workflows and the optional NVIDIA USD BRep converter. This implements a file interchange boundary: it does not start nTop, install NVIDIA tools, change Katana's geometry kernel or add an analysis capability.

The Python entry point is `export_cad_handoff_bundle(project, output, operating_point=None)`. The output must be a new folder. Its parent must already exist. The whole package is staged and published atomically after STEP and BREP readback succeed.

## Package contents and frames

| Output | Meaning |
| --- | --- |
| `project.katana` | Exact accepted project and captured operating point. |
| `geometry.step` | Full accepted assembly, including bores/hub/hardware and captured collective, checked by independent STEP reimport. |
| `geometry.brep` | Native OpenCASCADE BREP derived from that STEP, independently reimported and checked for closed bodies, per-body volume and bounds. Coordinates are mm; BREP does not carry a portable unit declaration. |
| `profiles-xy/NNN.csv` | One physical airfoil in XY, Z=0, per effective station; chord and thickness in mm. Before twist, sweep, dihedral, tip rake, collective and assembly placement. The leading edge lies near X=0. |
| `sections-local/NNN.csv` | Exact sampled local blade sections used by Katana's loft, including authored twist, airfoil blend and tip shape/rake; before collective, root offset, precone and azimuth. |
| `rails-local.csv` | Leading edge and separate upper/lower trailing-edge rails through those local sections. Separate trailing rails retain the finite trailing-edge seam. |
| `ntop/profiles-xy/NNN.csv`, `ntop/sections-local/NNN.csv` | Headerless XYZ point lists for nTop Import Points; numerically identical to the corresponding labeled engineering CSVs. |
| `ntop/rails/*.csv` | Three separate headerless XYZ point lists for the leading, upper trailing and lower trailing rails, in the local blade frame. |
| `sections-assembly.csv` | Sampled sections for each blade after collective and assembly transformations, applied once, in the same frame as the CAD. |
| `stations.csv` | Effective sampled span stations, including curve subdivisions, extra airfoil keyframes and tip stations. |
| `manifest.json` | File checksums, geometry and CAD-pose hashes, frame definitions, section indices, CAD evidence and explicit external acceptance status. |
| `convert_to_usd.py` | Standalone, opt-in NVIDIA converter wrapper; no Katana import required. |

CSV point rows omit a repeated closing point. The manifest records each section's closure: a finite trailing edge uses a line from last to first; a sharp profile wraps the lower spline back to its upper trailing-edge point. Both trailing rails coincide for a sharp profile or a legacy analytic ellipse. The seam decision matches the CAD kernel's endpoint tolerance. `profiles-xy` is an unposed construction profile; do not use it as an already positioned CAD section. A raked tip can make a 3D local section non-planar. CSVs represent loft inputs, not finished Boolean solids: bore cuts, hub unions and hardware are in STEP/BREP only. Section data is deterministic for the accepted geometry; complete-package hashes identify exact bytes, so STEP timestamp/header changes can change a package hash.

## nTop workflow

This handoff follows the point-list boundary in the starred [CSV Airfoil SDF example](https://github.com/nTopology/Utilities-community/tree/main/packages/jeffh1505/csv-airfoil-sdf). Import one `ntop/profiles-xy` CSV as a list of XYZ points, specify mm and use the origin for its root point. The nTop Import Points block requires headerless data; labeled CSVs outside `ntop/` are for engineering inspection. Use the physical profile as a starting section for an nTop construction; it already contains its local chord and thickness.

For rail-driven constructions, import `ntop/sections-local` and the three point lists under `ntop/rails` together in their common local frame. The starred [two-rail propeller studies](https://github.com/nTopology/Utilities-community/tree/main/packages/bradrothenberg/two-rail-propeller-studies) provide construction examples. Katana does not copy their native recipes or assert compatibility with their recorded custom nTop build. Compare reconstructed surfaces to the supplied STEP before accepting a new nTop model. A closed spline through sampled points can overshoot them; importing the CSV does not establish exact equivalence to Katana's upper/lower splines and trailing-edge seam.

## Optional NVIDIA USD BRep conversion

The verified upstream interface is [occt_to_usd](https://github.com/NVIDIA-Omniverse/usd-brep/tree/main/tools/occt_to_usd):

```text
occt_to_usd input.brep output.usda
```

It accepts `.brep`, not STEP. Upstream documents the converter as source-build-only, outside the release packages. It requires the built `omniSolid` schema plugin through `OMNISOLID_PLUGIN_PATH`. Merely installing the Python `usd-brep` wheel does not establish that this converter is present.

Use the bundle's wrapper with the converter you built and a Python environment containing OpenUSD `pxr`:

```powershell
python convert_to_usd.py --converter "C:\path\occt_to_usd.exe" --validator "C:\path\brep_geometry_validator.exe" --plugin-path "C:\path\schema\omniSolid\resources" --output "C:\output\blade.usda"
```

The wrapper refuses existing outputs, captures a private BREP copy checked against the manifest checksum, passes paths as subprocess arguments without a shell, requires successful output containing a `BrepArray`, and authors `metersPerUnit=0.001` with `upAxis=Z`. Later edits to the source bundle cannot change that captured conversion input. These metadata values follow [OpenUSD stage metrics](https://openusd.org/release/user_guides/schemas/usdGeom/overview.html); they declare the existing mm coordinates without rescaling them. It then requires NVIDIA's documented [geometry validator](https://github.com/NVIDIA-Omniverse/usd-brep/tree/main/tools/brep_geometry_validator) to pass at level 2 (`brep_geometry_validator file.usda --level 2`) with a clean, nonempty validation summary before publishing. The converter can pack multiple solids into one BRep, so its BRep count is not Katana's solid count. Missing tools, timeouts, failed conversion, stage-save failures or failed geometry checks leave no output. Mapped USD files are released before cleanup. This checks the converted geometry's validity; compare it to source CAD for dimensional fidelity. A generic USD renderer may not understand `BrepArray`.

## Evidence and limits

Automated tests cover actual STEP/BREP readback, section/rail coordinates, finite trailing-edge tolerance, headerless nTop lists, imperial display invariance, collective/assembly placement, immutable source projects, checksums, failure cleanup and concurrent no-clobber publication. The generated converter wrapper has command/metadata/failure contract tests using an explicitly mocked converter and `pxr`.

Live nTop Automate 6.5.3 testing loaded all five default `ntop/profiles-xy` files through the upstream airfoil notebook, using their exact exported bytes and verifying each checksum against the manifest. All five created profiles successfully; XY planes and mm input scaling were checked against native properties. The notebook's closed spline overshot the input point bounds, so this is import/profile-creation evidence, not proof of exact CAD reconstruction. Its `--template` path also rejects the exposed `list<point>` input; the notebook must consume the CSV through its Import Points block.

Live NVIDIA conversion remains untested: the converter, geometry validator and Python `pxr` runtime were not available in the checked local runtime paths. Every new exported manifest still records receiver acceptance as `not_run`, because export does not execute either receiver. Validation of each received design is still needed before using converted solids for manufacturing. No third-party source code or CAD assets are redistributed; links identify the documented interoperability sources.
