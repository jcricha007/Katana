import os
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch
from katana_app.theme import PALETTES, load_theme, save_theme
from katana_app.ui import KatanaWindow


class ThemePreferencesTests(unittest.TestCase):
    def test_preference_roundtrip_and_invalid_file_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"settings"/"appearance.json"
            self.assertEqual(load_theme(path), "dark")
            save_theme("light", path)
            self.assertEqual(load_theme(path), "light")
            for content in ('broken', '{"theme": []}', '{"theme": "unknown"}', '[]', 'x'*4097):
                path.write_text(content)
                self.assertEqual(load_theme(path), "dark")
            with self.assertRaises(ValueError): save_theme("unknown", path)


@unittest.skipUnless(os.environ.get("KATANA_UI_TESTS") == "1", "Native Tk required")
class ThemeDesktopTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name)/"appearance.json"
        self.root = tk.Tk(); self.root.withdraw()
        self.app = KatanaWindow(self.root, preferences_path=self.path)

    def tearDown(self):
        self.app.close(); self.root.destroy(); self.folder.cleanup()

    def test_toggle_preserves_drafts_geometry_camera_and_remembers_choice(self):
        app = self.app
        app.vars["span_mm"].set("pending invalid input")
        app.viewport.pan_x = 34; app.viewport.zoom = 1.7
        camera = app.viewport.camera
        project = app.document.project
        dirty = app.document.dirty
        vertices = list(app.viewport.vertices)
        for mode in ("Light", "Dark", "Light"):
            app.theme_var.set(mode); app.change_theme()
            p = PALETTES[mode.lower()]
            self.assertEqual(app.viewport.cget("background"), p["canvas"])
            self.assertEqual(app.analysis_details.cget("foreground"), p["foreground"])
            self.assertEqual(ttk.Style(self.root).lookup("TEntry", "fieldbackground"), p["field"])
            model_lines = [item for item in app.viewport.find_withtag("model") if app.viewport.type(item) == "line"]
            self.assertEqual(app.viewport.itemcget(model_lines[0], "fill"), p["accent"])
            self.assertEqual(app.viewport.camera, camera)
            self.assertEqual(app.viewport.vertices, vertices)
            self.assertEqual(app.document.project, project)
            self.assertEqual(app.document.dirty, dirty)
            self.assertEqual(app.vars["span_mm"].get(), "pending invalid input")
        app.close(); app.destroy()
        self.app = KatanaWindow(self.root, preferences_path=self.path)
        self.assertEqual(self.app.theme_var.get(), "Light")
        self.assertEqual(self.app.viewport.cget("background"), PALETTES["light"]["canvas"])

    def test_open_editors_follow_theme_and_new_editors_inherit_it(self):
        from katana_app.design_editor import PlanformEditor
        from katana_app.airfoil_editor import AirfoilEditor
        from katana_app.polar_editor import PolarEditor
        from katana_app.hardware_editor import HardwareEditor
        from katana_app.reference_editor import ReferenceEditor
        editors = [PlanformEditor(self.app), AirfoilEditor(self.app), PolarEditor(self.app), HardwareEditor(self.app)]
        editors.append(ReferenceEditor(editors[0]))
        try:
            for mode in ("Light", "Dark"):
                self.app.theme_var.set(mode); self.app.change_theme()
                p = PALETTES[mode.lower()]
                for editor in editors:
                    self.assertEqual(editor.cget("background"), p["panel"])
                    if hasattr(editor, "canvas"):
                        self.assertEqual(editor.canvas.cget("background"), p["canvas"])
            self.app.theme_var.set("Light"); self.app.change_theme()
            extra = PlanformEditor(self.app)
            try: self.assertEqual(extra.canvas.cget("background"), PALETTES["light"]["canvas"])
            finally: extra.destroy()
        finally:
            for editor in reversed(editors): editor.destroy()

    def test_unwritable_preferences_keep_session_theme(self):
        with patch("katana_app.ui.save_theme", side_effect=OSError("Read only")):
            self.app.theme_var.set("Light"); self.app.change_theme()
        self.assertEqual(self.app.viewport.cget("background"), PALETTES["light"]["canvas"])
        self.assertIn("could not be saved", self.app.status.get())
