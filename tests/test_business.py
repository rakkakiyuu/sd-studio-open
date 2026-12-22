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


if __name__ == "__main__":
    unittest.main()
