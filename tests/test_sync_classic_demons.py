import sys
import tempfile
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

    def test_checkpoint_survives_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "progress.sqlite3"
            journal = classic.Journal(path, "test")
            key = classic.page_key(11, 0, {})
            journal.put(key, "saved response")
            journal.close()
            reopened = classic.Journal(path, "test")
            try:
                self.assertEqual(reopened.get(key), "saved response")
                reopened.clear()
                self.assertIsNone(reopened.get(key))
            finally:
                reopened.close()

    def test_resume_replays_page_without_network(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "progress.sqlite3"
            journal = classic.Journal(path, "test")
            raw = "1:123:2:Example:15:3:17:1:18:10###20:0:10"
            with patch.object(classic, "request_page", side_effect=[
                classic.parse_page(raw), RuntimeError("connection lost")
            ]):
                with self.assertRaises(RuntimeError):
                    classic.scan(11, anchor=classic.ANCHOR, journal=journal)
            journal.close()
            journal = classic.Journal(path, "test")
            anchor_raw = f"1:{classic.ANCHOR}:2:Celestial Radiance:15:3:17:1:18:10###20:10:10"
            try:
                with patch.object(classic, "request_page", return_value=classic.parse_page(anchor_raw)) as request:
                    found = classic.scan(11, anchor=classic.ANCHOR, journal=journal)
                request.assert_called_once_with(11, 1)
                self.assertEqual(list(found), ["123", classic.ANCHOR])
            finally:
                journal.close()

    def test_scan_cannot_silently_truncate_awarded(self):
        with patch.object(classic, "request_page", return_value=("raw", [row(1)], (1, 0, 10))):
            with self.assertRaises(RuntimeError):
                classic.scan(11, anchor=classic.ANCHOR)


if __name__ == "__main__":
    unittest.main()
