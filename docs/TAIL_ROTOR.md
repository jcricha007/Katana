# Tail rotor design

Select **Tail rotor** to inspect the starter without changing your open project. Choose **New tail rotor** to start editing, or use **Starting geometry → Tail rotor** in Blade design. The usual save prompt protects the current project. Opening a saved tail rotor selects its workspace automatically.

On Windows, [Launch-Katana-Tail-Rotor.cmd](../Launch-Katana-Tail-Rotor.cmd) starts a fresh design using the standard Katana launcher. The first run sets up the local Python environment.

## Tail rotor blades

The starter has two 95 mm blades, an 18 mm radial root offset and six stations. The nominal tip radius is 113 mm. Type a whole number from 2 to 8 in **Blades per shaft** above either section. Press Enter or pause briefly to update the design. The viewport fits the new layout and shows the angular spacing. Each blade gets a grip, retention pin, pitch link, horn and rotating pickup.

The standard pickup phase is −40° for two to four blades. For five to eight blades, the editor places each pickup halfway toward the preceding blade to leave room for adjacent horns. Changing blade count preserves a custom phase. Use **Solid preview** to check for interference after changing the phase or dimensions.

Change **Bore rim fillet** and **Shoulder radius** in the blade geometry fields. Select a station to edit its chord, thickness ratio, twist, sweep or height. **Planform** and **Airfoil profiles** open the same tools as Blade design.

Use **Blade design → Hardware** for grip and pin dimensions and the [mounted clearance table](BLADE_DESIGN.md#mounted-blades-and-clearances). Return to **Tail rotor** for the assembled view. The separate main-rotor Swashplate and Rotor assembly tabs are disabled while a tail slider is mounted.

For a **Continuous mold withdrawal study**, the desktop and CLI start the mounted tail at 0.045 mm total chord relief. The desktop remembers its last tail settings independently of main blade settings. CLI example using the original assembly as input and a new folder for the study

```powershell
python -m katana_app mold-sweep samples/tail-rotor.katana --blade-only --output tail-study
```

## Control & swashplate

The rotating sleeve carries one pickup per blade. A bearing separates it from the stationary collar and its single control eye. **Center drop** measures from the rotor plane to the collar center. Increasing it lengthens the modeled links. The displayed length runs between eye centers. Angles start on +Y and turn about the local +Z shaft. Change rotor azimuth to see the pickups rotate while the input stays fixed.

The **Under hub** view looks up at the linkage so the blades leave the controls visible. **Control detail** fits the shaft and linkage. **Fit** restores the full assembly. **Solid preview** checks the actual bores, unions and body intersections at the chosen pose. Lengths display in mm or inches and save in mm. Use **Save** to retain both sections in a schema 25 project. Older projects migrate on open. Use **Save As** to keep a copy for older versions.

| Command | STEP output for the starter |
| --- | --- |
| Export blade STEP | One blade at the local root with the selected collective |
| Export slider STEP | Four bodies centered on the collar, including a short shaft, sleeve with pickups, bearing and control collar |
| Export STEP in the header | 13 bodies including the hub with grips, retention pins, both blades, full shaft, slider, links and horns |

The starter dimensions are illustrative. Collective poses the blades and grips, and the horn posts adapt to the pose. The slider position is independent of pitch. This static CAD model does not solve actuator travel, bearing internals, dynamics, loads or flight suitability.

To open a new unsaved design or generate a project from the command line, run either command from the repository folder.

```powershell
python -m katana_app gui --preset tail-rotor
python -m katana_app sample --preset tail-rotor --output my-tail.katana
```
