"""Offline checks for the release-critical desktop and mobile contracts."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "client"))
import download_metadata
import gallery_operations
import generation_request
import negative_prompts
import server
import jobs


class CatalogTests(unittest.TestCase):
    def setUp(self):
        gates = {h: server.online_catalog.CatalogGate() for h in server.CIVITAI_HOSTS}
        self.enterContext(patch.object(server, "_catalog_gates", gates))

    def test_model_links_and_filters(self):
        catalog = server.online_catalog
        get = Mock(return_value={"id": 1134659, "type": "LORA", "modelVersions": [{"id": 1275710}]})
        items, _ = catalog.search("https://civitai.red/models/1134659/example", "LORA", "", "", "civitai.com", get, str)
        self.assertEqual(items[0]["version_id"], 1275710)
        get.assert_called_once_with("https://civitai.red/api/v1/models/1134659")
        self.assertEqual(catalog.title_query("Mihari_Oyama.safetensors"), "Mihari_Oyama")
        self.assertEqual(catalog.title_query("#oyama_mihari"), "#oyama_mihari")
        self.assertEqual(catalog.title_query("@oyama_mihari"), "@oyama_mihari")

    def test_tag_fallback_and_literal_paging(self):
        from urllib.parse import parse_qs, urlsplit
        def search(query, cursor=""):
            return server.online_catalog.search(query, "LORA", "", cursor, "civitai.red", get, str)
        get = Mock(side_effect=[{"items":[]}, {"items":[{"id":10}],"metadata":{"nextCursor":"p"}},
                                {"items":[{"id":11}]}])
        items, more = search("custom character")
        self.assertEqual(items[0]["id"], 10)
        self.assertEqual(search("custom character", more)[0][0]["id"], 11)
        args = parse_qs(urlsplit(get.call_args.args[0]).query)
        self.assertEqual(args["tagname"], ["custom character"])
        self.assertEqual(args["cursor"], ["p"])
        get = Mock(return_value={"items":[{"id":15}]})
        _, more = search("Ooyama Mihari")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(search("Ooyama Mihari", more)[1], "")
        self.assertIn("query=Ooyama+Mihari", get.call_args.args[0])

    def test_aliases_and_page_reuse(self):
        from urllib.parse import parse_qs, urlsplit
        calls = []
        class Reply:
            def __enter__(self): return self
            def __exit__(self, *exc): pass
            def read(self): return b'{"items":[{"id":1}],"metadata":{"nextCursor":"page2"}}'
        def fetch(req, **kwargs):
            calls.append(parse_qs(urlsplit(req.full_url).query))
            return Reply()
        with patch.object(server, "load_settings", return_value={}), patch.object(server, "_net_opener") as opener:
            opener.return_value.open.side_effect = fetch
            def search(q, cursor=""):
                return server._civitai_items(q, "LORA", "Illustrious", cursor, "civitai.red")
            with ThreadPoolExecutor(4) as pool:
                pages = list(pool.map(search, ["Ooyama Mihari", "Oyama Mihari", "Oyama Mihari", "Oyama Mihari"]))
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["query"], ["Oyama Mihari"])
            search("Ooyama Mihari", pages[0][1])
            self.assertEqual(calls[-1]["cursor"], ["page2"])
            self.assertEqual(calls[-1]["baseModels"], ["Illustrious"])
            self.assertEqual(calls[-1]["query"], ["Oyama Mihari"])
            with patch.object(server, "load_settings", return_value={"civitai_token":"fixture"}):
                search("Oyama Mihari")
            self.assertEqual(len(calls), 3)

    def test_partial_title_is_not_a_full_match(self):
        from urllib.parse import parse_qs, urlsplit
        for kind in ("LORA", "Checkpoint"):
            calls = []
            def fetch(url):
                args = parse_qs(urlsplit(url).query)
                calls.append(args)
                self.assertEqual(args["baseModels"], ["Pony"])
                if args.get("cursor"):
                    return {"items":[{"id":7, "name":"Extra"}]}
                if args.get("query") == ["Aurora Crane"]:
                    return {"items":[{"id":1, "name":"Aurora Sky"}],"metadata":{"nextCursor":"first"}}
                return {"items":[{"id":2, "name":"Crane - Aurora"}, {"id":1, "name":"Aurora Sky"}],
                        "metadata":{"nextCursor":"second"}}
            def search(cursor=""):
                return server.online_catalog.search("Aurora Crane",kind,"Pony",cursor,"civitai.com",fetch,str)
            items, page = search()
            self.assertEqual([i["id"] for i in items], [2,1])
            self.assertEqual(len(calls),2)
            for _ in range(3):
                if not page: break
                _,page=search(page)
            self.assertFalse(page)
            self.assertEqual({(c["query"][0],c["cursor"][0]) for c in calls if "cursor" in c},
                             {("Aurora Crane","first"),("Crane Aurora","second")})

    def test_secondary_failure_keeps_primary(self):
        get=Mock(side_effect=[{"items":[{"id":1,"name":"North"}]},server.online_catalog.CatalogLimited(20)])
        items,more=server.online_catalog.search("North Lantern","LORA","","","civitai.red",get,str)
        self.assertEqual([i["id"] for i in items],[1])
        self.assertEqual(get.call_count,2)
        self.assertTrue(more)

    def test_title_variants(self):
        for name in ["Oosaki Rei", "Ōsaki Rei", "oosaki_rei", "OOSAKI-REI"]:
            self.assertEqual(server.online_catalog.title_query(name).casefold(), "osaki rei")
        self.assertEqual(server.online_catalog.title_query("Cool Moon"),"Cool Moon")
        self.assertEqual(server.online_catalog.title_query("禿頭"), "bald")

    def test_folded_spelling_rotates_on_partial_match(self):
        from urllib.parse import parse_qs, urlsplit
        calls = []
        def fetch(url):
            args = parse_qs(urlsplit(url).query)
            calls.append(args["query"][0])
            if args["query"] == ["Osaki Rei"]:
                return {"items": [{"id": 1, "name": "Osaki Sky"}]}
            if args["query"] == ["Rei Osaki"]:
                return {"items": [{"id": 2, "name": "Rei Osaki Style"}]}
            return {"items": [{"id": 3, "name": "Oosaki Rei Literal"}]}
        items, more = server.online_catalog.search("Oosaki Rei", "LORA", "", "", "civitai.red", fetch, str)
        self.assertEqual([i["id"] for i in items], [2, 1])
        self.assertEqual(calls, ["Osaki Rei", "Rei Osaki"])
        self.assertTrue(more)
        items2, more2 = server.online_catalog.search("Oosaki Rei", "LORA", "", more, "civitai.red", fetch, str)
        self.assertEqual([i["id"] for i in items2], [3])
        self.assertEqual(calls[-1], "Oosaki Rei")
        self.assertEqual(more2, "")

    def test_strong_title_and_trigger_do_not_fan_out(self):
        for item in [{"id":1,"name":"Crane / Aurora"},
                     {"id":2,"name":"Sky","modelVersions":[{"id":9,"trainedWords":["aurora_crane"]}]}]:
            get=Mock(return_value={"items":[item]})
            items,_=server.online_catalog.search("Aurora Crane","LORA","","","civitai.red",get,str)
            self.assertEqual(len(items),1)
            self.assertEqual(get.call_count,1)

    def test_cover_limit_stops_retries_across_cards(self):
        from urllib.error import HTTPError
        mod=server.online_catalog
        with patch.object(mod, "_read_disk_cache", return_value=None), patch.object(mod, "_fetch_cover_bytes") as fetch, \
             patch.object(mod, "_cover_failures", mod.OrderedDict()), patch.object(mod, "_cover_blocked", {}, create=True):
            fetch.side_effect=HTTPError("",429,"",{"Retry-After":"67"},None)
            for n in (1,2):
                with self.assertRaises(mod.CatalogLimited) as limited:
                    mod.cover(f"https://image.civitai.red/test/width=400/{n}.jpg",Mock(),retry=True)
                self.assertGreaterEqual(limited.exception.seconds,66)
            self.assertEqual(fetch.call_count,1)

    def test_cursor_cannot_switch_base_or_type(self):
        get=Mock(return_value={"items":[{"id":3,"name":"Autumn Rain"}],"metadata":{"nextCursor":"p"}})
        _,cursor=server.online_catalog.search("Autumn Rain","LORA","Pony","","civitai.red",get,str)
        with self.assertRaises(ValueError):
            server.online_catalog.search("Autumn Rain","LORA","Illustrious",cursor,"civitai.red",get,str)
        self.assertEqual(get.call_count,1)

    def test_rate_limit_honors_retry_after(self):
        from urllib.error import HTTPError
        with patch.object(server, "load_settings", return_value={}), patch.object(server, "_net_opener") as opener:
            opener.return_value.open.side_effect = HTTPError("", 429, "", {"Retry-After":"70"}, None)
            for query in ("a", "b"):
                result = server._handle_online_models({"query":[query]})
                self.assertFalse(result["ok"])
                self.assertGreaterEqual(result["retry_after"], 69)
            self.assertEqual(opener.return_value.open.call_count, 1)


class BusinessTests(unittest.TestCase):
    def test_download_history_limits_and_redaction(self):
        tasks = {i: {"id": i, "created_at": i // 2, "finished_at": 1, "status": "failed",
                     "cancel": True, "speed_mb": 4, "_internal": True,
                     "request": {"url": "private", "meta": {"versionId": i}},
                     "error": "example?token=fixture"} for i in range(75)}
        expected = sorted(tasks, key=lambda i: i // 2 or 1, reverse=True)
        with patch.object(server, "_downloads", tasks), patch.object(
                server, "_download_snapshot", wraps=server._download_snapshot) as snapshot:
            shown = server._handle_download_list()["downloads"]
            with server._downloads_lock:
                saved = server._persisted_download_rows_locked()
            self.assertEqual([r["id"] for r in shown], expected[:20])
            self.assertEqual([r["id"] for r in saved], expected[:30])
            for row in shown + saved:
                self.assertNotIn("_internal", row)
                self.assertNotIn("url", row["request"])
                self.assertEqual(row["error"], "example?token=***")
            self.assertTrue(all(not r["cancel"] and not r["speed_mb"] for r in saved))
            self.assertTrue(all(r["cancel"] and r["speed_mb"] == 4 for r in tasks.values()))
            self.assertEqual(snapshot.call_count, 50)

    def test_import_excludes_scan_and_returns_snapshots(self):
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        gallery = Mock()
        def run(on_progress):
            entered.set()
            on_progress("test", 1, 2)
            release.wait(5)
            finished.set()
            return 1
        gallery.import_history.side_effect = run
        service = gallery_operations.GalleryMaintenance(gallery)
        try:
            with ThreadPoolExecutor(8) as pool:
                results = list(pool.map(lambda _: service.start_import(), range(20)))
            self.assertEqual(sum(r["ok"] for r in results), 1)
            self.assertTrue(entered.wait(2))
            service.scan()
            gallery.prune_missing.assert_not_called()
            snapshot = service.status()
            snapshot["running"] = False
            self.assertTrue(service.status()["running"])
        finally:
            release.set()
            self.assertTrue(finished.wait(2))

    def test_failed_thread_start_can_retry(self):
        service = gallery_operations.GalleryMaintenance(Mock())
        with patch("threading.Thread.start", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                service.start_import()
        self.assertFalse(service.status()["running"])

    def test_concurrent_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "test.png"
            source.write_bytes(b"test")
            def export(_):
                return gallery_operations.export_images([1, 1, 1], lambda i: {"id": i, "path": source}, root)
            with ThreadPoolExecutor(6) as pool:
                files = {r["file"] for r in pool.map(export, range(12))}
            self.assertEqual(len(files), 12)
            for name in files:
                with zipfile.ZipFile(root / name) as z:
                    self.assertEqual(len(set(z.namelist())), 3)
                    self.assertIsNone(z.testzip())

    def test_presets(self):
        legacy = next(iter(negative_prompts.LEGACY_AUTO_NEGATIVES))
        for old, expected in [(legacy, "new"), ("", ""), ("personal", "personal")]:
            result = download_metadata.seed_prompt({"model_negative_prompts": {"m": old}}, "m", "new")
            self.assertEqual(result["model_negative_prompts"]["m"], expected)

    def test_lora_weights(self):
        for spec, expected in [("0.7:te=0.2", (0.2, 0.7)), ("0.7:unet=0", (0.7, 0.0)),
                               ("0.7:0.4", (0.7, 0.4))]:
            tag, = generation_request.prompt_lora_tags(f"<lora:test:{spec}>")
            self.assertEqual(generation_request.effective_lora_weights(tag), expected)

    def test_cancel_and_safety(self):
        for reason in [{"cancel_requested": True}, {"safety_interrupted": "stop"}, {"status": "canceled"}]:
            with patch.dict(jobs._jobs, {"test": reason}):
                with self.assertRaises(RuntimeError):
                    jobs._check_upscale_active("test")

    def test_mobile_gate_precedes_dispatch(self):
        handler = Mock(path="/api/generate")
        handler.server.mobile = True
        handler._mobile_gate.return_value = False
        server.Handler._route(handler, "POST")
        handler._body.assert_not_called()
        handler._mobile_gate.assert_called_once_with("/api/generate")

    def test_frontend_preset_parity(self):
        js = (ROOT / "client/web/negative_presets.js").read_text("utf-8")
        result = subprocess.check_output(["node", "-e", js + """
