# Starred repositories for Katana design and manufacturing

Reviewed December 8, 2026, from all five pages of [John's stars](https://github.com/jcricha007?tab=stars). The profile displayed 122 stars; pagination exposed 122 public repositories and one additional private entry. Public repository names are inventoried below; the private entry is intentionally unnamed in this repository document.

Method: screen every visible repository title/description, then inspect the README and file listings of the geometry/manufacturing candidates. This is a relevance assessment, not a code audit or proof of manufacturing readiness. The original review added no third-party code, CAD models or dependencies. The follow-on integrations below use original KATANA adapters and engineering workflow patterns; they do not bundle third-party CAD assets.

## Implemented follow-on integrations

| Source | Delivered boundary | Still outside this increment |
| --- | --- | --- |
| OpenVSP | [Curve/airfoil exchange and optional reconstruction script](OPENVSP_EXCHANGE.md) through desktop/CLI | Live receiver validation, exact loft equivalence and VSPAERO |
| McCloud rotors + NRT | [Finished blade/stock STEP, physical-scale templates and build records](MANUFACTURING.md) | Normal allowances, supports, molds, fixtures, dimensioned drawings and CAM |
| nTopology Utilities-community | [Profile, section and rail CSVs with checked CAD](CAD_HANDOFF.md) | Running native notebooks or validating a live nTop reconstruction |
| NVIDIA USD BRep | [Checked BREP and opt-in converter/validator launcher](CAD_HANDOFF.md) | Mandatory dependency, second KATANA kernel or live USD acceptance |
| Schenk rotor geometries | [Source catalog and user-supplied STL/STEP inspection](REFERENCE_GEOMETRY.md) | Redistributed assets, automatic alignment, section extraction or mesh-to-solid conversion |

The curved swept blade is also a selectable default. These packages extend design and manufacturing preparation; the retained analysis scope is unchanged. See [build plan](BUILD_PLAN.md) for the remaining manufacturing milestones.

## Scope decision

Katana owns editable blade geometry, root/hub detail, CAD exchange, manufacturing blanks, molds/fixtures, drawings and revision-linked build packages. Preserve the existing preliminary hover BEMT, polar import and CFD handoff at their current scope. Further numerical modeling, solver integrations, optimization, CFD/FEA and benchmark campaigns belong in the separate analysis application.

Geometric validity, interference, thickness/clearance checks and export dimensional checks remain in scope because they establish the correctness of the modeled part and manufacturing output.

## Highest-value candidates

The proposed uses in this table record the original recommendations. The implementation table above identifies the delivered subset and its boundaries.

| Repository | Verified material | Recommended Katana use | Priority and constraints |
| --- | --- | --- | --- |
| [OpenVSP/OpenVSP](https://github.com/OpenVSP/OpenVSP) | Parametric geometry, Python API, independent propeller chord/twist/rake/skew/sweep/thickness curves; [propeller documentation](https://openvsp.org/help_docs/latest/Propeller.html). | Reference for editable spanwise curve controls, clear coordinate conventions and shape interchange. | High: study the geometry/UI/API; keep the existing CAD path. README identifies NOSA 1.3. |
| [nTopology/Utilities-community](https://github.com/nTopology/Utilities-community) | Actual two-rail propeller studies, airfoil CSV import, retained spinner example, 2D nesting and CAM tutorial packages. | Reference for scimitar/loop blade construction, tooling workflows and template placement; optional nTop handoff. | High: package licenses vary; reviewed examples state MIT. nTop runtime requires its own license and matching version. |
| [mccloudaero/rotors](https://github.com/mccloudaero/rotors) | STEP/IGES/STL designs; distinct finished and milling geometry; sacrificial supports, stock and two-sided alignment workflow. | Define separate finished-blade and machining-blank outputs, fixture datums and setup documentation. | High: engineering process reference. Old repository; README and current folder layout differ. No top-level license detected; do not bundle assets without resolving reuse rights. Do not adopt its cutting parameters as Katana defaults. |
| [ckelley2/NRT](https://github.com/ckelley2/NRT) | Wind-turbine CAD, manufacturing drawings, material/structural records, molded-blade manufacturing and test documentation. | Reference for what a complete blade manufacturing package should contain: tooling, datums, drawings, revision records and inspection requirements. | High: documentation pattern, not a small rotor design to scale directly. Contains copyright terms; no standard top-level license detected. |
| [byuflowlab/schenk2020-rotor-geometries](https://github.com/byuflowlab/schenk2020-rotor-geometries) | Digitized rotor CAD from Schenk's thesis: APC/DJI STL models and an APC Parasolid file. | Candidate reference shapes for import, handedness, section extraction and export regression studies. | Medium: archived; these are CAD/mesh assets, not an editable parametric generator. No top-level license detected. |
| [NVIDIA-Omniverse/usd-brep](https://github.com/NVIDIA-Omniverse/usd-brep) | NURBS/analytic BRep modeling, booleans, fillets, offsets, healing, validation and OCCT/USD converters. | Bounded future experiment for smooth surfaces, fillets and exact-geometry interchange. | Medium: Apache-2.0 core. A second kernel is a substantial integration commitment; retain Gmsh/OCCT until blade-specific evidence justifies a change. |
| [tangency-labs/solidcraft](https://github.com/tangency-labs/solidcraft) | Parametric feature timeline, sketches/constraints, unit-aware parameters, assemblies, geometry exchange and shared UI/CLI commands. | Reference for feature history, editable manufacturing features and clear failure reporting. | Medium: Rust application, not a direct Python/Tk dependency. README presents it as early/simple-part capable; states MIT OR Apache-2.0 with separate third-party notices. |

### Specific nTop packages worth studying

| Package | Useful idea | Limitation |
| --- | --- | --- |
| [Two-rail propeller studies](https://github.com/nTopology/Utilities-community/tree/main/packages/bradrothenberg/two-rail-propeller-studies) | Editable rails and section frames; scimitar, gull-wing, scalloped, high-twist and loop shapes. | Recorded custom nTop 6.1.0-rc build 42926; public-release compatibility not retested. Twenty saved graphs are construction studies, not aerodynamic optima. |
| [CSV airfoil SDF](https://github.com/nTopology/Utilities-community/tree/main/packages/jeffh1505/csv-airfoil-sdf) | Preserve airfoil coordinates through an implicit-model handoff. | Requires nTop; not a STEP loft replacement by itself. |
| [Eight-inch propeller](https://github.com/nTopology/Utilities-community/tree/main/packages/bradrothenberg/propeller-eight-inch) | Separate blade/hub, spinner, motor reference and retention bodies. | Nominal concept hardware, not released manufacturing drawings; custom-build compatibility caveat. |
| [2D nesting of parts](https://github.com/nTopology/Utilities-community/tree/main/packages/mandygolden/2d-nesting-of-parts) | Source-level reference for positioning flat outlines and flagging unplaced parts. | Raster approximation, discrete rotations and XY-footprint checking only. Not composite ply draping or validated exact-clearance nesting. |
| [nTop to Blender to Fusion CAM](https://github.com/nTopology/Utilities-community/tree/main/packages/umpquajoseph/ntop-blender-fusion-cam) | Example of handing manufacturing geometry to a dedicated CAM tool. | Mesh decimation needs measured dimensional error limits for a blade; visual similarity is insufficient. |

## Secondary candidates

| Repository | Suggested role |
| --- | --- |
| [vpalos/Krbn](https://github.com/vpalos/Krbn) | SVG hidden-line illustrations and assembly instructions. Styling is useful, but it is not a dimensioning/GD&T engine. MIT, TypeScript. |
| [sameer/svg2gcode](https://github.com/sameer/svg2gcode) | Optional external step for plotting/cutting flat templates. MIT, Rust; does not replace 3D blade/mold CAM, stock verification or machine-specific postprocessing. |
| [svenhb/GRBL-Plotter](https://github.com/svenhb/GRBL-Plotter) | Existing external machine-control/plotting workflow. Keep machine control separate from blade CAD. Screened by repository description. |
| [golanlevin/p5-single-line-font-resources](https://github.com/golanlevin/p5-single-line-font-resources) | Potential single-line annotation/engraving fonts for templates; inspect individual font permissions before reuse. Screened by description. |
| [victorcalixto/Hippo3D](https://github.com/victorcalixto/Hippo3D) | Blender construction-plane/NURBS interaction reference; optional visualization workflow. GPL-3.0, Blender/OCCT dependencies; not a reason to replace Katana's desktop. |
| [Ocean-Industries-Concept-Lab/openbridge-webcomponents](https://github.com/Ocean-Industries-Concept-Lab/openbridge-webcomponents), [VoltAgent/awesome-design-md](https://github.com/VoltAgent/awesome-design-md) | UI organization/design references only; not rotor geometry or manufacturing functionality. Screened by descriptions. |

## Recommended implementation order

1. Finish the curved preset and make the blade controls easier to manipulate; then validate smoother root/tip surface construction.
2. Add a manufacturing model derived from the accepted blade: stock envelope, allowances, support tabs, fixture holes and setup datums.
3. Add split mold and fixture outputs with alignment features and clearance checks.
4. Produce drawing/section/template exports, BOM and revision metadata as one manufacturing package.
5. Keep CAD and parameter exports stable for the separate analysis tool and established CAM tools. Evaluate alternative kernels only against demonstrated shortcomings in the current path.

## Complete public inventory by disposition

All names below were visible in the paginated stars listing. The candidate tables above supply detailed reasoning for the selected subset; other entries received title/description screening only.

### Geometry, manufacturing and useful presentation references (15)

- OpenVSP/OpenVSP
- nTopology/Utilities-community
- mccloudaero/rotors
- ckelley2/NRT
- byuflowlab/schenk2020-rotor-geometries
- NVIDIA-Omniverse/usd-brep
- tangency-labs/solidcraft
- victorcalixto/Hippo3D
- vpalos/Krbn
- sameer/svg2gcode
- svenhb/GRBL-Plotter
- golanlevin/p5-single-line-font-resources
- Ocean-Industries-Concept-Lab/openbridge-webcomponents
- VoltAgent/awesome-design-md
- wheresryan22/anatomy (illustration reference only, not engineering drawings)

### Reserve for external rotor/aerodynamic analysis (17)

- DanIsraelMalta/Helicopter-Simulation
- ZhuangHT-1201/coaxial-rotor-cfd
- chrislupp/Bora
- TheMahaanOne/coaxial-rotor-dust
- soapmansantos/salvos-sim
- juergenhumt/RotaryWingSimGyro
- Ultravis66/Quadcopter
- SEUNGHYUN-JOO/pyhyp-rotor-overset-generator
- obook/artouste
- kumar-sumeet/HeliAeroNotes
- byuflowlab/CCBlade.jl
- byuflowlab/FLOWUnsteady
- petrobras/ross
- matsupe/SWRDC (README confirms BEMT, beam/noise models and genetic optimization)
- Howland-Lab/MITRotor
- peterdsharpe/NeuralFoil
- cayetanomarmur/NFoil

### Other analysis, simulation, controls and multidisciplinary tools (40)

Outside Katana's new scope. Some could support the separate analysis application or other projects.

- hpanchal-aero/FEA-portfolio
- ethz-asl/rotors_simulator
- cekuhnen/Slipstream
- almansurdjumabai-code/autonomous-crosswind-landing
- c4dynamics/c4dynamics
- latture/threed-beam-fea
- drlukeparry/pyccx
- mdolab/MACH-Aero
- iff-gsc/LADAC
- byu-magicc/rosplane
- archd3sai/Predictive-Maintenance-of-Aircraft-Engine
- gasgiant/Aircraft-Physics
- OpenMDAO/Aviary
- suavecode/SUAVE
- fast-aircraft-design/FAST-OAD
- nasa/T-MATS
- Brandon-Campanile/JetEngineAnalysis
- alopezrivera/huracan
- jbussemaker/OpenTurbofanArchitecting
- precise-simulation/external-grid-generators
- precise-simulation/featool-multiphysics
- jvencels/EOF-Library
- ElmerCSC/elmerfem
- idaholab/moose
- precice/su2-adapter
- precice/calculix-adapter
- precice/python-bindings
- precice/openfoam-adapter
- precice/precice
- MystranSolver/MYSTRANSolver
- AHartmaier/pyLabFEA
- gabrielrussell/OpenRadioss
- nasa/NASTRAN-93
- peer-open-source/xara
- BriefFiniteElementNet/BriefFiniteElement.Net
- AppliedMechanics-EAFIT/SolidsPy
- weihuayi/fealpy
- JSBSim-Team/jsbsim
- peterdsharpe/AeroSandbox
- OwenTWebb/slipstream

### Maritime, geospatial and sensing projects (23)

No direct blade design/manufacturing role identified from the descriptions.

- sanztheo/SeeYou
- mariokonrad/vhf-sim
- dfki-ric/uxo-dataset2024
- andreasgamborg/AutoDocking
- tayljordan/ports
- lojzezust/WaSR
- gy65896/Neptune-X
- windmar-nav/windmar-demo
- sansastra/Trajectory-Prediction
- jamalrfordii-arch/Vanguard-Map
- bborja/wasr_network
- bborja/modd
- naval-group/LOTUSim
- Syntax-Error-1337/radar
- newzealandpaul/Shipping-Lanes
- hakola/marine-traffic-modelling
- nilsbore/auvlib
- tg12/phantomtide
- jvde-github/AIS-catcher-for-Android
- genthalili/searoute-py
- Liquid-ai/Plankton
- asgaut/ilsplay
- lorandm/varta

### General development, robotics, art and other projects (27)

Potential general workflow references, but none justifies a new Katana dependency on the evidence reviewed.

- beardicus/awesome-plotters
- abey79/vsketch
- camilleroux/genart-skill
- SaimaLearnathon/embedded-system-project
- walkinglabs/learn-harness-engineering
- IVProjects/Engineering_Projects
- google/elephant-goldfish-model
- ChengminLi/AI-PCB-layout
- rust-lang/rust
- morluto/rea
- thien94/vision_to_mavros
- jose-troche/crewstrike
- henki-robotics/robotics_essentials_ros2
- Voightxyz/mavlink-bridge
- openrocket/openrocket
- RocketPy-Team/RocketPy
- FareedKhan-dev/train-llm-from-scratch
- bradrothenberg/ntop-suave (coupled analysis workflow, not selected for Katana)
- christianrauch/apriltag_ros
- Fratres-X-AI/SENTRY-Node-Mk-I
- garrytan/gstack
- AprilRobotics/apriltag-generation
- AprilRobotics/apriltag-imgs
- Source-Robotics/PAROL6-Desktop-robot-arm
- mithi/robotics-coursework
- kimsooyoung/robotics_python
- alexlib/python_examples_mechanical_engineers

One private project was screened by its visible name/description only. No direct Katana use was identified; private contents were not retrieved or copied.

## Changes completed with this review

- Added **Curved swept blade** to the desktop starting-geometry selector and CLI (`curved-swept-blade`), plus an editable sample.
- Reused the existing swept-tip study's blade geometry with single-blade placement. Preset identity is separate from geometry family; no project schema migration or new dependency is required.
- Updated the build plan, brief and design roadmap to focus on design/manufacturing and retain analysis at its existing scope.
- Windows validation: 118 application tests passed with `KATANA_REQUIRE_CAD=1` and `KATANA_UI_TESTS=1`, plus four legacy tests. This includes all-preset Gmsh 4.15.2 STEP export/readback, mounting-hole checks, desktop preset selection, units/edit/undo/cancel and project save/reopen. Native SolidWorks reception and physical manufacturing are not established by these tests.

This validation covers the curved-preset increment; it does not establish a released manufacturing workflow or acceptance of later integrations.
