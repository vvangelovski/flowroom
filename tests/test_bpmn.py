import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from flowroom import Flow, Store, delay, end, parallel
from flowroom.bpmn import export_bpmn, load_bpmn
from flowroom.cli import main
from flowroom.samples import example


class Interchange(unittest.TestCase):
    def test_roundtrip(self):
        for f in (
            example(),
            example("procurement"),
            Flow("pause", 1, "p", p=delay(5, "e"), e=end()),
        ):
            xml = export_bpmn(f)
            self.assertEqual(load_bpmn(xml).document, f.document)
            self.assertEqual(load_bpmn(xml, version=4).version, 4)
        model = Flow(
            "a", 1, "fork", fork=parallel(then="done", x=example(), y=example()), done=end()
        )
        self.assertEqual(load_bpmn(export_bpmn(model)).document, model.document)

    def test_rejection(self):
        x = export_bpmn(example())
        for bad in [
            "<",
            "<!DOCTYPE a>" + x,
            " " * 524289,
            x.replace("userTask", "scriptTask"),
            x.replace("PT", "P"),
            x.replace(">high<", ">a()<"),
            x.replace('id="_start"', 'id="_start" unexpected="yes"'),
            x.replace(">", ">ignored", 1),
            x.replace('sourceRef="_start"', 'sourceRef="missing"'),
        ]:
            self.assertNotEqual(x, bad)
            self.assertRaises(ValueError, load_bpmn, bad)

    def test_cli(self):
        def run(*args):
            with redirect_stdout(io.StringIO()) as out:
                main(list(map(str, args)))
                return out.getvalue()

        with TemporaryDirectory() as d:
            src = Path(d) / "model.json"
            src.write_text(run("init", "maintenance"))
            xml = src.with_suffix(".bpmn")
            xml.write_text(run("export-bpmn", src))
            self.assertEqual(json.loads(run("import-bpmn", xml)), json.loads(src.read_text()))
            p = src.with_suffix(".db")
            with Store(p) as s:
                s.start("job", example(), high=True)
            self.assertEqual(json.loads(run("metrics", p, 2))["runs"], 1)
            self.assertTrue(json.loads(run("trace", p, "job")))
