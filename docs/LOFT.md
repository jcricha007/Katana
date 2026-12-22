# Editing the blade

Open **Stations → Edit planform and tip** and select a station. Type its **Station position (r/R)**, leading edge and trailing edge. Position is a fraction of span between the neighboring stations. Root and tip positions stay fixed. Enter a whole number from 2 to 8 for **Samples per interval**. Press Enter to preview the draft and **Apply to project** to record one undo step.

On the drawing, edge circles resize chord while holding the opposite edge. The middle square translates a station. Escape rolls back a drag.

Spanwise transitions control section sampling. CAD loft continuity separately controls the surface through those samples. Ruled retains the historical STEP path and geometry identity. C1 uses cubic Hermite rails with shared first derivatives. C2 uses quintics with shared first derivatives and zero second derivatives at each station. Both limit rail controls to adjacent coordinate ranges and interpolate the sampled section points with cubic chordwise curves. These continuity choices apply along the span inside each skin, excluding the end caps, trailing edge joins, bores and hub intersections. Use Solid preview for the actual skin. The fast wireframe shows the input sections.

Schema 11 stores loft_mode. Older documents open as ruled. Save a new copy for compatibility with older installations.

## Tangency and root fillets in 0.6

**C1/C2 tangent scale** multiplies the bounded chordwise and height derivatives at authored stations. A value of 1 preserves the original loft. Zero flattens those derivatives while leaving the radial parameter regular. Additional interpolation samples keep their own slopes. Ruled mode ignores the scale.

**Blade & hub → Root fillet radius** rounds both mounting-bore rims on helicopter blades. For propellers it blends the root into the cylindrical hub. Zero disables the operation. Use **Solid preview** and a checked STEP export to inspect the result. The fast preview shows section geometry. The local sweep passed at 0.15 mm on the two helicopter presets using C2 and the three propeller presets using ruled lofts. Check each new combination independently. Thin seams and oversized radii can fail.

Filleted STEP export requires the tooling extra. CadQuery checks validity and closed shells on the staged file. Only after that check, reimport permits collapsed, same-vertex OCCT trims shorter than 0.00003 mm, relative volume drift up to 0.00001 and bounds drift up to the larger of 0.0002 mm and span times 0.0000001. These are file exchange checks. Original tolerances remain in effect for unfilleted models.

### Checking a finished blade root

Build **Solid preview** after adding shoulder rounds with C1 or C2, or after adding a bore rim fillet. KATANA samples four interior parameters on each identified joint edge of the trimmed blade before placing the rotor. It compares the two surface normals and computes the change in normal curvature across the edge using each face's first and second derivatives. A tangent circular fillet can still have a curvature change.

The preview and export summaries show the largest sampled changes for the root strip and bore rim. The STEP report's `root_surface` block gives their locations in the blade frame and any unresolved samples. The two maxima can occur at different locations. A small sampled change only describes the selected seams. The shoulder cutter boundary, end caps, surface interiors and transfer to other kernels require separate checks.

For highly subdivided smooth skins the integration domain may change after trimming. When mass subtraction cannot resolve a helicopter bore, the exporter checks for a cylindrical wall and an empty axis. Recheck the bore location and fit in the receiver.
