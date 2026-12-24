# Swashplate and rotor assembly

Use the **Swashplate** and **Rotor assembly** tabs at the top of the main window. They share one draft. Each tab keeps its own camera and display mode. The blade project changes when you choose **Apply rotor assembly** or **Detach swashplate**. Applying returns to **Blade design**.

Use **Save as** on the Swashplate tab to save a standalone component. Save the project after applying to store the mounted component with the blades. If the blade design changes while an assembly draft is pending, Katana asks before discarding that draft.

## Two-blade cyclic head

Open [two-blade-cyclic-head.katana](../samples/two-blade-cyclic-head.katana) for a complete rotor with two 325 mm blades and a 42 mm root offset. **Rotor assembly > Head detail** frames the grips and links. **Fit** shows both blades. Switch to **Swashplate** to edit the mechanism. To use your own blade, select **Two-blade cyclic head** and choose **Pair with blades**. Check the dimensions and choose **Apply rotor assembly** before exporting the complete rotor from the main window.

Single-blade and two-blade projects without a mounted head start here. Three stationary servos spaced 120 degrees apart drive three control rods. Two independent pitch pickups and a pair of slotted scissors rotate with the head. The servo output axes point radially, so each arm sweeps vertically at its neutral position. The anti-rotation fork and three-armed carrier stay fixed when rotor azimuth changes.

Use the **Full head** menu beside the view controls to inspect **Ring stack**, **Pitch drive** or **Servo bank**. Each selection fits that group to the viewport. **Pair with blades**, **Apply rotor assembly** and **Export plate STEP** always use the complete model. Switch to **Surface** to see the slots and bearing shoulders. Wireframe follows the active theme.

| Control | Default | What changes |
| --- | ---: | --- |
| Servo arm length | 18 mm | Tangential distance from output axis to lower eye center. The case and its mount move with the shaft. |
| Servo case width, depth, height | 20, 21, 32 mm | Body envelope along the tangent, radius and mast. The cover, flange and fasteners extend beyond the case. |
| Control rod diameter | 2.5 mm | Rod stock and adjustment flats between the socket shoulders. |
| Control circle diameter | 58 mm | Three lower pickups, links and their servo positions. |
| Pitch circle diameter | 60 mm | Opposing upper pickups and slotted links. |
| Mast and bore diameters | 8 and 8.3 mm | Shaft, bearing and gimbal opening. Existing grip hardware must clear the shaft. |

The standalone STEP contains 40 bodies. The paired rotor replaces the display yoke with a spindle yoke, two separate bored grips, two pitch horns, two blades and two socket-head retention pins for 48 bodies. The spindles align with the blade pitch axes. Each horn meets the underside of its own grip and the two ball centers sit 180 degrees apart. **Blade design > Hardware** controls the grip width, gap, plate thickness, bore and pin clearances. Use **Solid preview** to see the machined pockets, bores and sockets.

The horns adapt to the current blade pose. Each export describes one static pose. The model does not solve servo travel, linkage motion, bearing retention or strength. Check physical fits separately.

