# Katana

Standalone prototype for a HELIX-style parametric CAD workflow. The first editable shape is a rectangular, non-flight calibration block.

- Open **Katana** with `python katana.py` (requires Python with Tk).
- Edit the three dimensions in millimeters. Left-drag pans, right-drag orbits, and the mouse wheel zooms.
- Optional STEP export: install the pinned Gmsh dependency in your environment with `python -m pip install -r requirements.txt`. Then choose **Export STEP** or use the headless command below.
- Run local checks with `python -m unittest -v`. The STEP test skips if Gmsh cannot load; a skip is not export acceptance.

```text
python katana.py --step "calibration block.step" --length 100 --width 60 --height 30
```

The output is checked by reimport into a fresh OpenCASCADE model. Native SolidWorks import and CFD preprocessing are distinct acceptance steps; see the [build plan](docs/BUILD_PLAN.md).
