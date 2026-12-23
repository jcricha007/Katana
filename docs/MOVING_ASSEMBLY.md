# Moving assembly checks

Open a mounted cyclic head or tail rotor. In **View → Linkage motion** enter either three servo angles in degrees or one slider travel in mm. **Sweep +/- travel** solves the linkage quickly. **Check moving solids** reopens the neutral assembly and checks each closed pose in a cancellable worker. Changing any input clears stale results. Select a row and a pair to see the moved component outlines and a cross at the triangle witness. **Save JSON** includes every measured pair and the sampled poses.

For a command-line run, choose a new report path each time.

```powershell
python -m katana_app motion samples/two-blade-cyclic-head.katana --inputs 5 -5 3 --steps 12 --solids --output cyclic-motion.json
python -m katana_app motion samples/tail-rotor.katana --inputs 1 --steps 12 --solids --output tail-motion.json
```

## Reading results

- Rod gap measures only the rods and mast. A closed linkage can still interfere elsewhere.
- Each solid has a stable ID from the neutral STEP. All pairs enter the bounding-box check. Candidate triangle intersections and containment are checked by CAD common volume, with a review threshold of 0.00001 mm³. A witness identifies a location on the mesh. It does not measure penetration depth.
- Neutral pairs include intentional mating surfaces. The report distinguishes new pairs, increased volumes and existing interference. Invalid intersections and unreachable poses are reported independently.
- A 12-step run checks 12 azimuths at neutral, half and full travel in both directions. A pass at those poses cannot establish clearance between them. The mesh uses 0.025 mm deflection and 0.15 radian angular settings. Small contacts can escape this screen.
- The reference is zero collective at the saved azimuth. Tail forks are fused with the hub, so the pins follow that hub while the blade and horn feather. Cyclic grips, pins and horns rotate with the blade. Links use the minimum additional twist, and the scissors use the outboard knee solution. Joint compliance, play, elastic deflection and bearing loads remain outside the model.

## Articulated hardware

Use **Hardware → Use articulated travel hardware** on a mounted tail or cyclic head. The option changes the saved CAD model, geometry revision, preview, component list, STEP and linkage study. Leave it off to reproduce the original interference cases. The articulated tail has a shared yoke with individual socket grips. Each grip, pin and horn feathers with its blade. A ball seat accommodates rod angular motion at the upper eye. The cyclic plate has additional mast relief, an open anti-rotation guide and clearance at each lower scissor pin. A separate guide limit checks the ball center against the rail faces and open end.

| Example | Signed amplitudes | Bodies | Poses checked | Poses with CAD interference |
| --- | --- | ---: | ---: | ---: |
| [Twin tail](../samples/travel/tail-rotor.katana) | 1 mm | 15 | 60 | 0 |
| [Eight-blade tail](../samples/travel/eight-blade-tail-rotor.katana) | 1 mm | 45 | 60 | 0 |
| [Cyclic head](../samples/travel/two-blade-cyclic-head.katana) | 5°, −5°, 3° | 48 | 120 | 0 |

The cyclic case used 24 azimuths. At 12 azimuths the smallest independently measured gaps were 0.259 mm at a lower scissor pin, 0.551 mm at the guide and 1.020 mm at the mast. Both tails measured about 0.050 mm between blade and pin. These are geometric checks at discrete poses. Longer travel can still fail. At 2.5 mm amplitude the eight-blade model showed contact and unreachable poses. At 11°, −11°, 8° the cyclic design requires further clearance checks.

Before manufacturing, design the spindle assembly sequence and retention, specify bearings and tolerances, check joint limits, and verify loads separately. A clearance result alone cannot establish mechanical suitability.

## Original sample findings

The two-blade tail and cyclic commands above each flagged 48 of 60 poses with nonzero interference above the threshold. The tail blade and fixed pin reached 0.227 mm³ overlap. The rotating plate and mast reached 4.411 mm³. The cyclic guide and scissor pivots also need review. At 1 mm slider amplitude with four azimuths the eight-blade tail flagged 16 of 20 poses, including a 3.579 mm³ blade and fork overlap. The original examples remain unchanged so the results can be reproduced.

## Bushed grips and continuous pair checks

Open any design under `samples/bushed`. Set the hardware stop angle to 2–45 degrees on a travel-fit head. Zero retains the original hardware. Each station has a journal sleeve, a thrust stop with paired fixed dogs, a rotating grip dog, an extended pin and a separate hex keeper. The stop setting is measured from neutral in either direction. The report lists the nominal fits, land, thrust and dog engagement, and subtracts one tolerance on each mating face. Stop margin also accounts for larger dogs.

In **View → Linkage motion** select **Continuous pair**, choose two component IDs and enter the allowed variation per face. For the tail sample run

```
python -m katana_app motion samples/bushed/tail-rotor.katana --inputs 1 --steps 12 --solids --pair spindle-stop-1 journal-bushing-1 --surface-tolerance-mm 0.01 --output tail-check.json
```

Inspect `spindle_fit`, the sampled solid results and `continuous` separately. The last check joins adjacent solved poses by relative rigid screw motion. It covers the signed input grid and the azimuth wrap. A speed bound over the moving solid's box bounds possible distance loss. If the endpoints leave insufficient margin, the checker bisects and measures the CAD gap again. Exhausted budgets, missing endpoints and contact put the pair on HOLD. Only this pair and these interpolated paths are covered. Re-solve a finer grid for strong linkage nonlinearities.

At 12 azimuths and 0.010 mm per face the stop and sleeve cleared 108 intervals each for the tail, two-blade cyclic and eight-blade tail samples. The last bound was 0.02077 mm against 0.020 mm required. Check clocking, actual bearing fits, locking, threads, mounting sequence, wear and loads independently. This is a dimensional study.
