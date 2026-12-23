# Editable workflow examples

Use the 0.7 workbench launcher for all 14 designs. The files retain their original schemas. Edit a sample and save a copy in schema 26. Older applications cannot open that copy. Keep the original for use on earlier builds.

Try **View → Inspect components and sections** on the two-blade cyclic head. Select Blade grip 1 and Retention pin 1, isolate them and export their named STEP. Use **View → Linkage motion** for a separate signed-travel sweep. Open the three-loop example to compare the two arm profiles or export its 3 mm arm sections. On the layered swept example, create a normal thickness study and choose **View → Review latest mold or layer study**. Inspect the first row for the thinnest retained sample.

- [tail-rotor.katana](tail-rotor.katana) pairs two 95 mm blades with a collective slider and one stationary input. The full assembly exports 13 solids.
- [eight-blade-tail-rotor.katana](eight-blade-tail-rotor.katana) has eight blades at 45° spacing, a −22.5° pickup phase and 37 solids.

- [layered-swept.katana](layered-swept.katana) contains a swept blade, an illustrative core and three skin entries. Use the nonplanar review export.
- [quad-hub.katana](quad-hub.katana) includes a swept four-blade propeller, mounting boss, four bolt holes and 0.15 mm hub junction fillets.

- [two-blade-cyclic-head.katana](two-blade-cyclic-head.katana) pairs two 325 mm blades with separate grips and three servos spaced 120 degrees apart. Use **Rotor assembly > Head detail** to inspect the head. The complete rotor exports 48 solids.
- [three-blade-linked-head.katana](three-blade-linked-head.katana) pairs three curved blades with a linked head and open lower control eyes. The rotor exports 27 solids.
- [guided-three-blade-head.katana](guided-three-blade-head.katana) adds a stationary control base and two-post anti-rotation guide. The rotor exports 28 solids.

- `helicopter-blade.katana`: original single-blade example, migrated on open.
- `curved-swept-blade.katana`: selectable curved swept single blade; same local blade geometry as the swept-tip rotor study. Generic dimensions, not a calibrated photo reconstruction.
- `fpv-tri-blade.katana`: original fused propeller example, migrated on open.
- `swept-tip-rotor.katana`: swept/raked two-blade study with spanwise airfoils.
- `hardware-rotor.katana`: two rounded-tip blades, hub/fork/pin hardware, precone and 8-degree collective. Expected STEP body count: five.
- `tabulated-fpv-prop.katana`: rounded-tip fused propeller with 5-degree collective and embedded synthetic polar data. Expected STEP body count: one.
- `synthetic-linear-polars.csv`: numerical verification coefficients only, not airfoil measurements. See [polar data documentation](../docs/POLAR_DATA.md).

Open a `.katana` file in the desktop or run `python -m katana_app gui samples/hardware-rotor.katana`. The source files remain editable; STEP is a derived CAD exchange file. Use your own measured or computed section polars for engineering studies, with matched section geometry and operating ranges.
