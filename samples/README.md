# Editable workflow examples

- `helicopter-blade.katana`: original single-blade example, migrated on open.
- `curved-swept-blade.katana`: selectable curved swept single blade; same local blade geometry as the swept-tip rotor study. Generic dimensions, not a calibrated photo reconstruction.
- `fpv-tri-blade.katana`: original fused propeller example, migrated on open.
- `swept-tip-rotor.katana`: swept/raked two-blade study with spanwise airfoils.
- `hardware-rotor.katana`: two rounded-tip blades, hub/fork/pin hardware, precone and 8-degree collective. Expected STEP body count: five.
- `tabulated-fpv-prop.katana`: rounded-tip fused propeller with 5-degree collective and embedded synthetic polar data. Expected STEP body count: one.
- `synthetic-linear-polars.csv`: numerical verification coefficients only, not airfoil measurements. See [polar data documentation](../docs/POLAR_DATA.md).

Open a `.katana` file in the desktop or run `python -m katana_app gui samples/hardware-rotor.katana`. The source files remain editable; STEP is a derived CAD exchange file. Use your own measured or computed section polars for engineering studies, with matched section geometry and operating ranges.
