from pathlib import Path
import tempfile
import unittest

from katana import Block, export_step


class FixtureTests(unittest.TestCase):
    def test_wireframe_tracks_dimensions(self):
        vertices, edges = Block(123, 46, 17).wireframe()
        self.assertEqual(len(set(vertices)), 8)
        self.assertIn((123, 46, 17), vertices)
        self.assertEqual(len(set(edges)), 12)
        for a, b in edges:
            self.assertEqual(sum(x != y for x, y in zip(vertices[a], vertices[b])), 1)

    def test_bad_inputs_refused(self):
        for bad in (0, -2, float("nan"), float("inf"), 1001):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Block(bad)

    def test_existing_file_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "existing.step"
            target.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                export_step(Block(), target)
            self.assertEqual(target.read_bytes(), b"existing")

    def test_step_roundtrip(self):
        try:
            import gmsh
        except (ImportError, OSError) as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "test fixture.step"
            self.assertAlmostEqual(export_step(Block(23, 41, 12), target), 11316)
            self.assertTrue(target.read_bytes().startswith(b"ISO-10303-21;"))


if __name__ == "__main__":
    unittest.main()

