# Design and manufacturing integration acceptance

Validated December 9, 2026 for the PR #13–#17 stack. This records software and interchange checks; it is not approval of a blade design or manufacturing process.

| Increment | Accepted evidence | Remaining boundary |
| --- | --- | --- |
| Curved default | Preset/sample identity, native CAD, desktop editing, confirmed airfoil replacement and undo | Illustrative geometry, not a calibrated commercial-blade replica |
| OpenVSP | 13 mapping/contract tests; five native OpenVSP 3.53.1 saved-model reconstruction/readback cases | Native test used AngelScript; direct Python binding loading remains untested because installed bindings require Python 3.11 and KATANA uses 3.12 |
| Manufacturing | 11 native tests, including cambered/legacy/rounded/custom profiles, extreme pose and stock margins, solid containment, template dimensions, XML validity and failure cleanup | Single blade; rectangular stock and construction templates, not molds, fixtures or CAM |
| nTop handoff | All five default exported headerless profiles accepted by nTop Automate 6.5.3; exact input hashes, XY planes and mm scaling checked | Notebook splines slightly overshoot sampled bounds; full blade reconstruction and CAD equality are not established |
| USD handoff | Native STEP/BREP readback and converter/validator contract, failure, timeout, snapshot and publication tests | NVIDIA converter/validator and Python `pxr` unavailable locally; live USD conversion remains untested |
| Reference inspection | 20 geometry tests and 8 desktop/report tests, including explicit STEP units, malformed inputs, source snapshots and kernel cleanup | Supported embedded HEADER/DATA STEP subset; no full EXPRESS validation, registration or mesh repair |

The full isolated Windows suite passed 199 application tests plus four legacy CAD tests. A wheel built from the same isolated source passed 14 external CLI/worker commands, including new bundle exports, manifest checksums, refusal to replace outputs and STEP reference comparison. The isolation excludes unrelated concurrent branding edits.

`scripts/Check-Distribution.py` can exercise either a separately installed Python package or a frozen executable from a new output folder:

```powershell
python scripts/Check-Distribution.py --python C:\path\python.exe --output C:\checks\katana-wheel
python scripts/Check-Distribution.py --executable C:\path\Katana.exe --output C:\checks\katana-frozen
```

The script clears incidental `PYTHONPATH`, works outside the checkout, captures stdout/stderr and writes an `acceptance.json` result. An explicit `--package-root` supports an isolated `pip --target` installation. CI runs the installed-wheel check on Windows and Linux. Pull requests also build the Windows executable and run the same checks through its frozen worker entrypoint; its artifact includes `acceptance.json`. Consult the corresponding CI run for the exact tested commit and artifact.

Repeat native OpenVSP checks using `scripts/openvsp_acceptance.py`; see [OpenVSP exchange](OPENVSP_EXCHANGE.md). Native acceptance covered a straight datum blade, the three presets and a changed-axis/camber/collective case. The straight blade envelope matched the requested 325 mm span and chord datum within an absolute 0.02 mm tolerance. The check writes `.vsp3` files, readback evidence and hashes without running a solver.

The nTop test used the public CSV-airfoil notebook blob `7b9b22398ec0c15bdb8d8b33498ff9269d389c9d` with only its input path changed. The notebook bytes had SHA-256 `31368950d057de893ed08efc60cd6124d17cfc23f90458db3df656c55a9a484a`. Exact exporter files were used without stripping or adapting their contents. See [CAD handoff](CAD_HANDOFF.md) for the tested point-list format and receiver limitations.

No receiver is run automatically during package export. A new bundle records its own receiver acceptance as `not_run`; these representative checks must not be mistaken for per-design downstream validation. Existing numerical analysis remains unchanged.
