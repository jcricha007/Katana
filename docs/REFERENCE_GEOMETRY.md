# External rotor reference geometry

Katana can inspect a user-supplied STL or STEP reference and compare its axis-aligned envelope with the current posed project. This is a read-only design check; it neither replaces the editable blade nor converts a triangle mesh into a manufacturing solid.

The first reference catalog points to six STL files in [FLOW Lab's Schenk 2020 rotor geometry repository](https://github.com/byuflowlab/schenk2020-rotor-geometries): APC 10x7 CW/CCW, APC 9x4.5E CCW, DJI 9443 CW and Ning DJI CW/CCW. The repository describes digitized geometry used in Austin Schenk's master's thesis, with CAD created in NX. Katana bundles only the source names and links. It does not download or redistribute those models, infer their units or infer their handedness from geometry. The repository's Parasolid `.x_t` asset is not supported by this inspector.

## Python API

On the desktop choose **Export > Inspect reference geometry** or the matching button on the **CAD & manufacturing** page. STL units must be selected explicitly; the dialog has no default. Inspection runs in a cancellable worker and opens a read-only report with a **Save JSON** action. If blade geometry or collective changes during the job, repeat inspection for the current design. Saved reports include the captured source-byte and design hashes; an open report remains a snapshot.

```powershell
python -m katana_app reference rotor.stl --units mm --project blade.katana --output rotor-report.json
python -m katana_app reference rotor.step --project blade.katana
```

The CLI requires `--units` for STL. Omit `--project` for standalone inspection, or `--output` to print JSON only. Saving requires a new report filename. The source file is read and hashed when inspection runs; no source asset is modified.

```python
from katana_app.reference_geometry import inspect_reference_geometry

report = inspect_reference_geometry(
    "reference.stl", units="in", project=document.project,
    operating_point=document.operating_point,
)
```

STL input units must be selected as `mm`, `in` or `m`; the API default is `mm`. STL carries no authoritative length unit. All reported lengths and areas are converted to millimetres and square millimetres. Source hashes identify the original bytes, independently of the selected units. ASCII and binary STL are supported, including binary headers that begin with `solid`. ASCII files must contain one complete `solid` block with exactly three vertices per facet.

STEP uses its embedded units, read through Gmsh/OpenCASCADE with a millimetre target. Leave `units="mm"` for STEP; a different override is rejected to avoid double scaling. Files must explicitly assign a length unit, using SI or conversion-based units such as inches; an implicit kernel default is not accepted. Inspection measures all imported entities, reports solid and face counts, and checks every volume solid for positive volume and paired boundary edges. The volume is the sum of individual imported solids, with no overlap subtraction or fusion. Surface-only STEP remains inspectable but is explicitly identified as having no volume solids.

The report includes source name, SHA-256, byte count, measured bounds and extents. STL additionally reports triangle and unique-vertex counts, triangle surface area, boundary/nonmanifold edges, inconsistent edge winding, duplicate facets and degenerate facets. Exact coordinate matching is used; nearby vertices are not silently welded. A facet with area at most `1e-12 mm²` is classified as degenerate. No self-intersection or vertex-link manifold test is performed. Paired STL edges therefore do not establish a valid watertight solid, and STL volume is not reported.

When a project is supplied, comparison records the geometry hash, CAD pose hash and collective pitch. It uses the current sampled preview, including blade count, root offset, precone, azimuth and collective. The reported deltas are **reference minus project**. Both models are assumed to share the same axes and origin. The report performs no registration, scaling beyond the selected STL units, translation, rotation or mirroring. Similar bounding boxes do not imply similar airfoils, surface shape or manufacturing fit; preview bounds also remain approximate relative to the final BRep.

## Input and execution limits

The inspector caps input at 64 MiB, STL at 300,000 triangles and ASCII lines at 512 bytes. STEP is capped at two million `#` references, six million tokens, 64 nesting levels, 1 MiB per lexical item, 200,000 imported entities and 512 solids. Converted coordinates must be finite and within ±100,000,000 mm. These limits are inspection budgets, not manufacturing-size or solver limits. No source files or project state are changed.

Before CAD import, STEP checks validate header/data record syntax, balanced parameter lists, unique entity definitions and defined references. Files with external-reference, anchor or signature sections are outside the supported subset. These checks prevent the CAD reader from silently accepting common syntax errors or missing units; they are not a complete EXPRESS-schema validation or a guarantee that every source feature was translated. Rejected inputs produce no accepted report.

STEP inspection uses a private snapshot of the exact hashed bytes, the shared CAD lock and a fresh Gmsh session. Existing initialized kernel sessions are refused and preserved. The desktop should execute this API in a cancellable worker: byte/entity budgets cannot impose a wall-clock deadline on OpenCASCADE parsing.

## Validation

Automated checks cover known ASCII/binary cube area and dimensions, inch/metre conversion, exact-edge closure and winding diagnostics, open/duplicate/degenerate meshes, malformed records, non-finite coordinates, budgets and pose-linked envelope comparison. Native Gmsh tests cover STEP boxes, SI metre and conversion-based inch units, surface-only references, overlapping-solid volume reporting, syntax and unit-context rejection before import, cleanup after initialization/import errors and preservation of an existing kernel session. Snapshot tests change the source path after capture and confirm that hashes and measurements still describe the same captured bytes. All geometry fixtures are generated by Katana tests; no third-party rotor models are included.
