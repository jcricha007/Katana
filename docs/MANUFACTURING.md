# Manufacturing preparation packages

Katana can export a revision-linked package for one helicopter blade without hub/grip hardware. The finished geometry and machining stock are separate artifacts. This implements the separation of finished/milling geometry used in [McCloud's rotor workflow](https://github.com/mccloudaero/rotors) and the organized build documentation demonstrated by the [National Rotor Testbed](https://github.com/ckelley2/NRT). No upstream code, CAD or cutting parameters are copied.

## Contents

| File | Meaning |
| --- | --- |
| `finished-blade.step` | The accepted blade and mounting bore, with captured collective, precone, root offset and azimuth. Standard Katana closed-solid, volume and bounds readback checks apply. |
| `stock-envelope.step` | A separate rectangular stock solid surrounding the exported part bounds, with the requested margin on all six faces. Independently reimported; a finished-minus-stock Boolean verifies containment. |
| `project.katana` | Captured editable geometry and operating point. |
| `section-templates.svg`, `section-templates.dxf` | Full-scale sampled **untwisted construction profiles** for each effective loft station. These omit bore subtraction and tip-rake shear; they are not physical BRep slices, inspection gauges or toolpaths. |
| `stations.csv` | Station radius, chord, twist, sampled maximum thickness, design thickness, profile bounding height, sweep, height offset and translation on the template sheet, all lengths in mm. |
| `holes.csv` | Root-bore diameter, an axis point and unit direction in the exported coordinate frame. The hole is through the finished blade; no fixture pin hole is implied. |
| `bom.csv` | One finished blade and one starting-stock requirement, explicitly labeled as successive manufacturing stages. Material is unspecified. |
| `setup.json` | Stock origin/size, Cartesian axes, part pose and bore datum. The stock origin is its minimum XYZ corner, not an automatically selected machine work offset. |
| `manifest.json` | Geometry/pose/package identities, options, CAD evidence and SHA-256/byte counts for every other delivered file. |
| `README.txt` | Scale checks, scope and manufacturing limitations. |

SVG dimensions are physical millimetres and the viewBox uses one unit per mm. Print at 100% and verify the 100 mm calibration bar. DXF declares millimetres (`INSUNITS=4`); the `PROFILES` layer contains closed polylines, while `LABELS` and `SCALE_CHECK` are annotation layers. A sheet expands as needed to retain scale. These files use sampled polylines, so their contours are not an exact NURBS representation of the native CAD loft.

`thickness_mm` measures the maximum vertical separation of the sampled contour at a common chordwise position. `design_thickness_mm` records the station's chord times its thickness ratio. Katana's global-airfoil construction scales the profile's overall height to this design value, whereas spanwise airfoil blending scales the upper/lower thickness separately. Camber can therefore make these values differ. `profile_height_mm` is the overall vertical bounding height; none of these sampled measurements claims a spline-surface extremum.

The manifest records package revision 2 for the distinct sampled/design thickness columns. An SVG title replaces characters forbidden by XML with the replacement character; the captured project and manifest preserve the original name.

## Desktop and CLI

Choose **Export > Manufacturing package**, or select **Manufacturing package** on the exports page. The options dialog accepts stock margin per face, template spacing and nominal sheet width in the project's display units. The accepted values are captured in millimetres for the isolated worker and retained for the next export in that desktop session. Cancelling the dialog starts no job; cancelling a worker publishes no package.

```shell
python -m katana_app manufacturing blade.katana --output blade-manufacturing --stock-margin-mm 3 --template-spacing-mm 10 --template-width-mm 210
```

CLI dimensions always use millimetres, including when `blade.katana` displays inches. The three flags are optional and the example shows their defaults. Choose a new output directory; existing packages cannot be overwritten. Options change the package revision without editing the blade's saved geometry.

## API

```python
from katana_app.manufacturing import ManufacturingOptions, export_manufacturing_bundle
from katana_app.session import Document

doc = Document.open("blade.katana")
report = export_manufacturing_bundle(
    doc.project, "blade-manufacturing", doc.operating_point,
    ManufacturingOptions(stock_margin_mm=3, template_spacing_mm=10, template_width_mm=210),
)
```

The output parent must exist and the output directory must be new. All work is staged privately beside the destination; a failure leaves no partial package and a raced existing destination is preserved. Use the application's isolated worker when exporting from a desktop session.

`ManufacturingOptions` is frozen and validates finite numeric values. Stock margin is 0.1–500 mm, template gap 5–100 mm and nominal sheet width 50–5000 mm. Long profiles expand the sheet to preserve scale. Options are retained in the manifest and package identity. They do not change the source project, geometry hash or finished-part dimensions. Changing only the display units does not rescale any output.

## Scope and acceptance

This increment provides manufacturing preparation, not a released manufacturing process. The stock margin is a bounding-box margin, not a normal surface allowance. Clamps, supports, sacrificial tabs, alignment fixtures, mold parting surfaces, cutter access, feeds/speeds, toolpaths, material grades and drawing tolerances remain to be specified. Assemblies, fused propellers and enabled hub/grip hardware are rejected explicitly; the exporter never quietly drops components.

Automated checks exercise conventional and curved blades, global camber, legacy ellipses, rounded/custom tips, nonzero assembly placement/collective, minimum/maximum stock margins, native STEP readback/containment, full-scale template dimensions and layout bounds, mm/in invariance, source preservation, package hashes, invalid inputs, failure cleanup after CAD and no-clobber publication. Native receiving-CAD, printer-scale and physical manufacturing acceptance remain separate steps.
