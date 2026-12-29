import contextlib, io, json, random, re, tempfile, unittest
from pathlib import Path
import core, step, tool

HERE = Path(__file__).resolve().parent
OLD, NEW = HERE / "examples" / "old.ifc", HERE / "examples" / "new.ifc"


def model(lines, schema="IFC4"):
    return step.Model(f"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('{schema}'));\nENDSEC;\nDATA;\n{lines}\nENDSEC;\nEND-ISO-10303-21;\n")


class StepTest(unittest.TestCase):
    def test_values(self):
        m = model("#1=IFCX($,*,.T.,.ELEMENT.,-1.5E-3,7,(1.,(2,#3)),IFCLABEL('a;b)'),\"0F\"); /* note; ) */\n#3 = IFCY ( ) ;")
        a = m.lines[1][1]
        self.assertEqual(a[:8], [None, None, True, "ELEMENT", -0.0015, 7, [1.0, [2, 3]], ("IFCLABEL", ["a;b)"])])
        self.assertIsInstance(a[6][1][1], step.Ref)
        self.assertEqual(m.lines[3], ("IFCY", []))

    def test_strings(self):
        self.assertEqual(step.text(r"'it''s'"), "it's")
        self.assertEqual(step.text(r"'\X2\09AC09BE0982\X0\ \X\E9 \S\D'"), "বাং é Ä")
        self.assertEqual(step.text(r"'C:\\temp'"), r"C:\temp")

    def test_wrong_files(self):
        for bad in ("hello", "ISO-10303-21;\nHEADER;ENDSEC;", "ISO-10303-21;\nDATA;\n#1=IFCX(1;\nENDSEC;", "ISO-10303-21;\nDATA;\n#1=IFCX(1)"):
            with self.assertRaises(ValueError):
                step.Model(bad)


