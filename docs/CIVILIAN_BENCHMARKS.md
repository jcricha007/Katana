# Civilian CAD benchmarks

These are reference-based software fixtures, not exact aftermarket parts, manufacturing drawings, or flight-qualified designs. Record published dimensions separately from modeled assumptions. Do not infer section shapes, fillets, or twist distributions from product photos or nominal pitch.

| Fixture | Public reference | What it should test |
| --- | --- | --- |
| Hobby helicopter main blade | [Align HD320E / T-REX 450](https://shop.align.com.tw/product_info.php?language=en&products_id=5130). Align lists 325 × 32 mm, 4.7 mm thickness, a 3 mm mounting bore, and a symmetric section. | One editable blade, not a one-bladed rotor. Check that a span edit updates the wireframe and exported solid, and that the root and bore remain valid. No hub assembly in the first pass. |
| Five-inch-class FPV tri-blade | [Gemfan Hurricane 51433](https://www.gemfanhobby.com/51433-hurricane-pc-3-blade.html). A nominal 5.1-inch, three-blade commercial racing/freestyle prop. | One solid containing three equally spaced blades joined to one hub. Check the disk envelope, hub bore, and that a size edit updates all three blades. |

## Acceptance for each preset

1. Load the default and edit a dimension. The wireframe changes immediately. Invalid input leaves the last valid preview and blocks export.
2. Save and reopen the project. The parameter values, units, and reference/assumption labels match.
3. Export to STEP and open it in SolidWorks. Verify a single solid, unchanged units and intended dimensions, and no import repair needed.
4. Independently read the STEP in a CFD preprocessor and verify that an external fluid domain can be created. This is input-geometry acceptance only, not a thrust prediction or CFD validation.

Start with the single helicopter blade, then use the tri-blade to exercise hub joins and repeated geometry. Keep the calibration block as a simple export regression test.

Status: both families are available in the 0.2 desktop and command-line workflow, with station editing, project persistence, and checked STEP export. The old ellipse-based fixtures remain available through the legacy CLI. Native SolidWorks import and independent CFD intake remain separate acceptance gates; the [build plan](BUILD_PLAN.md) tracks them. Numerical hover analysis has its own assumptions and validation record in [BEMT provenance](BEMT_PROVENANCE.md).