The reference photos guided the slotted arms and pivots. The [SAB Goblin 700 manual, chapter 8](https://sabitaly.ams3.digitaloceanspaces.com/media/wI8BUYKylB4mGN7bfpPfDMjmlLzh5pK3rd0L0y3p.pdf#page=18) informed the three-servo arrangement and 18 mm arm choice. The [TRON 7.0 Advance manual, page 13](https://tronhelicopters.com/wp-content/uploads/2024/04/1.0.4_manual_tron_7.0_ADVANCE.pdf#page=13) informed the pivot and bearing details. The case, fasteners, clearances and support dimensions are editable design assumptions or simplified representations.

The new component uses format 5. This build saves projects in schema 23. Older projects retain their stored geometry. Save a separate copy to keep using an earlier build.

## Two-blade servo head

The earlier **Two-blade servo head** preset remains available for comparison. Existing mounted heads reopen with their saved settings. Choose **Pair with blades**, then **Head detail** to inspect the links against your grips. Use **Blade design > Hardware** to adjust the grips, shaft bore and pins in the main window.

Two opposing pitch links and two drive scissors rotate with the yoke. Three control links, servo cases, arms and the guide stay in the stationary frame. The servo cases are 22 mm high by default (14 to 36 mm). The arm length is 13 mm from spindle to ball center (10 to 22 mm). These are editable concept dimensions inferred from the layout in the reference photos. The model represents a static neutral pose. Servo travel, loads and physical fit are unverified.

The standalone STEP has 29 bodies. In the paired rotor, the project's hub and grips replace the display yoke. Two pitch horns, two blades and two pins complete the 35-body assembly. The standalone component uses format 4.

## Three-blade linked head

For a complete example, open [three-blade-linked-head.katana](../samples/three-blade-linked-head.katana). It uses three copies of the curved swept blade. To try another blade, open its helicopter project, choose **Swashplate** and select **Three-blade linked head**. This preset appears automatically on projects with at least three blades and no mounted plate.

1. Inspect the mast, gimbal, rotating and stationary plates, bearing envelope, pitch and control links, drive collar and two-link scissor. Edit the dimensions in the current display units. Link lengths run between the centers of the eyes.
2. Choose **Pair with blades**. Check the three blade positions, root offset and center drop. **Head detail** fits the mechanism in the viewport. **Fit** restores the whole rotor.
3. Choose **Apply rotor assembly**. Applying this preset adds a hub and grips if the blade project has none. Existing hardware stays in place and must accommodate the mast. Use **Hub and grips** on the Blade design tab to adjust it.
4. Choose **Solid preview** to check solid intersections. **Export plate STEP** in the editor produces 17 bodies. **Export STEP** in the main window includes the three blades, hub with forks, three retention pins and three pitch horns for 27 bodies.
5. Save the main project to embed the component and its placement. **Detach swashplate** keeps the blades and hub settings. Use undo to reverse the entire pairing operation.

### Reference dimensions

This is a KATANA reconstruction based on the supplied prints of Amphitrite's [three-blade display mechanism](https://makerworld.com/en/models/3357027-helicopter-3-blade-swashplate-model-fullyprintable#profileId-3816181) and photographs of a rotor head. The independent STL files are in print positions. Their coordinates do not establish assembly transforms. No downloaded meshes or photos are needed to open this example.

The reference measurements assume millimeters. Rounded values come from fitting circles, spheres and eye centers to the supplied meshes.

| Feature | Preset value | Basis |
| --- | --- | --- |
| Mast | 7 mm diameter, 118.4 mm length | Plain shaft section and overall length of part 12 |
| Gimbal | 23.06 mm sphere, 7.3 mm bore | Sphere and narrow bore section of part 14 |
| Plate body | 30 mm diameter | Outside wall of part 11 |
| Pitch and control circles | 57 mm and 55 mm | Three primary ball centers on each of parts 13 and 11 |
| Pickup balls | 5.5 mm diameter | Main ball fits on both plates |
| Upper and lower links | 36 mm and 40.35 mm | Approximate socket center distances on parts 23 and 22 |
| Pickup spacing and phase | 13 mm vertical spacing, -35 degrees pitch, 0 degrees control | Estimated neutral pose |
| Root offset and center drop | 42 mm and 53.5 mm | Initial placement for the KATANA grip geometry |

Each main pattern has three positions at 120-degree intervals. Angles start on +Y and turn about +Z. The upper arms and drive scissor follow rotor azimuth. The lower pickups remain in the stationary frame. Positive center drop runs down from the rotor plane to the midpoint between pickup planes.

This static model uses simplified arms, socket cuts, a plain mast, a bearing envelope and KATANA grip hardware. The pitch horn posts adapt to the posed grip faces. The lower control eyes are open for an external interface. Servo bodies, the print stand, gears, rack drive, detailed fasteners, internal bearing elements and snap-fit features are excluded. KATANA does not solve cyclic motion, travel, assembly sequence or physical fits. The display geometry has no flight or manufacturing qualification.

## Guided three-blade head

Open [guided-three-blade-head.katana](../samples/guided-three-blade-head.katana) or select **Guided three-blade head** in **Swashplate**. Choose **Pair with blades**, then **Head detail** to inspect the stationary interfaces. Apply the rotor and use **Solid preview** to check the actual cuts and intersections.

The new preset adds one continuous stationary base. Three outboard posts hold the lower balls at the control eye centers. Two vertical posts flank the 6 mm anti-rotation pickup. Changing control phase turns all five posts together. Changing rotor azimuth leaves them fixed. The component exports 18 solids and the sample rotor exports 28.

| Dimension | Default | Editable range |
| --- | --- | --- |
| Base thickness | 5 mm | 3 to 12 mm |
| Guide gap per side | 0.25 mm | 0.05 to 1.5 mm |

The default clear opening between the two 4 mm guide posts is 6.5 mm. The deck sits 9 mm below the lower eye centers. The mounting circle radius equals half the control circle diameter plus 7 mm. Three 3.5 mm through holes sit 30 degrees ahead of the control posts on that circle. The base extends another 5 mm beyond the mounting circle.

These dimensions are assumptions for a static display. The base fixes the lower ball centers. Servo motion, travel, assembly sequence, tolerances and fit have no physical validation. Use the original open-eye preset for external controls.

Guided components use swashplate format 3. This build reads the previous components and projects without adding a base. Save a separate copy if you need to reopen the original in an older build.

## Custom concentric rings

Select **Custom** or **New** for a blank three-body design. Enter four concentric diameters, from shaft bore to overall diameter, and a common stack height. Each pickup pattern supports 2 to 8 equally spaced through holes. Circle diameters go through the hole centers. The patterns must leave material between holes and at both ring edges.

Use one rotating pickup per helicopter blade. Existing multi-blade projects retain their count for custom rings. The radial offset from the shaft axis to each blade root must be at least the reference hub radius. Optional hub and grip hardware can be added in **Blade design > Hardware**.

## Files and inspection

**Save as** in the editor writes an independent component with canonical lengths in millimeters and angles in degrees. The component excludes blade data and rotor placement. Both the original ring files and linked head files can be reopened with **Open** in the editor.

The fast preview shows construction geometry. Solid preview performs boolean cuts and checks for intersecting parts. The STEP writer reads each file back and compares body count, bounds and volumes before publishing.
