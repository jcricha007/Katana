# Katana

**0.7 workbench candidate** · Schema 26. See [the application review](docs/WORKBENCH.md) for new commands, tested configurations and open manufacturing holds. Older projects open in this build. The desktop asks for a new filename on upgrade.

Katana is a standalone desktop workbench for rotor-blade design and manufacturing preparation. Its focus is editable blade geometry, root/hub hardware, dependable CAD exchange, and the tooling and drawings needed to make parts. The existing preliminary analysis and handoff features remain available; new solver development belongs in a separate application. See the [build plan](docs/BUILD_PLAN.md).

The editor follows the HELIX workflow: parameters beside a live model, explicit units, inspection views, project history, and export from the accepted design. Katana runs independently of SKYFALL.

## Tail rotor design

Choose **Tail rotor → New tail rotor** or open [the two-blade starter](samples/tail-rotor.katana) or [eight-blade example](samples/eight-blade-tail-rotor.katana). Type 2–8 in **Blades per shaft**. **Tail rotor blades** edits the planform and mounting dimensions. **Control & swashplate** zooms in on the collective slider, control eye and pitch links. Both sections use one project and one undo history. See the [tail rotor guide](docs/TAIL_ROTOR.md) for dimensions, assumptions and STEP outputs.

## Blade design in 0.6

Open [the three-loop example](samples/three-loop.katana) and select **Design → Shape and pitch controls**. Change arm spacing, chord, bend reach or return twist. Use **Solid preview** to see the smallest sampled arm opening. Apply the changes, then use the regular STEP command to export a single propeller solid. See [the tooling guide](docs/TOOLING.md) for edge-fitted mold halves, cured material records and individual ply solids.

Open [the layered swept blade](samples/layered-swept.katana) to edit the core and skin stack or [the four-blade propeller](samples/quad-hub.katana) to inspect the hub and root blends. **Blade & hub** now includes **Materials and layers** and **Shape and pitch controls**. The [design guide](docs/BLADE_DESIGN.md) explains the dimensions, estimates, geometry assumptions and project migration.

For the curved example, choose **Manufacturing review with nonplanar mold**. It exports checked STL halves and a STEP core. The original planar route still rejects the undercut. Both routes require independent manufacturing review.

## Design and manufacturing in 0.5

Use [planform handles and loft controls](docs/LOFT.md) to edit a section, then choose **CAD & manufacturing > Design packages**. The [tooling guide](docs/TOOLING.md) covers blanks, molds, fixtures, drawings and checked review folders. Start with **Manufacturing review package** for a swept blade. The planar mold option rejects the swept example.

## What is included

- Editable helicopter-blade, curved swept-blade and FPV propeller starting projects, with span stations, chord, twist, thickness, sweep, dihedral, root/hub dimensions, and airfoil-coordinate import.
- [Swashplate and rotor assembly](docs/SWASHPLATE.md) workspaces with [open-eye](samples/three-blade-linked-head.katana) and [guided](samples/guided-three-blade-head.katana) three-blade rotors, editable custom rings and multi-body STEP export.
- Separate Blade design, Swashplate and Rotor assembly tabs in a single desktop window. The wireframe is white in Dark mode and black in Light mode. Choose Surface or Both for shaded inspection. Click the view cube to align the camera, right-click a face for the opposite view, and click ISO for isometric. Left-drag to pan, right-drag to orbit and scroll to zoom. The preview smooths edges after motion stops. F fits the model. F11 toggles the side panels in Blade design.
- Versioned `.katana` project files. Canonical lengths remain in millimeters; display units do not rescale the saved design. Legacy version-1/2 `.katana.json` parameter files migrate on opening.
- STEP solids produced by Gmsh/OpenCASCADE, then read back independently before the final file is published. Export checks body count, dimensions, and volume.
- Design packages for OpenVSP reconstruction and nTop/USD BRep handoff, with explicit units, coordinate frames and source revision hashes.
- Single-blade manufacturing preparation: checked finished and stock STEP files, full-scale SVG/DXF construction templates, setup datums, hole tables and BOM.
- Read-only STL/STEP reference inspection with explicit STL units and envelope comparison to the current design.
- Preliminary hover BEMT with saved inputs, convergence reporting, and geometry-linked results. The numerical scope and source provenance are recorded in [BEMT provenance](docs/BEMT_PROVENANCE.md).
- CFD handoff bundles that identify the geometry revision and operating point. This is the foundation for downstream solves and comparison, not an embedded CFD solver.
- Background work, dependency diagnostics, automated CAD/UI checks, and a Windows packaging script.

