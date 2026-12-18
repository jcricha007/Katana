"""Native Tk workflow checks; opt in with KATANA_UI_TESTS=1 on a desktop."""
from dataclasses import replace
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch, call

from katana_app.model import Project, OperatingPoint
from katana_app.session import Document
from katana_app.ui import KatanaWindow, ManufacturingOptionsDialog


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Set KATANA_UI_TESTS=1 for native Tk checks")
class DesktopWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="katana-ui-test-")
        self.environment = patch.dict(os.environ, {"KATANA_STATE_DIR": self.folder.name})
        self.environment.start()
        self.root = tk.Tk()
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda kind, value, traceback: self.errors.append(value)
        self.app = KatanaWindow(self.root)
        self.root.update()

    def tearDown(self):
        self.app.close()
        self.root.destroy()
        self.environment.stop()
        self.folder.cleanup()
        self.assertEqual(self.errors, [], "Tk callbacks must not raise exceptions")

    def test_opening_desktop_has_shared_blade_preview_and_wireframe(self):
        self.assertGreater(len(self.app.viewport.vertices), 100)
        self.assertFalse(self.app.viewport.shaded)
        self.assertEqual(len(self.app.station_table.get_children()), len(self.app.document.project.stations))
        self.assertIn("Section preview", self.app.geometry_note.get())

    def test_motion_batches_events_then_restores_full_quality(self):
        view = self.app.viewport
        with patch.object(view, "winfo_width", return_value=700), \
                patch.object(view, "winfo_height", return_value=460), \
                patch.object(view, "_paint", wraps=view._paint) as paint:
            for i in range(1, 6):
                view._orbit(SimpleNamespace(x=i, y=i))
            view._wheel(SimpleNamespace(x=350, y=230, delta=120))
            self.root.update_idletasks()
            self.assertEqual(paint.call_args_list, [call(interactive=True)])
            camera = view.camera
            self.root.after(220, self.root.quit)
            self.root.mainloop()
            self.assertEqual(paint.call_args_list, [call(interactive=True), call(interactive=False)])
            self.assertEqual(view.camera, camera)
            self.assertIsNone(view._settle)
            view._orbit(SimpleNamespace(x=10, y=10))
            view.fit()
            self.assertIsNone(view._timer)
            self.assertIsNone(view._settle)

    def test_pan_translates_complete_image_and_rebuilds_grid_or_clipped_views(self):
        view = self.app.viewport
        with patch.object(view, "winfo_width", return_value=700), \
                patch.object(view, "winfo_height", return_value=460):
            view.fit()
            image = view._image
            x, y = view.coords("model")
            cube = view.bbox("cube")
            view._pan(SimpleNamespace(x=19, y=-7))
            self.root.update_idletasks()
            self.assertIs(view._image, image)
            self.assertEqual(view.coords("model"), [x + 19, y - 7])
            self.assertEqual(view.bbox("cube"), cube)
            for grid, zoom in ((True, 1), (False, 2)):
                view.grid_visible.set(grid)
                view.zoom = zoom
                view.draw()
                image = view._image
                view._pan(SimpleNamespace(x=view._anchor[0] + 10, y=0))
                self.root.update_idletasks()
                self.assertIsNot(view._image, image)

    def test_wire_paths_preserve_every_edge_without_connecting_components(self):
        view = self.app.viewport
        edges = [(0, 1), (1, 2), (2, 0), (3, 4), (5, 4)]
        view.set_geometry([(i, 0, 0) for i in range(6)], edges)
        self.assertEqual(view._paths, [[0, 1, 2, 0], [3, 4], [5, 4]])
        view.set_geometry([], [])
        self.assertEqual(view._paths, [])

    def test_design_package_selection_exports_captured_geometry(self):
        target = Path(self.folder.name) / "openvsp"
        original = self.app.document.project
        self.assertTrue(self.app.export_design_package("openvsp", target))
        self._wait_worker()
        self.assertTrue(target.is_dir(), self.app.status.get())
        self.assertIn("OpenVSP blade exchange created", self.app.status.get())
        self.assertEqual(self.app.document.project, original)

    def test_reference_inspection_is_read_only_and_shows_captured_units(self):
        from tests.test_reference_geometry import binary_stl, cube_triangles
        source = Path(self.folder.name) / "cube.stl"
        payload = binary_stl(cube_triangles())
        source.write_bytes(payload)
        original = self.app.document.project
        with patch("katana_app.reference_inspector.show_reference_report") as show:
            self.assertTrue(self.app.inspect_reference(source, units="in"))
            self._wait_worker()
        report = show.call_args.args[1]
        self.assertEqual(report["extents_mm"], [25.4] * 3)
        self.assertEqual(report["comparison"]["geometry_hash"], original.geometry_hash())
        self.assertEqual(self.app.document.project, original)
        self.assertEqual(source.read_bytes(), payload)
        self.assertIn("Reference inspection complete", self.app.status.get())

    def test_reference_cancel_and_changed_collective_do_not_show_wrong_comparison(self):
        from tests.test_reference_geometry import binary_stl, cube_triangles
        with patch("katana_app.reference_inspector.choose_reference_request", return_value=None):
            self.assertFalse(self.app.inspect_reference())
        self.assertFalse(self.app.jobs.busy)
        source = Path(self.folder.name) / "cube.stl"
        source.write_bytes(binary_stl(cube_triangles()))
        with patch("katana_app.reference_inspector.show_reference_report") as show:
            self.assertTrue(self.app.inspect_reference(source, units="mm"))
            self.app.document.operating_point = replace(self.app.document.operating_point, collective_deg=6)
            self._wait_worker()
        show.assert_not_called()
        self.assertIn("earlier design", self.app.status.get())

    def _when_manufacturing_dialog_opens(self, action):
        def interact():
            dialog = next(widget for widget in self.root.winfo_children()
                          if isinstance(widget, ManufacturingOptionsDialog))
            try:
                action(dialog)
            except Exception:
                dialog.cancel()
                raise
        self.root.after(40, interact)

    def test_manufacturing_dialog_converts_inches_and_rejects_invalid_values(self):
        from katana_app.manufacturing import ManufacturingOptions
        def enter(dialog):
            self.assertEqual(dialog.units, "in")
            self.assertAlmostEqual(float(dialog.variables["stock_margin_mm"].get()), 3/25.4)
            dialog.variables["stock_margin_mm"].set("nan")
            self.assertFalse(dialog.validate())
            dialog.variables["stock_margin_mm"].set("0.125")
            dialog.variables["template_spacing_mm"].set("0.5")
            dialog.variables["template_width_mm"].set("8.5")
            dialog.ok()
        with patch("katana_app.ui.messagebox.showerror") as error:
            self._when_manufacturing_dialog_opens(enter)
            result = ManufacturingOptionsDialog(self.root, "in").result
        error.assert_called_once()
        self.assertIsInstance(result, ManufacturingOptions)
        self.assertAlmostEqual(result.stock_margin_mm, 3.175)
        self.assertAlmostEqual(result.template_spacing_mm, 12.7)
        self.assertAlmostEqual(result.template_width_mm, 215.9)
        self._when_manufacturing_dialog_opens(lambda dialog: dialog.ok())
        unchanged = ManufacturingOptionsDialog(self.root, "in").result
        self.assertEqual(unchanged, ManufacturingOptions())

    def test_manufacturing_dialog_cancel_starts_no_job_or_folder_selection(self):
        original = self.app.document.project
        self._when_manufacturing_dialog_opens(lambda dialog: dialog.cancel())
        with patch("katana_app.ui.filedialog.askdirectory") as directory:
            self.assertFalse(self.app.export_design_package("manufacturing"))
        directory.assert_not_called()
        self.assertFalse(self.app.jobs.busy)
        self.assertEqual(self.app.document.project, original)

    def test_native_manufacturing_desktop_captures_options_without_model_edits(self):
        import json
        from katana_app.manufacturing import ManufacturingOptions
        try:
            import gmsh
        except (ImportError, OSError) as exc:
            self.skipTest(f"Gmsh required for manufacturing workflow: {exc}")
        self.app.unit_var.set("in")
        self.app._units_changed()
        original = self.app.document.project
        options = ManufacturingOptions(stock_margin_mm=4, template_spacing_mm=15, template_width_mm=250)
        target = Path(self.folder.name)/"manufacturing"
        self.assertTrue(self.app.export_design_package("manufacturing", target, options))
        self._wait_worker()
        self.assertTrue(target.is_dir(), self.app.status.get())
        manifest = json.loads((target/"manifest.json").read_text())
        self.assertEqual(manifest["options"], {"stock_margin_mm":4, "template_spacing_mm":15,
                                              "template_width_mm":250})
        self.assertIn("Manufacturing package created", self.app.status.get())
        self.assertEqual(self.app.document.project, original)
        self.assertEqual(self.app._manufacturing_options, options)

    def test_curved_preset_selection_edit_undo_and_cancel(self):
        self.app.preset_var.set("Curved swept blade")
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
            self.app._preset_changed()
        project = self.app.document.project
        self.assertEqual(project, Project.default("curved-swept-blade"))
        self.assertEqual(project.family, "rc-heli-blade")
        self.assertIn("Curved swept blade", self.app.project_summary.get())
        self.app.unit_var.set("in")
        self.app._units_changed()
        self.assertEqual(project.geometry_hash(), self.app.document.project.geometry_hash())
        self.app.vars["span_mm"].set("14")
        self.assertTrue(self.app.apply_inputs())
        self.assertAlmostEqual(self.app.document.project.span_mm, 355.6)
        self.app.undo()
        self.assertEqual(self.app.document.project.span_mm, 325)
        accepted = self.app.document.project
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=None):
            self.app.preset_var.set("FPV tri-blade")
            self.app._preset_changed()
        self.assertEqual(self.app.document.project, accepted)
        self.assertEqual(self.app.preset_var.get(), self.app.PRESET_PROMPT)

    def test_fit_uses_projected_bounds_and_keeps_model_inside_canvas(self):
        viewport = self.app.viewport
        for view in ("Isometric", "Top", "Front", "Side"):
            with self.subTest(view=view), patch.object(viewport, "winfo_width", return_value=760), \
                    patch.object(viewport, "winfo_height", return_value=420):
                viewport.set_view(view)
                viewport.fit()
                x0, y0, x1, y1 = viewport.bbox("model")
                self.assertGreaterEqual(x0, 760 * .09)
                self.assertGreaterEqual(y0, 420 * .09)
                self.assertLessEqual(x1, 760 * .91)
                self.assertLessEqual(y1, 420 * .91)
                fill = max((x1 - x0) / 760, (y1 - y0) / 420)
                self.assertGreater(fill, .78)
                self.assertLess(fill, .82)

    def test_empty_analysis_widgets_do_not_consume_cad_workspace(self):
        self.assertEqual(self.app.result_table.winfo_manager(), "")
        self.assertEqual(self.app.loading_plot.winfo_manager(), "")
        self.assertIn("No analysis yet", self.app.result_summary.get())
        from katana_app.analysis import solve_hover
        self.app._change_project(Project.default("fpv-tri-blade"))
        result = solve_hover(self.app.document.project, self.app.document.operating_point).to_dict()
        self.app.document.add_result(result)
        self.app._update_state()
        self.assertEqual(self.app.result_table.winfo_manager(), "pack")
        self.assertEqual(self.app.loading_plot.winfo_manager(), "pack")
        self.app.document = Document()
        self.app._sync_fields()
        self.app._update_state()
        self.assertEqual(self.app.result_table.winfo_manager(), "")
        self.assertEqual(self.app.loading_plot.winfo_manager(), "")

    def test_valid_edit_updates_model_and_undo_without_moving_camera(self):
        self.app.viewport.yaw = 1.2
        self.app.viewport.zoom = 2.0
        self.app.viewport.pan_x = 55
        camera = self.app.viewport.camera
        self.app.vars["span_mm"].set("342.5")
        self.assertTrue(self.app.apply_inputs())
        self.assertEqual(self.app.document.project.span_mm, 342.5)
        self.assertEqual(self.app.viewport.camera, camera)
        self.app.undo()
        self.assertEqual(self.app.document.project.span_mm, 325)
        self.app.redo()
        self.assertEqual(self.app.document.project.span_mm, 342.5)
        self.assertEqual(self.app.viewport.camera, camera)

    def test_invalid_edit_keeps_raw_text_and_accepted_geometry(self):
        project = self.app.document.project
        vertices = tuple(self.app.viewport.vertices)
        self.app.vars["span_mm"].set("not a number")
        self.assertFalse(self.app.apply_inputs())
        self.assertEqual(self.app.vars["span_mm"].get(), "not a number")
        self.assertEqual(self.app.document.project, project)
        self.assertEqual(tuple(self.app.viewport.vertices), vertices)
        self.assertEqual(str(self.app.action_buttons["step"]["state"]), "disabled")
        self.assertEqual(str(self.app.action_buttons["save"]["state"]), "disabled")
        self.app.show_page("stations")
        self.assertEqual(self.app.vars["span_mm"].get(), "not a number")
        self.app.discard_draft()
        self.assertFalse(self.app._draft_dirty)

    def test_unit_switch_and_unrelated_edit_do_not_round_canonical_stations(self):
        before = self.app.document.project
        self.app.unit_var.set("in")
        self.app._units_changed()
        self.assertEqual(self.app.document.project.geometry_hash(), before.geometry_hash())
        self.app.vars["name"].set("Precision retained")
        self.assertTrue(self.app.apply_inputs())
        self.assertEqual(self.app.document.project.stations, before.stations)
        self.assertEqual(self.app.document.project.span_mm, before.span_mm)
        self.app.vars["span_mm"].set("13")
        self.assertTrue(self.app.apply_inputs())
        self.assertAlmostEqual(self.app.document.project.span_mm, 330.2)

    def test_station_edit_and_insertion_survive_save_reopen(self):
        self.app.station_vars["twist_deg"].set("3.5")
        self.assertTrue(self.app.apply_inputs())
        self.app.add_station()
        self.assertEqual(len(self.app.document.project.stations), 6)
        path = Path(self.folder.name) / "station-edits.katana"
        self.assertTrue(self.app.save_project(path))
        reopened = Document.open(path)
        self.assertEqual(reopened.project, self.app.document.project)
        self.assertEqual(reopened.project.stations[0].twist_deg, 3.5)
        self.assertTrue(self.app.open_project(path))
        self.assertEqual(len(self.app.station_table.get_children()), 6)

    def test_preset_switch_and_save_discard_cancel(self):
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=None):
            self.assertFalse(self.app.new_project("fpv-tri-blade"))
        self.assertEqual(self.app.document.project.family, "rc-heli-blade")
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
            self.assertTrue(self.app.new_project("fpv-tri-blade"))
        self.assertEqual(self.app.document.project.blade_count, 3)
        self.assertGreater(len(self.app.viewport.vertices), 1000)

    def test_operating_edit_marks_retained_result_stale(self):
        from katana_app.analysis import solve_hover
        self.app._change_project(Project.default("fpv-tri-blade"))
        result = solve_hover(self.app.document.project, self.app.document.operating_point).to_dict()
        self.app.document.add_result(result)
        self.app._update_state()
        self.assertEqual(self.app.result_table.item("0", "values")[1], "current")
        self.app.operating_vars["rpm"].set("3500")
        self.assertTrue(self.app.apply_inputs())
        self.assertEqual(self.app.result_table.item("0", "values")[1], "stale")
        self.assertEqual(len(self.app.document.results), 1)

    def test_airfoil_import_failure_preserves_existing_project(self):
        project = self.app.document.project
        path = Path(self.folder.name) / "bad.dat"
        path.write_text("Bad section\n0 0\n1 0\n", encoding="utf-8")
        with patch("katana_app.ui.messagebox.showerror") as dialog:
            self.assertFalse(self.app.import_airfoil(path))
        dialog.assert_called_once()
        self.assertEqual(self.app.document.project, project)

    def test_curved_preset_airfoil_import_replaces_only_confirmed_spanwise_shapes(self):
        from katana_app.geometry import sample_sections
        from katana_app.model import Airfoil
        original = Project.default("curved-swept-blade")
        self.app._change_project(original)
        before = sample_sections(original)
        foil = Airfoil.symmetric()
        path = Path(self.folder.name) / "uniform.dat"
        path.write_text(foil.name + "\n" + "\n".join(f"{x:.17g} {y:.17g}" for x, y in foil.coordinates), encoding="utf-8")
        with patch("katana_app.ui.messagebox.askyesno", return_value=False) as confirm:
            self.assertFalse(self.app.import_airfoil(path))
        confirm.assert_called_once()
        self.assertEqual(self.app.document.project, original)
        with patch("katana_app.ui.messagebox.askyesno", return_value=True):
            self.assertTrue(self.app.import_airfoil(path))
        self.assertEqual(self.app.document.project.airfoil_sections, ())
        self.assertNotEqual(sample_sections(self.app.document.project), before)
        self.app.undo()
        self.assertEqual(self.app.document.project, original)
        self.assertEqual(sample_sections(self.app.document.project), before)

    def test_station_csv_contains_canonical_units_in_imperial_ui(self):
        import csv
        self.app.unit_var.set("in")
        self.app._units_changed()
        path = Path(self.folder.name) / "stations.csv"
        self.assertTrue(self.app.export_stations(path))
        with path.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(float(rows[-1]["radius_mm"]), 325)
        self.assertEqual(float(rows[0]["chord_mm"]), 16)

    def test_native_worker_solid_preview_and_export(self):
        try:
            import gmsh
        except (ImportError, OSError) as exc:
            self.skipTest(f"Gmsh required for native worker check: {exc}")
        self.assertTrue(self.app.rebuild_solid_preview())
        self._wait_worker()
        self.assertIn("Solid boundary", self.app.geometry_note.get())
        path = Path(self.folder.name) / "desktop-solid.step"
        self.assertTrue(self.app.export_step(path))
        self._wait_worker()
        self.assertTrue(path.read_bytes().startswith(b"ISO-10303-21;"))
        self.assertIn("complete", self.app.status.get().lower())

    def test_native_bemt_worker_retains_current_result_and_loading_plot(self):
        with patch("katana_app.ui.messagebox.askyesnocancel", return_value=False):
            self.assertTrue(self.app.new_project("fpv-tri-blade"))
        self.assertTrue(self.app.run_bemt())
        self._wait_worker()
        self.assertEqual(len(self.app.document.results), 1, self.app.status.get())
        self.assertEqual(self.app.document.result_status(self.app.document.results[0]), "current")
        self.assertGreater(self.app.document.results[0]["thrust_n"], 0)
        self.assertGreater(len(self.app.loading_plot.find_all()), 2)
        self.assertIn("Thrust:", self.app.analysis_details.get("1.0", "end"))

    def test_cfd_handoff_import_and_comparison_actions(self):
        import json
        from katana_app.analysis import solve_hover
        try:
            import gmsh
        except (ImportError, OSError) as exc:
            self.skipTest(f"Gmsh required for CFD handoff check: {exc}")
        self.app._change_project(Project.default("fpv-tri-blade"))
        bemt = solve_hover(self.app.document.project, self.app.document.operating_point).to_dict()
        self.app.document.add_result(bemt)
        directory = Path(self.folder.name) / "cfd-workflow"
        self.assertTrue(self.app.export_cfd(directory))
        self._wait_worker()
        template_path = directory / "cfd-result-template.json"
        template = json.loads(template_path.read_text(encoding="utf-8"))
        # Synthetic exchange fixture only; this test does not run a CFD solver.
        template.update(solver_name="Synthetic GUI exchange fixture", solver_version="test-1", converged=True,
                        thrust_n=bemt["thrust_n"] * 1.1, torque_nm=bemt["torque_nm"] * 1.1,
                        power_w=bemt["power_w"] * 1.1)
        template_path.write_text(json.dumps(template), encoding="utf-8")
        self.assertTrue(self.app.import_cfd(template_path))
        self.assertTrue(self.app.compare_results())
        details = self.app.analysis_details.get("1.0", "end")
        self.assertIn("Difference = CFD", details)
        self.assertIn("+10%", details)

    def _wait_worker(self):
        deadline = time.monotonic() + 30
        while self.app.jobs.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.02)
        self.root.update()
        self.assertFalse(self.app.jobs.busy, "Native worker did not finish within 30 seconds")


if __name__ == "__main__":
    unittest.main()
