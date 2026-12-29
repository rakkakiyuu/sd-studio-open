"""Offline checks for the gallery, online covers and model catalog."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "installer"), str(ROOT / "client")]
import installer_support as installer
import negative_prompts as negatives
import online_catalog as catalog


class ReleaseTests(unittest.TestCase):
    def test_removed_model(self):
        local = json.loads((ROOT / "installer/model-catalog.json").read_text("utf8"))
        remote = dict(local, models=[m for m in local["models"] if m["id"] != "ill"])
        with patch.object(installer, "_fetch_json", return_value=remote):
            with self.assertRaises(ValueError):
                installer.resolve_latest_catalog(local, selected_ids={"ill"})
            installer.resolve_latest_catalog(local, selected_ids={"ill"}, strict=False)

    def test_suffix(self):
        key = installer._version_sort_key
        self.assertGreater(key("1.2","c","b"),key("1.2","b","b"))
        self.assertGreater(key("1.3","","b"),key("1.2","c","b"))

    def test_cooldown_after_queue(self):
        with patch.object(catalog,"_read_disk_cache",return_value=None), \
             patch.object(catalog,"_cover_block_remaining",side_effect=[0,30]), \
             patch.object(catalog,"_fetch_cover_bytes",side_effect=AssertionError("cooldown ignored")):
            with self.assertRaises(catalog.CatalogLimited):
                catalog.cover("https://image.civitai.com/test.jpg",None)

    def test_noob_history(self):
        old = negatives._LEGACY_TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts, (sign:1.3), storefront, banner, typography, letters, numbers"
        for value, expected in [(old, negatives.NEGATIVE_SDXL_ANIME), (old+", custom",old+", custom"), ("","")]:
            self.assertEqual(negatives.upgrade_negative(value),expected)
            js = (ROOT/"client/web/negative_presets.js").read_text("utf8")
            js = js[js.index("const LEGACY_TEXT_ARTIFACTS"):js.index("function ruleNegativeForModel")]
            result = subprocess.check_output(["node","-e",js+"console.log(JSON.stringify(upgradeStockNegative("+json.dumps(value)+")))"])
            self.assertEqual(json.loads(result),expected)

    def test_download_resume(self):
        import io
        import tempfile
        import server
        class Response(io.BytesIO):
            def geturl(self):
                return "https://example.org/file"
            status = 206
            headers = {"Content-Range":"bytes 3-5/6", "Content-Length":"3",
                       "Content-Type":"application/octet-stream"}
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)/"test.part"
            tmp.write_bytes(b"abc")
            with patch.object(server, "_open_download", return_value=Response(b"def")) as request:
                server._download_single_stream("https://example.org/file",tmp,{})
                self.assertEqual(request.call_args.args[2]["Range"],"bytes=3-")
                self.assertEqual(tmp.read_bytes(),b"abcdef")
            with patch.object(server, "_open_download", return_value=Response(b"def")):
                with self.assertRaises(RuntimeError):
                    server._download_single_stream("https://example.org/file",tmp,{})
                self.assertEqual(tmp.read_bytes(),b"abcdef")

    def test_variants(self):
        import model_generation_presets as presets
        app=(ROOT/"client/web/app.js").read_text("utf8")
        js=app[app.index("const LOCAL_MODEL_RULE_PRESETS"):].split("};",1)[0]+"};"
        js+=app[app.index("function modelVariantFor("):app.index("function ruleModelParameters(")]
        js+="const v=modelVariantFor({family:'anima',size_gb:4.18},process.argv[1]);"
        js+="console.log(JSON.stringify([v,LOCAL_MODEL_RULE_PRESETS[v]]));"
        for name,steps,cfg in [("anima-base-v1.0",30,4),("AnimaIka_v52",30,4),("anima-turbo-v1.2b",12,1.5)]:
            record=dict(family="anima",name=name+".safetensors",size_gb=4.18)
            variant,params=json.loads(subprocess.check_output(["node","-e",js,record["name"]]))
            backend=presets.rule_preset(record)
            self.assertEqual(variant,backend["variant"])
            self.assertEqual(params,{k:backend[k] for k in params})
            self.assertEqual((params["steps"],params["cfg"]),(steps,cfg))

    def test_gallery(self):
        subprocess.run(["node",str(ROOT/"tests/gallery_batch.cjs")],check=True)
