# Katana architecture

Katana is a standalone Python application. The desktop, command line, CAD worker, numerical solver, and CFD exporter consume the same validated project model. HELIX informs the editor interaction pattern; no SKYFALL process is required to open a Katana project.

## Module boundaries

| Module | Responsibility |
| --- | --- |
| `model.py` | Immutable project, blade stations, normalized airfoil outlines, operating conditions, validation, and deterministic geometry identity. |
| `session.py` | Project persistence, legacy migration, undo/redo, accepted state, dirty tracking, recovery, and derived-result ownership. |
| `geometry.py` | Shared section coordinates, lightweight inspection geometry, native solid construction, CAD inspection, and checked STEP publication. |
| `analysis.py` | Headless hover BEMT, bounded iteration, physical outputs, assumptions, and result provenance. |
| `cfd.py` | Downstream exchange bundle and results-comparison contracts tied to geometry and operating conditions. |
| `design_exports.py` | Fixed registry shared by CLI, desktop and worker design-package exports; optional tools are never executed implicitly. |
| `openvsp_exchange.py` | Section/curve interchange and an opt-in OpenVSP reconstruction script. |
| `manufacturing.py` | Checked finished/stock solids, physical-scale construction templates and revision-linked build records. |
| `cad_handoff.py` | Checked STEP/BREP, nTop construction CSVs and an opt-in USD converter/validator script. |
| `reference_geometry.py` | Bounded read-only STL/STEP inspection, explicit units and pose-linked envelope comparison. |
| `reference_inspector.py` | Desktop file/unit selection and read-only inspection-report presentation. |
| `jobs.py` | Background request/response lifecycle, cancellation, and isolation of native CAD work. |
| `ui.py` | Tk widgets, parameter editing, viewport interaction, file dialogs, status, and presentation of accepted results. |
| `cli.py` | Public CLI commands and the internal worker dispatch used by the same job implementation. |

The UI does not define a second geometry model. CAD and analysis code do not import Tk or manipulate widgets.

Design packages use the same model and captured operating point. Export options do not mutate blade geometry or require a file-schema migration. The desktop stages packages in private worker storage and publishes complete new directories without replacing existing destinations. External converter/reconstruction scripts are delivered as files for deliberate use in a separately installed tool environment. Reference inspection uses the same isolated worker lifecycle; it reports source-byte hashes and compares against the captured project, without importing a reference as editable CAD.

## Coordinate and unit contract

Canonical CAD lengths use millimeters. The first blade extends in +Y, chord is along +X, and the rotor axis is +Z. Section twist rotates around a configurable chord-fraction axis (quarter chord by default), followed by precone/root-offset/azimuth assembly placement. Airfoil coordinates are dimensionless fractions of chord; station thickness determines their dimensional scaling. Station offsets describe sweep and dihedral in the project frame.

The mm/in choice belongs to presentation. Save/load and unit changes preserve the canonical physical geometry. Analysis converts lengths to meters and uses SI density, angular velocity, force, torque, and power. Numeric results include their operating-point inputs so that cases can be compared deliberately.

## Geometry path

The fast viewer and native loft use the same sampled section rings. Native CAD builds closed section wires, forms a solid, and applies hub/root features. The lightweight preview also displays hub and bore intent; those outlines do not claim the Boolean cuts have already succeeded.

STEP generation stages its output away from the destination, reimports that file into a fresh native model, and checks the expected solid count, finite positive volume, bounds, and volume preservation. The destination is published only after those checks pass. External SolidWorks acceptance remains independent of this same-kernel round trip.

## Project and result lifecycle

The versioned `.katana` envelope stores project inputs rather than executable code or an opaque CAD-kernel snapshot. Legacy version-1/2 parameter projects migrate explicitly. Airfoil coordinates are embedded so a moved or deleted source DAT file does not change the reopened model.

Session history contains accepted project states. Geometry identity is derived from canonical inputs and an explicit construction revision, not display formatting. Future changes to shape construction must increment that revision. Analysis results and CFD handoffs retain this identity plus their operating conditions. Loading an old result does not make it current merely because it has a familiar filename.

Each live session has a separate recovery slot, including when two windows open the same project. Recovery opens as an unsaved document so saving it cannot silently overwrite the original. Successful saves publish atomically and retain a validated previous project as a rolling `.bak` file. Legacy elliptical projects retain their analytic section construction during migration; they are not silently rebuilt as the newer spline sections.

Long native operations execute through request/response workers. A source installation invokes `python -m katana_app worker ...`; a frozen installation invokes its own executable with `worker ...`. This keeps the worker protocol compatible with the packaged application. The UI polls completion and owns all Tk updates. A cancelled or obsolete result must not replace the current accepted state.

## Distribution and tests

The base wheel has no third-party runtime requirement. Python must include Tk to run the desktop. The `cad` extra pins Gmsh 4.15.2; the `desktop-build` extra also pins PyInstaller 6.22.3. Windows packaging explicitly includes the Gmsh native DLL and checks the frozen executable's CLI and STEP path.

CI requires native CAD tests on Windows and Ubuntu. Desktop checks run directly on Windows and under Xvfb on Linux. The optional manual Windows-bundle job depends on the test job. Build tooling, CI configuration, and test code provide repeatable checks; their presence does not establish that an unrun release artifact has passed them.

The remaining capability and validation boundaries are tracked in [BUILD_PLAN.md](BUILD_PLAN.md) and [BEMT_PROVENANCE.md](BEMT_PROVENANCE.md).
