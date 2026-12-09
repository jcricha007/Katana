# CAD-first development

The first useful release is a repeatable desktop CAD workflow. The 0.2 foundation connects blade projects, station editing, imperial/metric input, inspection views, project history, and STEP generation. Preliminary analysis and CFD exchange use the same accepted model.

## Geometry examples

- **RC helicopter main blade:** a single airfoil-based blade with an editable root bore. The Align HD320E establishes the starting envelope, not an exact section or root reproduction.
- **Curved swept blade:** a 325 mm single blade using the existing generic swept-tip study's curved outer stations, changing chord, blended camber and angled termination. Available in Starting geometry and the CLI as `curved-swept-blade`.
- **FPV propeller:** repeated instances of one blade joined to a bore-through hub. The Gemfan Hurricane 51433 establishes the dimensional class, not a reverse-engineered twist or pitch distribution.

Each station defines radial fraction, chord, twist, thickness ratio, sweep, and dihedral. The default section uses sampled NACA 0012 coordinates; a normalized Selig-order DAT outline can replace it. These sampled outlines form closed polygon wires for the native ruled loft. This explicit approximation is reproducible and shared by the fast preview and CAD path.

The span field specifies the distance to the tip station along the blade radial direction. Swept or twisted surfaces can extend beyond a nominal centerline envelope, so the measured CAD bounds remain part of export verification.

## Current commands

```text
python -m pip install ".[cad]"
python -m katana_app
python -m katana_app sample --preset rc-heli-blade --output helicopter.katana
python -m katana_app sample --preset fpv-tri-blade --output propeller.katana
python -m katana_app export propeller.katana --step propeller.step
```

Edit the samples in the desktop, including their station tables, and use Save As for design variants. The project file embeds the accepted airfoil and station data.

Legacy `python -m katana_cad` commands remain available for the original version-1/2 synthetic-ellipse fixtures. New work should use the desktop and `katana_app` command line. Legacy files migrate into the new schema, which records the preserved fixture section where needed instead of silently treating it as a new airfoil design.

## Reproducibility and acceptance

Geometry is canonical in millimeters; the project retains mm/in display preference. Changing units affects displayed values without rescaling the design. Reopening reproduces the accepted inputs; STEP headers can differ between exports, so reproducibility is checked by geometry rather than byte equality.

Before publishing a new STEP file, Katana reimports staged output and checks solid count, bounds, and volume. Those checks are distinct from independent SolidWorks import and downstream CFD geometry acceptance. The fast viewer's hub and bore outlines communicate intent; use native CAD inspection and export checks to assess the completed solid.

See [BUILD_PLAN.md](BUILD_PLAN.md) for release gates and [ARCHITECTURE.md](ARCHITECTURE.md) for the canonical model and worker boundaries.

