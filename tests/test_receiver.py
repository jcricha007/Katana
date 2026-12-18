import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("cadquery"), "Install the tooling extra")
class ReceiverTests(unittest.TestCase):
    def test_an_extra_step_root_is_not_ignored(self):
        from scripts import receiver_check
        from katana_app.tooling import read_single_step
        cq = receiver_check.cq
        first = cq.Workplane("XY").box(20, 20, 5).faces(">Z").workplane().hole(5)
        roots = first.add(cq.Solid.makeBox(2, 2, 2, (40, 40, 40)))
        with patch.object(cq.importers, "importStep", return_value=roots):
            with self.assertRaisesRegex(ValueError, "one valid STEP solid"):
                receiver_check.inspect(Path("multi.step"), 5)
            with self.assertRaisesRegex(ValueError, "one STEP root"):
                read_single_step(Path("multi.step"))
