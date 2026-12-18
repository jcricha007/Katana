# Editing the blade

Open Stations > Edit planform and tip. Edge circles resize chord while holding the opposite edge. The middle square translates a station. Root and tip positions stay fixed along the span. Escape rolls back a drag. Apply records the whole draft in undo history.

Spanwise transitions control section sampling. CAD loft continuity separately controls the surface through those samples. Ruled retains the historical STEP path and geometry identity. C1 uses cubic Hermite rails with shared first derivatives. C2 uses quintics with shared first derivatives and zero second derivatives at each station. Both limit rail controls to adjacent coordinate ranges and interpolate the sampled section points with cubic chordwise curves. These continuity choices apply along the span inside each skin, excluding the end caps, trailing edge joins, bores and hub intersections. Use Solid preview for the actual skin. The fast wireframe shows the input sections.

Schema 11 stores loft_mode. Older documents open as ruled. Save a new copy for compatibility with older installations.
