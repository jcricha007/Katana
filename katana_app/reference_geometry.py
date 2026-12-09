"""Read-only, bounded inspection of user-supplied rotor reference geometry.

References never replace the parametric project. STL is unitless and its
edge diagnostics are not a proof of a valid CAD solid or manufacturing fit.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import io
import math
from pathlib import Path
import re
import struct
import tempfile


MAX_REFERENCE_BYTES = 64 * 1024 * 1024
MAX_TRIANGLES = 300_000
MAX_ASCII_LINE_BYTES = 512
MAX_STEP_REFERENCES = 2_000_000
MAX_STEP_TOKENS = 6_000_000
MAX_STEP_NESTING = 64
MAX_STEP_TOKEN_BYTES = 1024 * 1024
MAX_STEP_ENTITIES = 200_000
MAX_STEP_SOLIDS = 512
MAX_COORDINATE_MM = 100_000_000.0
STL_UNIT_SCALE = {"mm": 1.0, "in": 25.4, "m": 1000.0}
_STL_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_STEP_TOKEN = re.compile(
    rb"(?P<space>\s+|/\*.*?\*/)|(?P<string>'(?:''|[^'\x00])*')|"
    rb'(?P<binary>"[0-3][0-9A-F]*")|(?P<reference>\#[0-9]+)|'
    rb"(?P<number>[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:E[+-]?[0-9]+)?)|"
    rb"(?P<enum>\.[A-Z_][A-Z0-9_]*\.)|(?P<name>!?[A-Z_][A-Z0-9_]*)|"
    rb"(?P<symbol>[(),=;$*])", re.DOTALL)

_SCHENK_URL = "https://github.com/byuflowlab/schenk2020-rotor-geometries"
REFERENCE_SOURCES = tuple({
    "filename": name,
    "url": f"{_SCHENK_URL}/blob/master/{name}",
    "source": "Schenk 2020 rotor geometries; digitized by FLOW Lab; CAD by Austin Schenk",
    "units": None,
    "redistributed": False,
} for name in ("APC10x7_CCW.stl", "APC10x7_CW.stl", "APC9x4_5E_CCW.STL",
               "DJI_9443_CW.stl", "Ning_DJI_CCW.stl", "Ning_DJI_CW.stl"))


def _read_snapshot(path):
    if not path.is_file():
        raise ValueError("Choose an existing regular reference-geometry file.")
    with path.open("rb") as stream:
        data = stream.read(MAX_REFERENCE_BYTES + 1)
    if not data:
        raise ValueError("Reference geometry is empty.")
    if len(data) > MAX_REFERENCE_BYTES:
        raise ValueError(f"Reference exceeds the {MAX_REFERENCE_BYTES} byte inspection budget.")
    return data


def _finite_numbers(values, label):
    if any(isinstance(v, str) and not _STL_NUMBER.fullmatch(v) for v in values):
        raise ValueError(f"Invalid {label} number in STL.")
    try:
        numbers = tuple(float(v) for v in values)
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid {label} in STL.") from exc
    if not all(math.isfinite(v) for v in numbers):
        raise ValueError(f"Non-finite {label} in STL.")
    return numbers


def _point(values, scale):
    point = tuple(v * scale for v in _finite_numbers(values, "vertex"))
    if len(point) != 3 or any(abs(v) > MAX_COORDINATE_MM for v in point):
        raise ValueError("Reference coordinates exceed the inspection range.")
    return point


def _binary_triangles(data, scale, count):
    if count > MAX_TRIANGLES:
        raise ValueError(f"STL exceeds the {MAX_TRIANGLES} triangle inspection budget.")
    for i in range(count):
        values = struct.unpack_from("<12fH", data, 84 + 50 * i)
        _finite_numbers(values[:3], "normal")
        yield tuple(_point(values[j:j + 3], scale) for j in (3, 6, 9))


def _ascii_triangles(data, scale):
    # A bounded line read avoids a single adversarial token allocating the
    # entire input as a split string. Whitespace is allowed between records.
    stream = io.BytesIO(data)

    def line():
        while True:
            raw = stream.readline(MAX_ASCII_LINE_BYTES + 1)
            if len(raw) > MAX_ASCII_LINE_BYTES:
                raise ValueError("ASCII STL line exceeds the inspection budget.")
            if not raw:
                return None
            try:
                text = raw.decode("ascii").strip()
            except UnicodeDecodeError as exc:
                raise ValueError("Malformed ASCII STL or mismatched binary triangle count.") from exc
            if text:
                return text.split()

    current = line()
    if not current or current[0] != "solid":
        raise ValueError("STL is neither a complete binary record nor ASCII solid.")
    count = 0
    while True:
        current = line()
        if current is None:
            raise ValueError("ASCII STL is missing endsolid.")
        if current[0] == "endsolid":
            if line() is not None:
                raise ValueError("Unexpected content after ASCII STL endsolid.")
            return
        if len(current) != 5 or current[:2] != ["facet", "normal"]:
            raise ValueError("Expected a facet normal in ASCII STL.")
        _finite_numbers(current[2:], "normal")
        if line() != ["outer", "loop"]:
            raise ValueError("Expected outer loop in ASCII STL.")
        points = []
        for _ in range(3):
            vertex = line()
            if not vertex or len(vertex) != 4 or vertex[0] != "vertex":
                raise ValueError("Each STL facet must have exactly three vertices.")
            points.append(_point(vertex[1:], scale))
        if line() != ["endloop"] or line() != ["endfacet"]:
            raise ValueError("ASCII STL facet is incomplete.")
        count += 1
        if count > MAX_TRIANGLES:
            raise ValueError(f"STL exceeds the {MAX_TRIANGLES} triangle inspection budget.")
        yield tuple(points)


def _stl_report(data, units):
    scale = STL_UNIT_SCALE[units]
    count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else None
    binary = count is not None and len(data) == 84 + 50 * count
    triangles = (_binary_triangles(data, scale, count) if binary
                 else _ascii_triangles(data, scale))
    vertices, edges, directions, faces = {}, Counter(), Counter(), set()
    minimum, maximum = [math.inf] * 3, [-math.inf] * 3
    triangle_count = duplicate_count = degenerate_count = 0
    area = 0.0
    for points in triangles:
        triangle_count += 1
        indices = []
        for point in points:
            if point not in vertices:
                vertices[point] = len(vertices)
            indices.append(vertices[point])
            for axis in range(3):
                minimum[axis] = min(minimum[axis], point[axis])
                maximum[axis] = max(maximum[axis], point[axis])
        key = tuple(sorted(indices))
        duplicate_count += key in faces
        faces.add(key)
        a, b, c = points
        u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
        cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                 u[0] * v[1] - u[1] * v[0])
        triangle_area = math.hypot(*cross) / 2
        area += triangle_area
        degenerate_count += triangle_area <= 1e-12
        for first, second in zip(indices, indices[1:] + indices[:1]):
            edge = (min(first, second), max(first, second))
            edges[edge] += 1
            directions[edge] += 1 if first < second else -1
    if not triangle_count:
        raise ValueError("STL contains no triangles.")
    boundary = sum(n == 1 for n in edges.values())
    nonmanifold = sum(n > 2 for n in edges.values())
    inconsistent = sum(n == 2 and directions[e] != 0 for e, n in edges.items())
    edge_closed = not (boundary or nonmanifold or degenerate_count or duplicate_count)
    return {
        "format": "binary_stl" if binary else "ascii_stl",
        "source_units": units, "scale_to_mm": scale,
        "bounds_mm": minimum + maximum, "triangle_count": triangle_count,
        "unique_vertex_count": len(vertices), "surface_area_mm2": area,
        "topology": {"matching": "exact coordinate equality; no tolerance welding",
                     "boundary_edges": boundary, "nonmanifold_edges": nonmanifold,
                     "inconsistent_winding_edges": inconsistent,
                     "degenerate_triangles": degenerate_count,
                     "duplicate_triangles": duplicate_count,
                     "all_edges_paired": edge_closed,
                     "consistent_edge_winding": edge_closed and not inconsistent},
        "validation": "Parsed triangle geometry and exact-edge incidence only",
        "warnings": ["STL edge closure is not proof of a watertight, non-self-intersecting CAD solid.",
                     "STL has no units; dimensions use the explicitly selected input units.",
                     "No mesh repair, solid conversion, automatic alignment or handedness inference was performed."],
    }


class _StepSyntax:
    """Bounded Part 21 header/data syntax checks before a permissive CAD reader.

    This checks record syntax and references, not an EXPRESS schema or shape
    equivalence. External-reference/anchor sections are intentionally unsupported.
    """
    def __init__(self, data):
        self.data = data
        self.position = self.count = 0
        self.current = None
        self.references, self.definitions = set(), set()
        self.length_units, self.unit_contexts = set(), []
        self._advance()

    def _advance(self):
        while self.position < len(self.data):
            # Bound the regex input too: a giant unterminated string/comment
            # must not consume unbounded matcher memory before the length check.
            end = min(len(self.data), self.position + MAX_STEP_TOKEN_BYTES + 1)
            match = _STEP_TOKEN.match(self.data, self.position, end)
            if match is None:
                raise ValueError("Malformed STEP token or unsupported exchange syntax.")
            self.position = match.end()
            if match.end() - match.start() > MAX_STEP_TOKEN_BYTES:
                raise ValueError("STEP token exceeds the inspection budget.")
            if match.lastgroup == "space":
                continue
            self.count += 1
            if self.count > MAX_STEP_TOKENS:
                raise ValueError("STEP token count exceeds the inspection budget.")
            self.current = (match.lastgroup, match.group())
            return
        self.current = None

    def _accept(self, value):
        if self.current is not None and self.current[1] == value:
            self._advance()
            return True
        return False

    def _expect(self, value):
        if not self._accept(value):
            raise ValueError("Malformed STEP record or unsupported exchange section.")

    def _reference(self):
        if self.current is None or self.current[0] != "reference":
            raise ValueError("Expected a STEP entity reference.")
        value = int(self.current[1][1:])
        if value == 0:
            raise ValueError("STEP entity references must be positive.")
        self._advance()
        return value

    def _arguments(self, depth):
        if depth > MAX_STEP_NESTING:
            raise ValueError("STEP nesting exceeds the inspection budget.")
        self._expect(b"(")
        references = set()
        if self._accept(b")"):
            return references
        while True:
            if self.current is None:
                raise ValueError("Incomplete STEP parameter list.")
            kind, value = self.current
            if kind == "reference":
                reference = self._reference()
                self.references.add(reference)
                references.add(reference)
            elif value == b"(":
                references.update(self._arguments(depth + 1))
            elif kind == "name":
                _, nested = self._constructor(depth + 1)
                references.update(nested)
            elif kind in {"string", "binary", "number", "enum"} or value in {b"$", b"*"}:
                self._advance()
            else:
                raise ValueError("Malformed STEP parameter.")
            if self._accept(b")"):
                return references
            self._expect(b",")

    def _constructor(self, depth=1):
        if self.current is None or self.current[0] != "name":
            raise ValueError("Expected a STEP entity or typed parameter.")
        name = self.current[1]
        self._advance()
        return name, self._arguments(depth)

    def check(self):
        self._expect(b"HEADER")
        self._expect(b";")
        while not self._accept(b"ENDSEC"):
            self._constructor()
            self._expect(b";")
        self._expect(b";")
        data_sections = 0
        while self._accept(b"DATA"):
            data_sections += 1
            if self.current is not None and self.current[1] == b"(":
                self._arguments(1)
            self._expect(b";")
            while not self._accept(b"ENDSEC"):
                reference = self._reference()
                if reference in self.definitions:
                    raise ValueError("Duplicate STEP entity definition.")
                self.definitions.add(reference)
                self._expect(b"=")
                constructors = []
                if self._accept(b"("):
                    constructors.append(self._constructor())
                    while not self._accept(b")"):
                        constructors.append(self._constructor())
                else:
                    constructors.append(self._constructor())
                self._expect(b";")
                names = {name for name, _ in constructors}
                if b"LENGTH_UNIT" in names and names.intersection({b"SI_UNIT", b"CONVERSION_BASED_UNIT"}):
                    self.length_units.add(reference)
                self.unit_contexts.extend(refs for name, refs in constructors if name == b"GLOBAL_UNIT_ASSIGNED_CONTEXT")
            self._expect(b";")
        if not data_sections or self.current is not None:
            raise ValueError("STEP inspection requires embedded HEADER and DATA sections only.")
        if self.references - self.definitions:
            raise ValueError("STEP contains undefined entity references.")
        if not self.unit_contexts or any(not refs.intersection(self.length_units) for refs in self.unit_contexts):
            raise ValueError("STEP requires an explicit assigned length unit; implicit scale is not accepted.")


def _step_report(data):
    if not data.lstrip().startswith(b"ISO-10303-21;") or not data.rstrip().endswith(b"END-ISO-10303-21;"):
        raise ValueError("Reference is not a complete STEP Part 21 exchange file.")
    if data.count(b"#") > MAX_STEP_REFERENCES:
        raise ValueError("STEP reference count exceeds the inspection budget.")
    _StepSyntax(data.strip()[len(b"ISO-10303-21;"):-len(b"END-ISO-10303-21;")]).check()
    from .geometry import _KERNEL_LOCK, _initialize, _load_gmsh, _measure_bodies
    gmsh = _load_gmsh()
    # Inspect the captured bytes, not a path that might change after hashing.
    with _KERNEL_LOCK, tempfile.TemporaryDirectory(prefix="katana-reference-") as folder:
        snapshot = Path(folder) / "reference.step"
        snapshot.write_bytes(data)
        # An initialization failure after opening Gmsh still owns that session.
        # Refuse a pre-existing session before entering cleanup ownership.
        if gmsh.isInitialized():
            raise RuntimeError("The CAD kernel is already in use. Run Katana CAD jobs in an isolated worker.")
        try:
            _initialize(gmsh)
            gmsh.model.add("katana-reference-inspection")
            gmsh.model.occ.importShapes(str(snapshot), highestDimOnly=False)
            gmsh.model.occ.synchronize()
            entities = gmsh.model.getEntities()
            if not entities or len(entities) > MAX_STEP_ENTITIES:
                raise ValueError("STEP is empty or exceeds the entity inspection budget.")
            solids = gmsh.model.getEntities(3)
            if len(solids) > MAX_STEP_SOLIDS:
                raise ValueError("STEP exceeds the solid inspection budget.")
            bounds = list(gmsh.model.getBoundingBox(-1, -1))
            if any(not math.isfinite(v) or abs(v) > MAX_COORDINATE_MM for v in bounds):
                raise ValueError("STEP bounds are invalid or exceed the inspection range.")
            volume, bodies = None, []
            if solids:
                volume, _, _, bodies = _measure_bodies(gmsh, solids)
            return {
                "format": "step_brep", "source_units": "embedded STEP units",
                "bounds_mm": bounds, "solid_count": len(solids),
                "face_count": len(gmsh.model.getEntities(2)), "entity_count": len(entities),
                "volume_mm3": volume, "bodies": bodies,
                "volume_definition": "Sum of individual solid volumes; overlaps are not removed",
                "kernel": "Gmsh/OpenCASCADE", "gmsh_version": gmsh.__version__,
                "validation": "Imported entities; positive-volume and paired-boundary checks for every solid",
                "warnings": (["No volume solids were imported; this reference is not a solid model."] if not solids else [])
                            + ["STEP units were read by OpenCASCADE and normalized to millimetres.",
                               "Reported volume sums imported solids; overlapping bodies are not fused or subtracted.",
                               "No automatic alignment, feature recovery or manufacturing suitability test was performed."],
            }
        finally:
            if gmsh.isInitialized():
                gmsh.finalize()


def inspect_reference_geometry(path, units="mm", project=None, operating_point=None):
    """Inspect local STL/STEP and optionally compare axis-aligned envelopes.