The fast viewer draws the same sampled sections used by the CAD loft. Hub and bore outlines in that preview show design intent; the CAD kernel performs the final solid joins and cuts. Sample projects are reproducible design examples with modeled assumptions, not exact replicas of commercial parts.

## Run on Windows

Install Python 3.11 or newer with Tcl/Tk support, then run from the repository folder:

```powershell
.\scripts\Launch-Katana.ps1
```

The launcher creates a local `.venv`, installs Katana and the pinned CAD dependency on first use, and opens the editor. It rechecks dependencies when `pyproject.toml` changes. Normal launches use the existing environment.

For an environment you manage yourself:

```powershell
python -m pip install ".[tooling]"
python -m katana_app
```

`python katana.py` remains a compatibility entry point. The base package (`python -m pip install .`) can run the editor without Gmsh; STEP generation and CAD inspection require the `cad` extra. A Linux desktop also needs Tk and a graphical display.

## Command-line workflow

```powershell
python -m katana_app doctor
python -m katana_app sample --preset rc-heli-blade --output helicopter.katana
python -m katana_app sample --preset curved-swept-blade --output curved-blade.katana
python -m katana_app validate helicopter.katana
python -m katana_app export helicopter.katana --step helicopter.step
python -m katana_app openvsp curved-blade.katana --output curved-openvsp
python -m katana_app manufacturing curved-blade.katana --output curved-manufacturing --stock-margin-mm 3
python -m katana_app cad-handoff curved-blade.katana --output curved-cad-handoff
python -m katana_app reference reference.stl --units mm --project curved-blade.katana --output reference-report.json
python -m katana_app sample --preset fpv-tri-blade --output propeller.katana
python -m katana_app analyze propeller.katana --output propeller-analysis.json
python -m katana_app cfd propeller.katana --output propeller-cfd
```

The helicopter presets are single CAD blades; hover BEMT requires a supported rotor assembly, so use the propeller example for analysis. The samples are also included in `samples/`. Export destinations should be new paths unless the relevant command explicitly supports replacement. Run `python -m katana_app --help` for the available commands.

STEP is an exchange solid. Native SolidWorks import, CFD meshing, and flow-solver validation are separate acceptance steps. A valid solid does not establish aerodynamic or structural performance.

## Verification and packaging

```powershell
python -m unittest discover -s tests -v
python -m unittest test_katana -v
```

Set `KATANA_REQUIRE_CAD=1` to make missing Gmsh a failure rather than a skipped optional CAD check. Set `KATANA_UI_TESTS=1` to include desktop smoke checks. CI installs Gmsh and requires these checks on Windows and Ubuntu; Linux runs the desktop tests under Xvfb.

Build a wheel:

```powershell
python -m pip wheel . --no-deps --wheel-dir dist
```

Build a Windows executable bundle from a Windows Python environment:

```powershell
.\scripts\Build-Windows.ps1 -Python .\.venv\Scripts\python.exe
```

The build includes the Gmsh DLL and runs dependency, project, and STEP-export checks against the frozen executable. Distribute the entire `dist\windows\Katana` folder. The console remains available for CLI commands and diagnostics. Pull-request CI builds and checks the frozen design/manufacturing commands. The workflow can also build this artifact with the manual `build_windows` option. A packaging script is not evidence that a particular artifact has passed acceptance; retain its run logs when preparing a release.

See [architecture](docs/ARCHITECTURE.md) for module boundaries and [build plan](docs/BUILD_PLAN.md) for remaining acceptance work.


## Design fidelity upgrades

