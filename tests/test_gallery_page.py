"""Offline regression for grouped gallery pagination and indexed member lookup."""
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))
import gallery


class GalleryPageTests(unittest.TestCase):
    def test_filter_matches_whole_group_without_scanning_members(self):
        with sqlite3.connect(":memory:") as db, patch.object(gallery, "connect", return_value=nullcontext(db)):
            db.row_factory = sqlite3.Row
            gallery.init_db()
            db.executemany("INSERT INTO images(path,group_id,group_size,group_index,prompt) VALUES(?,?,?,?,?)", [
                ("first", "i:3", 2, 1, "match"), ("second", "i:3", 2, 0, ""),
                ("single", "i:3", 1, 0, "match"), ("empty", "", 2, 1, "match"),
                ("other", "other", 2, 0, "match"), ("last", "i:3", 2, 1, ""),
            ])
            db.commit()
            statements = []
            db.set_trace_callback(statements.append)
            page = gallery.list_images(grouped=True, query="match", offset=1, limit=3)
            self.assertEqual(page["total"], 4)
            self.assertEqual([item["id"] for item in page["items"]], [4, 3, 2])
            self.assertEqual([m["id"] for m in page["items"][2]["members"]], [2, 1, 6])
            self.assertNotIn("members", page["items"][0])
            lookups = [q for q in statements if " AS page_key" in q]
            self.assertEqual(len(lookups), 1, statements)
            plan = [row[3] for q in lookups for row in db.execute("EXPLAIN QUERY PLAN " + q)]
            self.assertFalse(any("SCAN images" in line for line in plan), plan)


if __name__ == "__main__":
    unittest.main()
