import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_classic_demons as classic


def row(level_id, length="3", demon="1", stars="10"):
    return {"1": str(level_id), "2": "Level", "6": "8", "15": length,
            "17": demon, "18": stars, "43": "3", "35": "0", "12": "1"}


class ClassicSyncTests(unittest.TestCase):
    def test_only_rated_classic(self):
        self.assertTrue(classic.is_classic(row(1)))
        self.assertFalse(classic.is_classic(row(1, length="5")))
        self.assertFalse(classic.is_classic(row(1, demon="0")))
        self.assertFalse(classic.is_classic(row(1, stars="0")))

    def test_awarded_order_not_id_order(self):
        awarded = {"700": None, "20": None, classic.ANCHOR: None}
        self.assertEqual(classic.ordered_ids(["500", "9", "20"], awarded),
                         ["9", "500", classic.ANCHOR, "20", "700"])

    def test_missing_anchor_rejected(self):
        with self.assertRaises(RuntimeError):
            classic.ordered_ids(["1"], {"2": None})

    def test_scan_filters_and_stops_at_anchor(self):
        rows = [row(100), row(101, length="5"), row(classic.ANCHOR), row(200)]
        with patch.object(classic, "request_page", return_value=("raw", rows, (40, 0, 10))):
            found = classic.scan(11, anchor=classic.ANCHOR)
        self.assertEqual(list(found), ["100", classic.ANCHOR])

    def test_no_rate_date_preserve_manual_song(self):
        old = {"ID": 3, "creator": "Old", "songID": "NONG",
               "primarySong": "Manual", "artist": "Artist",
               "objects": 100000, "rateDate": "old"}
        record = (row(3), "#8:New:9#")
        entry = classic.entry_from_search("3", record, old, 6)
        self.assertEqual(entry["number"], 6)
        self.assertEqual(entry["creator"], "New")
        self.assertEqual(entry["songID"], "NONG")
        self.assertEqual(entry["primarySong"], "Manual")
        self.assertEqual(entry["objects"], 100000)
        self.assertNotIn("rateDate", entry)

    def test_scan_cannot_silently_truncate_awarded(self):
        with patch.object(classic, "request_page", return_value=("raw", [row(1)], (1, 0, 10))):
            with self.assertRaises(RuntimeError):
                classic.scan(11, anchor=classic.ANCHOR)


if __name__ == "__main__":
    unittest.main()