console.log(JSON.stringify([NEGATIVE_DEFAULTS, Object.fromEntries(STOCK_NEGATIVE_UPGRADES)]));"""])
        presets, old = json.loads(result)
        self.assertEqual(old, negative_prompts.STOCK_NEGATIVE_UPGRADES)
        for key, model in [("sdxl", "sdxl"), ("pony", "pony"), ("anima", "anima"),
                           ("moss", "moss_image"), ("sd15", "sd15"), ("generic", "generic")]:
            self.assertEqual(presets[key], negative_prompts.default_negative_for_model(model, family=model))
            self.assertNotIn("speech bubble", presets[key])
            self.assertNotIn("(text:", presets[key])
        # Old bloated text-suppression presets migrate cleanly to concise defaults, while custom negatives stay untouched.
        old_bloated = next(iter(negative_prompts.STOCK_NEGATIVE_UPGRADES))
        self.assertEqual(
            negative_prompts.upgrade_negative(old_bloated, "NoobAI-XL-v1.1.safetensors"),
            negative_prompts.NEGATIVE_SDXL_ANIME,
        )
        custom_neg, custom_cfg = negative_prompts.generation_conditioning(
            "1girl, solo", "lowres, blurry", "NoobAI-XL-v1.1.safetensors", 5.0
        )
        self.assertEqual(custom_neg, "lowres, blurry")
        self.assertEqual(custom_cfg, 5.0)

    def test_installer_strict_latest_catalog(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("installer_support_test", ROOT / "installer/installer_support.py")
        sup = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sup)
        cat = json.loads((ROOT / "installer/model-catalog.json").read_text("utf-8"))
        # Zero selected models must never touch the network.
        class FailOpener:
            def __init__(self):
                self.calls = 0
            def open(self, req, timeout=5):
                self.calls += 1
                raise OSError("offline")
        fo = FailOpener()
        sup.resolve_latest_catalog(cat, selected_ids=set(), strict=True, allow_network=True, opener=fo)
        self.assertEqual(fo.calls, 0)
        # Selected online models must fail closed when unreachable instead of downloading outdated entries, with localized messages.
        with self.assertRaises(ValueError) as err_en:
            sup.resolve_latest_catalog(cat, selected_ids={"animatrobo"}, strict=True, allow_network=True, opener=FailOpener(), language="en")
        self.assertIn("HuggingFace", str(err_en.exception))
        with self.assertRaises(ValueError) as err_zh:
            sup.resolve_latest_catalog(cat, selected_ids={"animatrobo"}, strict=True, allow_network=True, opener=FailOpener(), language="zh")
        self.assertIn("请检查网络连接后重试", str(err_zh.exception))
        with self.assertRaises(ValueError) as err_ja:
            sup.resolve_latest_catalog(cat, selected_ids={"ill"}, strict=True, allow_network=True, opener=FailOpener(), language="ja")
        self.assertIn("ネットワーク接続を確認して再試行してください", str(err_ja.exception))
        # Upstream HuggingFace resolver selects the highest semantic version and prefers suffix 'b'.
        class FakeResp:
            def __init__(self, obj):
                self._b = json.dumps(obj).encode("utf-8")
            def read(self, n=-1):
                return self._b
            def __enter__(self):
                return self
            def __exit__(self, *a):
                pass
        class FakeOpener:
            def open(self, req, timeout=5):
                if "huggingface.co/api/models/circlestone-labs/Anima" in req.full_url:
                    return FakeResp({
                        "sha": "abcdef1234567890abcdef1234567890abcdef12",
                        "siblings": [
                            {"rfilename": "split_files/diffusion_models/anima-turbo-v1.3.safetensors", "lfs": {"sha256": "a" * 64, "size": 4182230001}},
                            {"rfilename": "split_files/diffusion_models/anima-turbo-v1.3b.safetensors", "lfs": {"sha256": "b" * 64, "size": 4182230002}},
                        ],
                    })
                raise OSError("skip remote catalog")
        resolved = sup.resolve_latest_catalog(cat, selected_ids={"animatrobo"}, strict=True, allow_network=True, opener=FakeOpener())
        turbo = next(m for m in resolved["models"] if m["id"] == "animatrobo")
        self.assertEqual(turbo["name"], "Anima Turbo v1.3b")
        self.assertEqual(turbo["sha256"], "b" * 64)
        self.assertEqual(turbo["size"], 4182230002)
        import comfy_workflow
        self.assertTrue(comfy_workflow.is_anima_turbo_model("anima-turbo-v1.3b.safetensors"))
        self.assertFalse(comfy_workflow.is_anima_turbo_model("anima-base-v1.0.safetensors"))


if __name__ == "__main__":
    unittest.main()
