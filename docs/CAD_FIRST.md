# CAD-first development

The next milestone is reproducible civilian reference CAD, not analysis. This round adds two independent solid generators to the existing calibration-block prototype. The desktop still shows only the block; the new solids are available through the command line.

- **RC helicopter main blade:** one symmetric synthetic blade and mounting bore. The Align HD320E is the reference for the starting envelope, not for the actual section geometry.
- **FPV tri-blade:** three instances of one synthetic blade joined to one bore-through hub. The Gemfan Hurricane 51433 establishes the class, not a reverse-engineered twist or pitch distribution. The span field is the hub axis to the tip section along the blade centerline, not a measured swept radius.

The section shapes are synthetic ellipses, joined in short loft segments. Chord and thickness controls scale those sections; span moves the outboard sections. These are CAD workflow fixtures, not templates for manufacturing or flight.

```text
python -m pip install -r requirements.txt
python -m katana_cad --preset rc-heli-blade --save-project helicopter.katana.json --step helicopter.step
python -m katana_cad --preset fpv-tri-blade --save-project tri-blade.katana.json --step tri-blade.step
python -m katana_cad --open-project tri-blade.katana.json --chord 14 --save-project tri-blade-rev2.katana.json --step tri-blade-rev2.step
```

Inputs can be in millimeters or inches. For example, add `--units in --span 12.75` for a helicopter reference blade with a 12.75 in span. Geometry and STEP are always generated in millimeters. Projects retain the preferred input unit, canonical dimensions and the schema version; existing version-1 millimeter projects still open. The calibration-block desktop also has a mm/in selector. Reopening preserves the model inputs; STEP headers written at different times may differ. Export never deliberately overwrites an existing file. CFD, loads, performance and formal Windows/SolidWorks acceptance are deferred. Next CAD work: preview the same section/solid geometry in the editor rather than drawing an independent approximation.
