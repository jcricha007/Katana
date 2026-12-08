# Blade design upgrades

## Planform and tip

Open **Stations > Edit planform and tip**. Leading/trailing-edge X coordinates update the same chord and quarter-chord sweep values used by the ordinary station editor. Positive X runs from leading to trailing edge. These are untwisted construction coordinates; the 3D top view also reflects section twist and thickness. Lengths follow the project display units.

Linear mode preserves explicit kinks. Smooth mode uses shape-preserving cubic laws for chord, thickness ratio, twist, sweep and height, sampled at 2–8 subdivisions per station interval. CAD remains a ruled loft through those samples; this is not a curvature-continuous surface guarantee. Increase sampling and compare exported geometry when convergence matters.

Tip rake shears the outermost control interval into an angled termination. The longest tip edge remains at the specified span. The model rejects rake that folds back through the preceding station. Positive rake shortens the leading-edge side; negative rake shortens the trailing-edge side. Legacy analytic ellipse models must first receive a coordinate airfoil to enable rake.

Drafts validate before acceptance and become one undo step. Saving uses schema 4; schemas 1–3 migrate without changing their default geometry or historical geometry hash. Smooth chord/twist samples also feed hover BEMT. BEMT still ignores sweep, height and tip rake; the result warnings identify these limitations.

Validation: numeric edge conversions, monotonic interpolation bounds, radial ordering, native Tk editing in inches, undo and invalid-input retention, and swept/raked STEP closure/volume readback.

## Remaining design roadmap

- Spanwise airfoil assignment and consistent section topology.
- Rotor assembly placement, construction/feather axes and precone.
- Scaled/rotated image references, draggable curves and independent per-transition continuity.
- Rounded/custom tip caps, root grips, bolt patterns and fillets.
- Collective pose carried through every CAD and CFD export.
- Reynolds/Mach-dependent measured or computed polars, then numerical and CFD validation campaigns.
