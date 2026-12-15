# Swashplate and rotor assembly

Open **Swashplate** in the workspace rail to design a reusable component. **Rotor assembly** opens the same editor on the placement tab. Switching tabs keeps the current edits.

## Create a swashplate

1. Choose **New** for a blank component or **Open** for a saved `.swashplate` file. The initial catalog contains only **Custom**.
2. Name the part and enter its four concentric diameters, from shaft bore out to overall diameter. Set a common stack height. All lengths use the main window's display units.
3. Enter the pitch and servo patterns. Each circle diameter passes through the hole centers. Each pattern has 2 to 8 equally spaced through holes. Both patterns must leave material between holes and at the ring edges.
4. Use **Save as** for an editable component. **Export plate STEP** produces three coaxial solids centered at the origin. It includes the rotating ring, the bearing envelope between the rings, and the stationary ring.

The component file stores millimeters and degrees. It excludes the blade design and mounting position. Opening a component in the editor leaves the active project unchanged until you apply it.

## Pair with blades

1. Open a conventional or curved helicopter blade project. Select **Rotor assembly** and open a component, or choose **Pair with blades** after designing one.
2. Confirm the blade count. A single blade repeats once per rotating pitch pickup. Existing multi-blade projects retain their count and must match the pickup pattern.
3. Enter the radial offset from the shaft axis to each blade root. It must be at least the reference hub radius. Enter a positive center drop, measured along negative Z from the rotor plane to the swashplate midplane.
4. Choose **Apply rotor assembly**. Run **Solid preview** to check the holes and part intersections. Add optional hub and grip hardware in **Blade & hub**. Check again after editing.
5. Save the main `.katana` project to embed the swashplate and placement. **Export STEP** in the main window exports all the parts together. **Detach swashplate** keeps the blades and hub settings intact. Undo and redo cover both operations.

Phase is measured from +Y about +Z. Only the pitch pattern follows rotor azimuth. The servo pattern stays in the stationary frame. When hub hardware is enabled the swashplate bore must accommodate its nominal shaft bore.

## Geometry limits

The current layout is static and level. The bearing envelope occupies the radial space between rings. Bearing internals, fits, shaft, ball joints, links, servo arms and motion are outside this model. The fast preview draws pickup outlines. The CAD kernel cuts the actual bores, checks for intersecting solids and reads STEP back to verify body count, bounds and volume. These checks do not qualify an assembly for use.
