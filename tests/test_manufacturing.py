"""Manufacturing package dimensional, identity and publication acceptance."""
from dataclasses import replace
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from katana_app.manufacturing import (
    ManufacturingOptions, construction_templates, export_manufacturing_bundle,
)
from katana_app.model import Project, OperatingPoint
from katana_app.planform import effective_stations
from katana_app.pose import cad_pose_hash
from katana_app.session import Document


def _cad_available():
    try:
        import gmsh
        return True
    except (ImportError, OSError):
        if os.environ.get("KATANA_REQUIRE_CAD") == "1":
            raise RuntimeError("Manufacturing acceptance requires Gmsh.")
        return False


class ManufacturingContractTests(unittest.TestCase):
    def test_options_reject_nonfinite_nonpositive_and_unbounded_inputs(self):
        for bad in (True, "3", None, float("nan"), float("inf"), -1, 0, 501):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                ManufacturingOptions(stock_margin_mm=bad)
        for field, value in (("template_spacing_mm",4), ("template_width_mm",10)):
            with self.assertRaises(ValueError):
                ManufacturingOptions(**{field:value})
        with self.assertRaises(ValueError):
            construction_templates(Project.default(), {})

    def test_template_dimensions_and_unit_changes_are_independent_of_layout(self):
        project = Project.default("curved-swept-blade")
        metric = construction_templates(project)
        imperial = construction_templates(replace(project, display_units="in"))
        self.assertEqual(metric, imperial)
        larger_gaps = construction_templates(project,ManufacturingOptions(template_spacing_mm=20))
        self.assertNotEqual(metric["height_mm"],larger_gaps["height_mm"])
        for station, section, moved in zip(effective_stations(project),metric["sections"],larger_gaps["sections"]):
            points = section["points_mm"]
            self.assertAlmostEqual(max(p[0] for p in points)-min(p[0] for p in points),station.chord_mm)
            ordinates={}
            for x,y in points:
                ordinates.setdefault(round(x,10),[]).append(y)
            thickness=max(max(y)-min(y) for y in ordinates.values())
            self.assertAlmostEqual(thickness,station.chord_mm*station.thickness_ratio)
            self.assertAlmostEqual(max(p[1] for p in points)-min(p[1] for p in points),section["profile_height_mm"])
            local = [(p[0]-section["sheet_origin_mm"][0],p[1]-section["sheet_origin_mm"][1]) for p in points]
            shifted = [(p[0]-moved["sheet_origin_mm"][0],p[1]-moved["sheet_origin_mm"][1]) for p in moved["points_mm"]]
            for a,b in zip(local,shifted):
                self.assertAlmostEqual(a[0],b[0])
                self.assertAlmostEqual(a[1],b[1])

    def test_unsupported_assemblies_and_existing_targets_fail_before_cad(self):
        with tempfile.TemporaryDirectory() as folder, patch("katana_app.manufacturing.export_step") as cad:
            root = Path(folder)
            (root/"existing").mkdir()
            (root/"existing"/"preserved.txt").write_text("original")
            with self.assertRaises(FileExistsError):
                export_manufacturing_bundle(Project.default(),root/"existing")
            for project in (Project.default("fpv-tri-blade"),replace(Project.default(),blade_count=2,root_offset_mm=25)):
                with self.assertRaisesRegex(ValueError,"one helicopter blade"):
                    export_manufacturing_bundle(project,root/"new")
            with self.assertRaises(ValueError):
                export_manufacturing_bundle(Project.default(),root/"new",options={})
            with self.assertRaises(ValueError):
                export_manufacturing_bundle(Project.default(),root/"new",operating_point={})
            cad.assert_not_called()
            self.assertEqual((root/"existing"/"preserved.txt").read_text(),"original")


