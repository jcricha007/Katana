# Blade tooling and manufacturing review

Install with Python 3.12 and pip install ".[tooling]" or use the Windows launcher. CAD-only installs retain the earlier manufacturing command. Select one helicopter blade with grip hardware disabled. The project stays editable. Tool dimensions are independent of the design, shown in the current display units and captured in millimetres.

## Try the two routes

From a checkout with the tooling environment active:

~~~powershell
python -m katana_app sample --preset rc-heli-blade --output straight.katana
python -m katana_app release-mold straight.katana --output straight-review
python -m katana_app verify-release straight-review
python -m katana_app sample --preset curved-swept-blade --output swept.katana
python -m katana_app release swept.katana --output swept-review --allowance-mm 0.75
python -m katana_app verify-release swept-review
~~~

Use a fresh destination for each run. In the desktop, select the same operations under CAD & manufacturing or Export. The original manufacturing command still produces construction templates and rectangular stock only.

| Command | Purpose and checks |
| --- | --- |
| blank | Intersect three convex prisms using 24 support directions per view. Read back the finished solid, blank and raw stock. Check nesting by Boolean subtraction and minimum shell distance. The allowance is a minimum, with extra material across recesses and the bore. |
| mold | Split at blade-local Z=0. The two flanges use a three-hole pattern and removable nominal bore core. Check mating plane, overlap and pulls at 5%, 25%, 50% and 100% of blade height. The conventional blade passes. The swept example has an undercut and is rejected. Discrete samples cannot guarantee continuous release. |
| fixture | A base, sacrificial tabbed carrier and removable guide share two locating holes. The guide uses the root bore axis. Check collisions, carrier containment and the drilling path. Use the manifest carrier stock dimensions for this route. External clamps, dowels and fits require selection. |
| drawing | A3 PDF/SVG with plan, side and three physical sections. DXF section loops use millimetres at 1:1 with a separate layer for each cut. Sheet X translations are recorded in the manifest. The root cut intersects the through hole. Check the 100 mm bar after printing. |
| release | Combine blank, fixture, drawings, project snapshot, original construction profiles, hole table, inspection worksheet and BOM. |
| release-mold | Include the split mold and core as well. Any failed check stops the entire export. |
| verify-release | Recheck expected filenames, lengths, hashes, geometry and pose against the project snapshot. This detects changes against the included manifest. It is not a digital signature. |

The manifest setup stores the blade-local origin and unit basis in STEP coordinates. All tooling shares the finished pose. Construction profiles are untwisted, unlike the physical cuts. The sheet tolerance is an editable proposal. Copy the inspection worksheet elsewhere before entering measurements. Review materials, stock alternatives, tool access, mold process compensation, inspection criteria and safety before any shop release. No cutting paths are generated.

## Receiver and distribution checks

On Windows, open SolidWorks, finish sign-in, then run the following from the checkout in Windows PowerShell 5.1. The script uses an existing COM session and unique sample filenames. It checks one solid, runs the native body check and writes a separate STEP. The comparison checks the bore diameter, envelope drift up to 0.02 mm and relative volume drift up to 0.01%. These are exchange checks, not part tolerances.

~~~powershell
.\scripts\Check-SolidWorks.ps1 -Python .\.venv\Scripts\python.exe
~~~

The optional -PrepareOnly switch compares each original file with itself and records prepared status. It cannot establish a receiver pass. Review any repair prompts independently. For distribution tests, use scripts/Check-Distribution.py with --tooling and either --python or --executable, plus --output pointing to a new folder. The Windows build runs this automatically. A local isolated environment does not establish clean-machine or signed-installer acceptance.