Choose **Starting geometry > Curved swept blade** for the curved outer planform and angled tip from the earlier design study. This single 325 mm blade has seven editable stations, smooth sampled sweep/chord transitions, a -25 degree tip rake, and spanwise camber. It uses illustrative dimensions, not a calibrated reconstruction of the reference photograph. The selector creates a new project and preserves the existing unsaved-design confirmation. The same preset is available as `curved-swept-blade` in the CLI and `samples/curved-swept-blade.katana`.

See [starred repository review](docs/STARRED_REPOSITORY_REVIEW.md) for the design/manufacturing shortlist and scope decisions.

### Design and manufacturing packages

Open **CAD & manufacturing** and choose a **Design packages** entry for OpenVSP, manufacturing or nTop/USD output, or use its command in the **Export** menu. Each export captures the accepted geometry and collective pitch, runs in a cancellable worker, and creates a new folder after its checks pass. Manufacturing options use the project's display units; outputs remain in mm. Reference inspection is available from **Export > Inspect reference geometry** and does not change the current blade.

| Starred project | Implemented use | Guide |
| --- | --- | --- |
| OpenVSP | Section DATs, station curves and an optional reconstruction script | [OpenVSP exchange](docs/OPENVSP_EXCHANGE.md) |
| McCloud rotors and National Rotor Testbed | Separate finished/stock geometry, templates and revision-linked build records | [Manufacturing packages](docs/MANUFACTURING.md) |
| nTopology Utilities-community | Profiles, local sections and leading/trailing rails for external construction | [CAD handoff](docs/CAD_HANDOFF.md) |
| NVIDIA USD BRep | Checked native BREP plus an optional converter/validator launcher | [CAD handoff](docs/CAD_HANDOFF.md) |
| Schenk rotor geometries | Source catalog and user-supplied STL/STEP inspection | [Reference inspection](docs/REFERENCE_GEOMETRY.md) |

OpenVSP/nTop/NVIDIA runtimes are optional and are not launched by package export. Representative native OpenVSP geometry and nTop profile imports have been checked; direct OpenVSP Python-binding loading, full nTop blade reconstruction and live NVIDIA conversion remain unvalidated. See the [acceptance record](docs/INTEGRATION_ACCEPTANCE.md). The manufacturing package provides a rectangular stock envelope and sampled construction profiles; molds, fixtures, dimensioned drawings and CAM remain future work. No third-party rotor CAD assets are bundled.

Open the [two-blade rotor example](samples/two-blade-cyclic-head.katana) or choose **Swashplate > Two-blade cyclic head** for the [three-servo assembly](docs/SWASHPLATE.md). Use the **Full head** selector to isolate the ring stack, pitch drive or servo bank.

Use **Stations > Edit planform and tip** for edge coordinates, smooth distributions and angled tips. Use **Blade > Spanwise airfoils and camber** for embedded airfoil keyframes. Blade controls also provide helicopter blade count, root offset, precone, azimuth and section twist-axis placement. Open `samples/swept-tip-rotor.katana` for a combined example. Use **Blade design > Hardware** in the right inspector to edit hub, grip and pin dimensions alongside the model. These inputs share the blade's validation and undo history. Helicopter assemblies can include checked hub/fork/pin hardware; operating collective is captured in STEP and CFD exports. See [design controls and remaining roadmap](docs/DESIGN_UPGRADES.md).

The planform editor now includes calibrated embedded image overlays and rounded/custom tips. **Analysis > Aerodynamic polar data** imports span/Reynolds/Mach/angle lift-drag grids. Open `samples/hardware-rotor.katana` for hardware CAD or `samples/tabulated-fpv-prop.katana` for a synthetic polar workflow. The supplied polar data is numerical test data, not measured airfoil performance. See [polar format and model limits](docs/POLAR_DATA.md).

### Light and dark appearance

Choose **Theme: Light/Dark** in the header or **View > Light mode / Dark mode**. The viewport, plots, inspectors and design editors update immediately. Dark remains the default; the selected mode is remembered per user in `Katana/appearance.json` under Windows Local AppData (or the XDG config directory on other systems). Appearance is independent of project files and does not alter geometry, pending edits, camera pose or analysis results. Native operating-system file dialogs and window title bars follow the operating system.