class CompareTest(unittest.TestCase):
    def compare(self, a, b):
        return core.compare(tool.load(a), tool.load(b))

    def test_every_edit_is_found(self):
        r = self.compare(OLD, NEW)
        self.assertEqual([e["name"] for e in r["added"]], ["Wide south window"])
        self.assertEqual([e["name"] for e in r["removed"]], ["South window"])
        self.assertEqual({e["name"]: e["changes"] for e in r["changed"]}, {
            "South wall": {"shape": "changed"},
            "Front door": {"position": {"moved_m": 0.6, "turned_degrees": 0.0, "from": [1.0, 0.05, 0.0], "to": [1.6, 0.05, 0.0]}},
            "West wall": {"materials": [["Brick"], ["Concrete"]]},
            "North wall": {"properties": {"Pset_WallCommon / FireRating": ["60", "120"]}}})
        self.assertEqual(r["added"][0]["container"], "Ground floor")

    def test_new_line_numbers_are_not_a_change(self):
        s = OLD.read_text(encoding="utf-8")
        ids = sorted({int(x) for x in re.findall(r"^#(\d+)=", s, re.M)})
        other = ids[:]
        random.Random(1).shuffle(other)
        table = dict(zip(ids, other))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "x.ifc")
            p.write_text(re.sub(r"#(\d+)", lambda m: f"#{table[int(m[1])]}", s), encoding="utf-8")
            self.assertTrue(self.compare(OLD, p)["identical"])

    def test_new_ids_give_a_warning(self):
        s = OLD.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "x.ifc")
            p.write_text(re.sub(r"\('([0-3][0-9A-Za-z_$]{21})'", lambda m: "('" + m[1][0] + m[1][:0:-1] + "'", s), encoding="utf-8")
            r = self.compare(OLD, p)
        self.assertEqual(r["matched"], 0)
        self.assertIn("new ID", r["warning"])

    def test_nested_and_turned_placements(self):
        m = model("""#1=IFCUNITASSIGNMENT((#2));#2=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);
#10=IFCWALL('0000000000000000000001',$,'w',$,$,#11,$,$);#11=IFCLOCALPLACEMENT(#12,#13);#12=IFCLOCALPLACEMENT($,#14);
#13=IFCAXIS2PLACEMENT3D(#15,$,$);#14=IFCAXIS2PLACEMENT3D(#16,#17,#18);#15=IFCCARTESIANPOINT((1000.,0.,0.));#16=IFCCARTESIANPOINT((0.,0.,3000.));
#17=IFCDIRECTION((0.,0.,1.));#18=IFCDIRECTION((0.,1.,0.));""")
        p = core.Reader(m).element("0000000000000000000001")["position"]
        self.assertEqual((p["origin"], p["x"]), ([0.0, 1.0, 3.0], [0.0, 1.0, 0.0]))

    def test_type_properties_and_layers(self):
        m = model("""#1=IFCWALL('0000000000000000000001',$,'w',$,$,$,$,$);#2=IFCWALLTYPE('0000000000000000000002',$,'T1',$,$,(#3),$,$,$,.SOLIDWALL.);
#3=IFCPROPERTYSET('0000000000000000000003',$,'P',$,(#4,#5));#4=IFCPROPERTYSINGLEVALUE('A',$,IFCLABEL('type'),$);#5=IFCPROPERTYSINGLEVALUE('B',$,IFCREAL(2.),$);
#6=IFCRELDEFINESBYTYPE('0000000000000000000006',$,$,$,(#1),#2);#7=IFCPROPERTYSET('0000000000000000000007',$,'P',$,(#8));#8=IFCPROPERTYSINGLEVALUE('A',$,IFCLABEL('own'),$);
#9=IFCRELDEFINESBYPROPERTIES('0000000000000000000009',$,$,$,(#1),#7);#10=IFCRELASSOCIATESMATERIAL('000000000000000000000A',$,$,$,(#1),#11);
#11=IFCMATERIALLAYERSETUSAGE(#12,.AXIS2.,.POSITIVE.,0.,$);#12=IFCMATERIALLAYERSET((#13,#14),$,$);#13=IFCMATERIALLAYER(#15,0.25,$,$,$,$,$);
#14=IFCMATERIALLAYER($,0.05,$,$,$,$,$);#15=IFCMATERIAL('Brick',$,$);""")
        e = core.Reader(m).element("0000000000000000000001")
        self.assertEqual((e["type"], e["properties"], e["materials"]), ("T1", {"P": {"A": "own", "B": 2.0}}, ["Brick 250 mm", "no material 50 mm"]))

    def test_repeated_ids_are_reported(self):
        m = model("#1=IFCWALL('0000000000000000000001',$,'a',$,$,$,$,$);#2=IFCWALL('0000000000000000000001',$,'b',$,$,$,$,$);")
        r = core.compare(core.Reader(m), core.Reader(m))
        self.assertFalse(r["identical"])
        self.assertEqual(r["repeated_ids"][0], ["0000000000000000000001"])


class CommandTest(unittest.TestCase):
    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return tool.main([str(a) for a in args]), out.getvalue()

    def test_reports(self):
        with tempfile.TemporaryDirectory() as d:
            code, text = self.run_tool(OLD, NEW, "--json", Path(d, "r.json"), "--html", Path(d, "r.html"))
            self.assertEqual(code, 1)
            self.assertIn("moved 0.6 m", text)
            self.assertEqual(json.loads(Path(d, "r.json").read_text(encoding="utf-8"))["matched"], 7)
            self.assertIn("Wide south window", Path(d, "r.html").read_text(encoding="utf-8"))
        self.assertEqual(self.run_tool(OLD, OLD)[0], 0)

    def test_names_cannot_inject_html(self):
        r = core.compare(core.Reader(model("#1=IFCWALL('0000000000000000000001',$,'<script>x</script>',$,$,$,$,$);")), core.Reader(model("")))
        self.assertNotIn("<script>", tool.page(r, ["a", "b"]))

    def test_errors(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.ifc").write_text("no")
            self.assertEqual(self.run_tool(OLD, Path(d, "x.ifc"))[0], 2)
            self.assertEqual(self.run_tool(OLD, Path(d, "x.ifczip"))[0], 2)
            self.assertEqual(self.run_tool(OLD, Path(d, "none.ifc"))[0], 2)


if __name__ == "__main__":
    unittest.main()
