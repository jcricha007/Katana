# OpenVSP blade design exchange

KATANA can export an editable reference blade for use with a separately installed
[OpenVSP](https://github.com/OpenVSP/OpenVSP). This is a design interchange, not a
manufacturing-solid export. It adds no mandatory dependency and runs no analysis.
Use KATANA's checked STEP export for manufacturing geometry.

```python
from katana_app.openvsp_exchange import export_openvsp_bundle
from katana_app.session import Document

document = Document.open("blade.katana")
report = export_openvsp_bundle(document.project, "new-openvsp-folder",
                               document.operating_point)
```

The destination must be a new directory in an existing parent directory. It is
published atomically and never replaces an existing or concurrently created
destination. The returned JSON report includes its final `path`, captured geometry
and pose hashes, warnings, and hashes of every artifact (`output` aliases `path`
for the shared job/CLI contract). Bundle filenames are relative and remain
portable when the folder is moved.

| Artifact | Purpose |
| --- | --- |
| `project.katana` | Complete original project and captured operating point |
| `blade-stations.csv` | Effective stations, original dimensions, and OpenVSP curve values |
| `airfoils/section-NNN.dat` | Scaled, normalized section outlines in Selig ordering |
| `build_openvsp.py` | Standalone reconstruction script using OpenVSP's Python API |
| `manifest.json` | Scope, units, mappings, omitted assembly settings, artifact hashes, and limitations |
| `README.txt` | Portable usage and limitations beside the files |

With OpenVSP and its matching Python bindings installed, run the script in a fresh
Python process:

```text
python new-openvsp-folder/build_openvsp.py
python new-openvsp-folder/build_openvsp.py another-new-file.vsp3
```

The first command creates `blade.vsp3` inside the bundle. The script checks manifest
and artifact hashes, reads parameter, section-radius and curve values back from
OpenVSP, checks its error queue and rejects missing/nonfinite/nonpositive thickness,
and publishes the complete file without replacing an existing destination. It
clears the OpenVSP model in that dedicated Python process before reconstruction.
No VSPAERO, CFD, meshing, or optimization command is called.

## Parameter and coordinate contract

All dimensional values are millimeters regardless of KATANA's display unit setting.
OpenVSP's model length values are interpreted as millimeters; a unit label is not
a scale conversion. Airfoil DAT coordinates are chord fractions.

Let `R = project.span_mm`, `a = project.twist_axis_fraction`, and let `c`, `s`, `d`
be a station's chord, chordwise sweep, and vertical displacement. Before collective,
the section construction center is `(s + (a - 0.25)c, rR, d)`. The exporter applies
KATANA's captured collective rigidly about its straight root axis to obtain center
`(cx, rR, cz)` and adds collective to that station's geometric twist. It does not
rotate each swept section about a separate collective axis.

| KATANA quantity | OpenVSP setting |
| --- | --- |
| Reference span `R` | `Design.Diameter = 2R` |
| Sample radius fraction | XSec `RadiusFrac` and PCurve `t` |
| Chord `c` | `PROP_CHORD = c/R` |
| Station twist plus captured collective | `PROP_TWIST`, same signed degrees |
| Posed center `cx` | `PROP_TANGENTIAL = cx/R` |
| Posed center `cz` | `PROP_AXIAL = -cz/R` |
| Local twist-axis fraction `a` | Both `ConstructXoC` and `FeatherAxisXoC` |
| Already applied collective | `UseBeta34Flag = 0`, `Feather = 0`, `FeatherOffsetXoC = 0` |
| Sampled normalized profiles | One `XS_FILE_AIRFOIL` per effective station |
| Already scaled profile thickness/camber | `ResetPropellerThicknessCurve`, then LINEAR thickness curve |
| No additional geometric offsets | `PROP_RAKE`, `PROP_SKEW`, `PROP_SWEEP`, `PROP_CLI` all zero |
| Single unplaced reference blade | `NumBlade = 1`, `Precone = 0`, `Rotate = 0` |
| Flat root and tip closure | `EndCap.CapUMinOption = FLAT_END_CAP`, `CapUMaxOption = FLAT_END_CAP` |

KATANA's sweep is a length and maps to **Tangential**. OpenVSP's **Sweep** is an
angle and is deliberately zero. The construction-center correction preserves
KATANA's quarter-chord datum when its local twist axis changes.

Before the final transform, native OpenVSP coordinates are
`(Xvsp, Yvsp, Zvsp) = (-Zkat, Ykat, Xkat)`. Positive twist raises the leading edge
toward KATANA `+Z` / OpenVSP `-X`. Setting `XForm.Y_Rel_Rotation = 90` returns the
reference blade to KATANA axes. Reverse rotation and cylindrical sections are off.

The station list includes KATANA's sampled smooth planform, inserted airfoil
keyframes, and tip-shape station samples. LINEAR PCurves preserve those exported
values without imposing OpenVSP's PCHIP interpolation on them. Airfoil coordinates
use the same per-section scaling as KATANA's geometry sampler. The receiver's file
airfoil base thickness is used to avoid double-scaling cambered profiles; it need
not equal KATANA's nominal `thickness_ratio` for a cambered section.

## Fidelity boundaries

- OpenVSP fits airfoil curves and lofts/caps surfaces differently. This handoff
  does not establish surface or solid equivalence, manufacturability, or CAD validity.
- Only one reference blade, at captured collective, is reconstructed. Root offset,
  precone, azimuth, blade replication, hub, root bore, grips, hardware, and boolean
  operations remain in the saved KATANA source but are excluded from reconstruction.
- Chord-dependent **radial tip rake is omitted**. Its source parameter is retained
  and the exporter adds a specific warning when it is nonzero. Tip-shape station
  values are exported, but exact end treatment is not reproduced.
- OpenVSP automatically tilts a section according to axial/rake curve slope.
  KATANA keeps it in a radial section plane. A varying axial displacement therefore
  produces an additional difference, including a swept blade at nonzero collective.
  The bundle explicitly warns when this case occurs.
- OpenVSP's airfoil normalization may change unusual imported outlines. Inspect
  the resulting surface and retain the DATs and original project for comparison.
- RPM, density, axial velocity, polar data, and existing analysis records are not
  interpreted as new results. The exported source is a fresh project snapshot;
  it includes the operating inputs and polar definitions, not session result history.

The native BEM format is deliberately not used as a shortcut: OpenVSP's BEM importer
reads blade distributions but does not reconstruct the supplied section outlines
or KATANA's section-axis convention.

## Validation and upstream references

The local test suite numerically reconstructs KATANA station points from exported
DATs and mapped parameters, covering cambered/keyed sections, axis changes, signed
sweep/dihedral, and rigid collective. It also checks all presets, millimeter
invariance, source/artifact identity, manifest corruption, invalid receiver
thickness, atomic publication, a strict receiver API test double, and a receiver
that clamps curve values. These are mapping and Python API contract tests.

Live native reconstruction and saved `.vsp3` readback also passed with the installed
**OpenVSP 3.53.1**, through its native AngelScript API. Five cases cover a straight
datum blade, all three presets, and a curved blade with a changed twist axis,
cambered/keyed sections and nonzero collective. Readback checks geometry/section
counts, file-airfoil types, section radii, dimensions, offsets and blade curves.
The straight blade's physical bounds agree within 0.02 mm; other cases require
finite, nondegenerate bounds. Native acceptance exposed OpenVSP's default rounded
tip extension, so the exporter now requests flat root and tip caps explicitly.

**Direct execution of the generated Python script against the native bindings
remains unverified on this host:** the installed OpenVSP bindings require CPython
3.11, while KATANA runs on 3.12. The native AngelScript check verifies the geometry
API and saved-model mappings, not Python-binding installation compatibility. The
manifest does not claim that each exported bundle has been run through OpenVSP.

The optional acceptance runner is repeatable and writes model files, logs and
`acceptance.json` into a new directory. It never invokes a solver:

```text
# Python version must match the installed OpenVSP bindings:
python scripts/openvsp_acceptance.py --bindings /path/to/python/openvsp --dll-dir /path/to/OpenVSP --output new-native-check

# Native executable fallback; recorded distinctly in acceptance.json:
python scripts/openvsp_acceptance.py --vspscript /path/to/vspscript --output new-native-check
```

On Windows use the `vspscript.exe` path. `--dll-dir` is only necessary when the
native Python extension needs DLLs from the installed OpenVSP directory. The
runner disables optional OpenVSP analysis-helper imports and uses only geometry
API operations. Keep native acceptance evidence separate from manufacturing
validation and from Python contract-test evidence.

The implementation was checked against these primary sources. The inspected source
revision is OpenVSP 3.57.1, commit
`db456f703b28991c9fe269a393a297ef12c030aa`; the script fails clearly if its required
API or parameters are absent or altered. No OpenVSP source code is bundled.

- [Propeller geometry documentation](https://openvsp.org/help_docs/latest/Propeller.html)
- [Propeller curve API](https://openvsp.org/pyapi_docs/latest/groups/PCurve.html)
- [Cross-section and file-airfoil API](https://openvsp.org/pyapi_docs/latest/groups/XSec.html)
- [PropGeom.cpp at the inspected revision](https://github.com/OpenVSP/OpenVSP/blob/db456f703b28991c9fe269a393a297ef12c030aa/src/geom_core/PropGeom.cpp): `PropPositioner::Update`, `UpdateSurf`, `ReadBEM`, and `ResetThickness`
