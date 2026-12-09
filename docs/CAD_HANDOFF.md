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
| `sections-assembly.csv` | Sampled sections for each blade after collective and assembly transformations, applied once, in the same frame as the CAD. |
| `stations.csv` | Effective sampled span stations, including curve subdivisions, extra airfoil keyframes and tip stations. |
| `manifest.json` | File checksums, geometry and CAD-pose hashes, frame definitions, section indices, CAD evidence and explicit external acceptance status. |
| `convert_to_usd.py` | Standalone, opt-in NVIDIA converter wrapper; no Katana import required. |

CSV point rows omit a repeated closing point. Close each profile from its last point to its first. `profiles-xy` is an unposed construction profile; do not use it as an already positioned CAD section. A raked tip can make a 3D local section non-planar. CSVs represent loft inputs, not finished Boolean solids: bore cuts, hub unions and hardware are in STEP/BREP only. Section data is deterministic for the accepted geometry; complete-package hashes identify exact bytes, so STEP timestamp/header changes can change a package hash.

## nTop workflow

This handoff follows the point-list boundary in the starred [CSV Airfoil SDF example](https://github.com/nTopology/Utilities-community/tree/main/packages/jeffh1505/csv-airfoil-sdf). Import one `profiles-xy` CSV as a list of XYZ points, specify mm and use the origin for its root point. Use the physical profile as a starting section for an nTop construction; it already contains its local chord and thickness.

For rail-driven constructions, import `sections-local` and `rails-local` together in their common local frame. The starred [two-rail propeller studies](https://github.com/nTopology/Utilities-community/tree/main/packages/bradrothenberg/two-rail-propeller-studies) provide construction examples. Katana does not copy their native recipes or assert compatibility with their recorded custom nTop build. Compare reconstructed surfaces to the supplied STEP before accepting a new nTop model. A spline fit through sampled points may differ between points from Katana's ruled loft.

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

The wrapper refuses existing outputs, verifies the input BREP checksum, passes paths as subprocess arguments without a shell, requires successful output containing a `BrepArray`, and authors `metersPerUnit=0.001` with `upAxis=Z`. These metadata values follow [OpenUSD stage metrics](https://openusd.org/release/user_guides/schemas/usdGeom/overview.html); they declare the existing mm coordinates without rescaling them. It then requires NVIDIA's documented [geometry validator](https://github.com/NVIDIA-Omniverse/usd-brep/tree/main/tools/brep_geometry_validator) to pass at level 2 (`brep_geometry_validator file.usda --level 2`) before publishing. Missing tools, failed conversion, stage-save failures or failed geometry checks leave no output. This checks the converted geometry's validity; compare it to source CAD for dimensional fidelity. A generic USD renderer may not understand `BrepArray`.

## Evidence and limits

Automated tests cover actual STEP/BREP readback, section/rail coordinates, imperial display invariance, collective/assembly placement, immutable source projects, checksums, failure cleanup and no-clobber publication. The generated converter wrapper has command/metadata/failure contract tests using an explicitly mocked converter and `pxr`.

nTop reconstruction and live NVIDIA conversion were not run for this implementation. Every exported manifest records both as `not_run`. Receiver validation is still needed before using converted solids for manufacturing. No third-party source code or CAD assets are redistributed; links identify the documented interoperability sources.