STL requires a caller-selected mm/in/m convention (default mm). STEP uses its
embedded units; a non-mm override is rejected to avoid accidental double scaling.
For desktop use run this function in an isolated, cancellable worker: byte and
entity budgets cannot impose a wall-clock limit on the external CAD kernel.
"""
    path = Path(path)
    extension = path.suffix.lower()
    if extension not in (".stl", ".step", ".stp"):
        raise ValueError("Reference inspection supports .stl, .step and .stp files.")
    if not isinstance(units, str) or units not in STL_UNIT_SCALE:
        raise ValueError("Reference units must be mm, in or m.")
    if extension != ".stl" and units != "mm":
        raise ValueError("STEP uses embedded units; do not apply an STL unit override.")
    if project is None and operating_point is not None:
        raise ValueError("An operating point requires a project for pose comparison.")
    if project is not None:
        from .model import Project
        if not isinstance(project, Project):
            raise ValueError("Reference comparison needs an accepted Katana project.")
    data = _read_snapshot(path)
    details = _stl_report(data, units) if extension == ".stl" else _step_report(data)
    report = {"schema_version": 1, "source_name": path.name,
              "source_sha256": hashlib.sha256(data).hexdigest(), "source_bytes": len(data),
              "units": "mm", **details}
    bounds = report["bounds_mm"]
    report["extents_mm"] = [bounds[i + 3] - bounds[i] for i in range(3)]
    if project is not None:
        from .geometry import preview_geometry
        from .pose import cad_pose_hash, collective_angle
        preview = preview_geometry(project, operating_point)
        project_extents = [preview.bounds[i + 3] - preview.bounds[i] for i in range(3)]
        report["comparison"] = {
            "geometry_hash": project.geometry_hash(),
            "cad_pose_hash": cad_pose_hash(project, operating_point),
            "collective_deg": collective_angle(operating_point),
            "project_bounds_mm": list(preview.bounds), "project_extents_mm": project_extents,
            "bounds_delta_mm": [a - b for a, b in zip(bounds, preview.bounds)],
            "extents_delta_mm": [a - b for a, b in zip(report["extents_mm"], project_extents)],
            "definition": "Reference minus current posed sampled-preview bounds in the supplied axes",
            "alignment": "Assumed same origin and axes; no translation, rotation or mirroring applied",
            "scope": "Envelope comparison only, not a surface-deviation or equivalence test",
            "project_representation": preview.stats["representation"],
        }
    return report