@unittest.skipUnless(_cad_available(), "Gmsh is required for manufacturing CAD acceptance")
class ManufacturingCADTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="katana-mfg-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_complete_package_reimports_stock_contains_blade_and_records_pose(self):
        import gmsh
        project = replace(Project.default("curved-swept-blade"),name="Blade <&> study",
                          display_units="in",azimuth_deg=17,precone_deg=3,root_offset_mm=25)
        operating = OperatingPoint(collective_deg=8)
        before = project.to_dict()
        output = self.root/"package"
        report = export_manufacturing_bundle(project,output,operating)
        manifest = json.loads((output/"manifest.json").read_text())
        self.assertEqual(project.to_dict(),before)
        self.assertEqual(report["geometry_hash"],project.geometry_hash())
        self.assertEqual(report["cad_pose_hash"],cad_pose_hash(project,operating))
        self.assertEqual(manifest["stock"]["finished_outside_stock_mm3"],0)
        self.assertEqual(Document.open(output/"project.katana").project,project)
        self.assertEqual(Document.open(output/"project.katana").operating_point,operating)
        self.assertEqual(len(manifest["files"]),10)
        for name,evidence in manifest["files"].items():
            raw = (output/name).read_bytes()
            self.assertEqual(len(raw),evidence["bytes"])
            self.assertEqual(hashlib.sha256(raw).hexdigest(),evidence["sha256"])
        gmsh.initialize([], readConfigFiles=False)
        try:
            gmsh.option.setNumber("General.Terminal",0)
            gmsh.option.setString("Geometry.OCCTargetUnit","MM")
            for filename,expected in (("finished-blade.step",manifest["finished"]),("stock-envelope.step",manifest["stock"])):
                gmsh.model.add(filename)
                gmsh.model.occ.importShapes(str(output/filename))
                gmsh.model.occ.synchronize()
                solids=gmsh.model.getEntities(3)
                self.assertEqual(len(solids),1)
                self.assertAlmostEqual(gmsh.model.occ.getMass(*solids[0]),expected["volume_mm3"],places=5)
                self.assertIn(b"SI_UNIT(.MILLI.,.METRE.)",(output/filename).read_bytes())
            self.assertGreater(manifest["stock"]["volume_mm3"],manifest["finished"]["volume_mm3"])
            for i in range(3):
                self.assertAlmostEqual(manifest["finished"]["bounds_mm"][i]-manifest["stock"]["bounds_mm"][i],3,places=5)
                self.assertAlmostEqual(manifest["stock"]["bounds_mm"][i+3]-manifest["finished"]["bounds_mm"][i+3],3,places=5)
        finally:
            gmsh.finalize()
        with (output/"holes.csv").open(newline="") as stream:
            holes=list(csv.DictReader(stream))
        self.assertEqual(float(holes[0]["diameter_mm"]),project.bore_diameter_mm)
        self.assertAlmostEqual(sum(float(holes[0][f"axis_{axis}"])**2 for axis in "xyz"),1)
        self.assertNotEqual(float(holes[0]["axis_x"]),0)
        svg=ET.parse(output/"section-templates.svg").getroot()
        self.assertEqual(svg.find("{http://www.w3.org/2000/svg}title").text,"Blade <&> study — construction profiles")
        self.assertTrue(svg.attrib["width"].endswith("mm"))
        self.assertEqual(len(svg.findall(".//{http://www.w3.org/2000/svg}polygon")),report["section_count"])
        dxf=(output/"section-templates.dxf").read_text().splitlines()
        pairs=list(zip(dxf[::2],dxf[1::2]))
        self.assertIn(("9","$INSUNITS"),pairs)
        self.assertEqual(pairs[pairs.index(("9","$INSUNITS"))+1],("70","4"))
        self.assertEqual(pairs.count(("0","LWPOLYLINE")),report["section_count"])

    def test_margin_changes_stock_package_identity_without_changing_finished_geometry(self):
        project=Project.default()
        a=export_manufacturing_bundle(project,self.root/"a")
        b=export_manufacturing_bundle(project,self.root/"b",options=ManufacturingOptions(stock_margin_mm=5))
        self.assertEqual(a["geometry_hash"],b["geometry_hash"])
        self.assertEqual(a["cad_pose_hash"],b["cad_pose_hash"])
        self.assertNotEqual(a["package_hash"],b["package_hash"])
        self.assertAlmostEqual(a["finished_volume_mm3"],b["finished_volume_mm3"])
        for x,y in zip(a["stock_size_mm"],b["stock_size_mm"]):
            self.assertAlmostEqual(y-x,4)

    def test_kernel_failure_and_publication_race_preserve_destination(self):
        target=self.root/"failed"
        with patch("katana_app.manufacturing._export_stock",side_effect=RuntimeError("injected stock failure")):
            with self.assertRaisesRegex(RuntimeError,"stock failure"):
                export_manufacturing_bundle(Project.default(),target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.iterdir()),[])
        from katana_app.cfd import _publish_directory
        def raced(source,destination):
            destination.mkdir()
            (destination/"preserved.txt").write_text("raced")
            _publish_directory(source,destination)
        with patch("katana_app.manufacturing._publish_directory",side_effect=raced):
            with self.assertRaises(FileExistsError):
                export_manufacturing_bundle(Project.default(),target)
        self.assertEqual((target/"preserved.txt").read_text(),"raced")
        self.assertEqual([p.name for p in self.root.iterdir()],["failed"])
