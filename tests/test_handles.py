import os
import tkinter as tk
import unittest
from types import SimpleNamespace
from katana_app.ui import KatanaWindow
from katana_app.planform import edge_positions


@unittest.skipUnless(os.getenv("KATANA_UI_TESTS") == "1", "Native desktop")
class DragTests(unittest.TestCase):
    def test_resize_move_cancel_and_undo(self):
        root = tk.Tk()
        root.geometry('1100x800')
        app = KatanaWindow(root)
        self.addCleanup(root.destroy)
        self.addCleanup(app.close)
        editor = app.open_planform_editor()
        root.update()
        before = app.document.project
        def start(role):
            key = next(k for k, v in editor.handles.items() if v == (2, role))
            x, y, _, _ = editor.canvas.coords(key)
            event = SimpleNamespace(x=x+4, y=y+4)
            editor.begin_drag(event)
            return event
        event = start(0)
        event.y -= 5
        editor.drag_to(event)
        self.assertGreater(editor.project.stations[2].chord_mm, before.stations[2].chord_mm)
        self.assertAlmostEqual(edge_positions(editor.project.stations[2])[1], edge_positions(before.stations[2])[1])
        editor.cancel_drag()
        self.assertEqual(editor.project, before)
        event = start("center")
        event.x += 8
        editor.drag_to(event)
        valid = editor.project
        event.x += 2000
        editor.drag_to(event)
        editor.end_drag()
        self.assertGreater(valid.stations[2].radius_fraction, before.stations[2].radius_fraction)
        self.assertEqual(editor.project, valid)
        self.assertEqual(app.document.project, before)
        self.assertTrue(editor.apply())
        app.undo()
        self.assertEqual(app.document.project, before)
