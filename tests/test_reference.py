from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from katana_app.reference import import_reference, decode_reference, overlay_bitmap, ReferenceImage
from katana_app.model import Project
from katana_app.session import Document


class ReferenceTests(unittest.TestCase):
    def test_embedded_reference_survives_source_removal_and_does_not_change_cad(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"source.png"
            Image.new("RGB", (100,50), "white").save(path)
            reference = import_reference(path, 254, 127)
            path.unlink()
            project = replace(Project(), reference_image=reference)
            self.assertEqual(project.geometry_hash(), Project().geometry_hash())
            doc = Document(project)
            saved = Path(folder)/"project.katana"
            doc.save(saved)
            self.assertEqual(Document.open(saved).project, project)
            bitmap = overlay_bitmap(reference, 1)
            self.assertEqual(bitmap.size, (254,127))
            self.assertEqual(bitmap.getpixel((10,10))[3],128)
            rotated = overlay_bitmap(replace(reference, rotation_deg=90), 1)
            self.assertEqual(rotated.size, (127,254))

    def test_invalid_and_oversized_images_are_rejected(self):
        with self.assertRaises(ValueError):
            ReferenceImage("not base64", 100)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"source.png"
            Image.new("RGB", (3000,100), "white").save(path)
            reference = import_reference(path, 100)
            self.assertEqual(decode_reference(reference.png_base64).width,2048)
            with self.assertRaises(ValueError):
                replace(reference, opacity=1.1)
            with self.assertRaises(ValueError):
                overlay_bitmap(reference, 100)

    @unittest.skipUnless(os.environ.get("KATANA_UI_TESTS")=="1", "Native Tk required")
    def test_overlay_editor_inches_and_undo(self):
        import tkinter as tk
        from katana_app.ui import KatanaWindow
        root = tk.Tk(); root.withdraw()
        app = KatanaWindow(root,Document(replace(Project(),display_units="in")))
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)/"image.png"
                Image.new("RGB",(200,40),"white").save(path)
                editor=app.open_planform_editor()
                ref=editor.open_reference()
                self.assertTrue(ref.load(path))
                ref.values["width_mm"].set("12")
                self.assertTrue(ref.apply())
                self.assertTrue(editor.apply())
                self.assertAlmostEqual(app.document.project.reference_image.width_mm,304.8)
                app.undo()
                self.assertIsNone(app.document.project.reference_image)
        finally:
            app.close(); root.destroy()
