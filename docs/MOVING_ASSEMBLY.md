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

## Sample findings

The two-blade tail and cyclic commands above each flagged 48 of 60 poses with nonzero interference above the threshold. The tail blade and fixed pin reached 0.227 mm³ overlap. The rotating plate and mast reached 4.411 mm³. The cyclic guide and scissor pivots also need review. At 1 mm slider amplitude with four azimuths the eight-blade tail flagged 16 of 20 poses, including a 3.579 mm³ blade and fork overlap. The original examples remain unchanged so the results can be reproduced.
