"""Synchronize rated classic demons in historical / Awarded order."""
import argparse
import importlib.util
import json
import os
import sqlite3
from pathlib import Path

from sync_pemons import builder, creator_names_from_search

ROOT = Path(__file__).resolve().parents[1]
ANCHOR = "15195827"  # Celestial Radiance by skitten
ORDER_VERSION = 1
CHECKPOINT = ROOT / ".sync-state/classic-progress.sqlite3"
LENGTHS = {"0": "Tiny", "1": "Short", "2": "Medium", "3": "Long", "4": "XL"}
spec = importlib.util.spec_from_file_location("classic_builder", ROOT / "src/assets/demon-create.py")
classic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(classic)


def is_classic(row):
    return row.get("15") in LENGTHS and row.get("17") == "1" and row.get("18") == "10"


def parse_page(raw):
    if raw == "-1":
        return None, [], None
    parts = raw.split("#")
    if len(parts) < 4:
        raise RuntimeError(f"Invalid classic search response: {raw[:80]!r}")
    rows = [builder._kv_block(item) for item in parts[0].split("|") if item]
    if any(not row.get("1", "").isdigit() or row.get("15") not in (*LENGTHS, "5")
           or not row.get("2") for row in rows):
        raise RuntimeError("Invalid classic search row")
    info = parts[3].split(":")
    if len(info) != 3 or not all(value.isdigit() for value in info):
        raise RuntimeError("Missing classic search pagination metadata")
    return raw, rows, tuple(map(int, info))


class Journal:
    """Durably store each validated page and completed metadata entry."""
    def __init__(self, path, scope):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS records (scope TEXT, key TEXT, value TEXT, PRIMARY KEY(scope,key))")
        self.scope = scope
        count = self.db.execute("SELECT COUNT(*) FROM records WHERE scope=?", (scope,)).fetchone()[0]
        if count:
            print(f"Resuming classic sync: {count} saved checkpoints.", flush=True)

    def get(self, key):
        row = self.db.execute("SELECT value FROM records WHERE scope=? AND key=?", (self.scope, key)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO records VALUES (?,?,?)",
                            (self.scope, key, json.dumps(value, ensure_ascii=False)))

    def clear(self):
        with self.db:
            self.db.execute("DELETE FROM records WHERE scope=?", (self.scope,))

    def close(self):
        self.db.close()


def page_key(search_type, page, filters):
    return json.dumps(["page", search_type, page, filters], sort_keys=True)


def request_page(search_type, page=0, **filters):
    response = builder._post(
        f"{builder.BASE}/getGJLevels21.php",
        data={"secret": builder.SECRET, "type": str(search_type), "str": "",
              "diff": "-2", "star": "1", "page": str(page),
              "gameVersion": "22", "binaryVersion": "51", **filters},
        headers=builder.HEADERS,
    )
    response.raise_for_status()
    return parse_page(response.text.strip())


class SearchCap(RuntimeError):
    pass


def scan(search_type, *, anchor=None, journal=None, **filters):
    """Keep actual server order; never use upload ID as an Awarded sort key."""
    found = {}
    seen = set()
    stalled = 0
    last_info = None
    for page in range(10000):
        key = page_key(search_type, page, filters)
        cached = journal.get(key) if journal else None
        if cached is not None:
            raw, rows, info = parse_page(cached)
            if page == 0 or page % 100 == 0:
                print(f"Classic: replaying saved {'Awarded' if search_type == 11 else 'rated'} page {page + 1} ({filters})", flush=True)
        else:
            print(f"Classic {'Awarded' if search_type == 11 else 'rated'} search, page {page + 1} ({filters})", flush=True)
            raw, rows, info = request_page(search_type, page, **filters)
        if raw is None:
            if page == 0:
                if anchor:
                    raise RuntimeError("Awarded returned no levels")
                # A length/tier filter may legitimately have no results.
                return found
            if last_info and last_info[0] != 9999 and last_info[1] + last_info[2] < last_info[0]:
                raise RuntimeError("Classic search ended before advertised total")
            if anchor:
                raise RuntimeError("Awarded ended before Celestial Radiance")
            return found
        total, offset, size = info
        if size <= 0 or offset != page * size:
            raise RuntimeError("Unexpected classic search pagination")
        last_info = info
        if not rows:
            if total == 0 and page == 0 and not anchor:
                return found
            raise RuntimeError("Unexpected empty classic search page")
        ids = {row["1"] for row in rows}
        stalled = stalled + 1 if not ids - seen else 0
        if stalled >= 3:
            raise RuntimeError("Classic search pagination stopped progressing")
        seen.update(ids)
        # Only commit a page after structural and pagination checks succeeded.
        if journal and cached is None:
            journal.put(key, raw)
        for row in rows:
            if not is_classic(row):
                continue
            found.setdefault(row["1"], (row, raw))
            if row["1"] == anchor:
                return found
        # GD may advertise the placeholder total 9999 for a large query.
        if total == 9999 and offset + size >= 9999 and search_type == 0:
            raise SearchCap("Rated search reached GD's 9999 boundary")
        if total != 9999 and offset + size >= total:
            if anchor:
                raise RuntimeError("Awarded ended before Celestial Radiance")
            return found
    raise RuntimeError("Classic search exceeded page limit")


def discover_rated(journal=None):
    """Complete independent rated search, split by length to avoid result caps."""
    result = {}
    for length in LENGTHS:
        try:
            result.update(scan(0, len=length, journal=journal))
        except SearchCap:
            for tier in range(1, 6):
                result.update(scan(0, len=length, demonFilter=str(tier), journal=journal))
    # The independent list can shift during a long scan; the Awarded
    # search itself proves that the anchor is rated.
    return result


def lookup_ids(ids, journal=None):
    """Refresh historical IDs in small batches without scanning all rated pages."""
    result = {}
    ids = list(ids)
    for start in range(0, len(ids), 10):
        group = ids[start:start + 10]
        filters = {"str": ",".join(group)}
        key = page_key(10, 0, filters)
        cached = journal.get(key) if journal else None
        raw, rows, _ = parse_page(cached) if cached is not None else request_page(10, **filters)
        if raw is None:
            raise RuntimeError(f"Could not verify existing classic IDs {group}")
        for row in rows:
            if row["1"] not in group:
                raise RuntimeError("ID lookup returned an unrelated level")
            if is_classic(row):
                result[row["1"]] = (row, raw)
        if journal and cached is None:
            journal.put(key, raw)
    return result


def ordered_ids(legacy, awarded):
    if not awarded or next(reversed(awarded)) != ANCHOR:
        raise RuntimeError("Cannot establish chronological order without Awarded anchor")
    return sorted(set(legacy) - set(awarded), key=int) + list(reversed(awarded))


def entry_from_search(level_id, record, old, number):
    row, raw = record
    name = creator_names_from_search(raw).get(row.get("6", ""), "")
    if not name and not (old or {}).get("creator"):
        name = builder._resolve_creator_name(level_id, int(row.get("6") or 0), 0, raw,
                                             allow_gdbrowser_fallback=True)
    custom = int(row.get("35") or 0)
    official = int(row.get("12") or 0)
    song_id = custom if custom else "OFFICIAL"
    if custom:
        song = builder._extract_song_meta_from_levels21(raw, custom)
        # Reuse known song metadata if the server doesn't include it.
        if (not song.get("name") or not song.get("artist")) and (
                not old or old.get("songID") != custom or not old.get("primarySong")):
            if custom not in builder.song_cache:
                builder.song_cache[custom] = builder._fetch_song(custom)
            fallback = builder.song_cache[custom]
            song = {"name": song.get("name") or fallback.get("name", ""),
                    "artist": song.get("artist") or fallback.get("artist", "")}
        primary, artist = song.get("name", ""), song.get("artist", "")
    else:
        primary, artist = builder.OFFICIAL_SONGS.get(official, ("", ""))
    fresh = {
        "number": number, "level": row["2"], "creator": name or "-",
        "ID": int(level_id), "difficulty": classic._difficulty_text(row),
        "rating": classic._rating_text(row), "userCoins": int(row.get("37") or 0),
        "length": LENGTHS[row["15"]], "objects": int(row.get("45") or 0),
        "twop": row.get("31") == "1", "primarySong": primary,
        "artist": artist, "songID": song_id,
    }
    # Keep manual NONG/UNKNOWN data and previously known uncapped object counts.
    entry = classic.merge_entries(old, fresh) if old else fresh
    entry["number"] = number
    entry.pop("rateDate", None)
    if entry.get("creator") in ("", "-", None):
        raise RuntimeError(f"Unresolved creator for {level_id}; preserving previous snapshot")
    return entry


def write_if_changed(path, content):
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(content, encoding="utf-8")
    os.replace(temp, path)


def sync(data_root=ROOT, full=False):
    # Separate runs against different checkouts and different modes.
    scope = json.dumps([str(data_root.resolve()), bool(full), ORDER_VERSION])
    journal = Journal(CHECKPOINT, scope)
    try:
        sync_with_journal(data_root, full, journal)
    except BaseException:
        print(f"Classic sync interrupted; checkpoints retained in {CHECKPOINT}", flush=True)
        raise
    else:
        journal.clear()
    finally:
        journal.close()


def sync_with_journal(data_root, full, journal):
    assets = data_root / "src/assets"
    output = assets / "demons.json"
    id_file = assets / "demon_ids.txt"
    order_file = assets / "demon-order.json"
    existing = json.loads(output.read_text(encoding="utf-8")) if output.exists() else []
    by_id = {str(entry["ID"]): entry for entry in existing}
    previous_ids = list(dict.fromkeys(id_file.read_text(encoding="utf-8-sig").split())) if id_file.exists() else []
    if any(not value.isdigit() for value in previous_ids):
        raise RuntimeError("Invalid demon_ids.txt")
    marker = json.loads(order_file.read_text(encoding="utf-8")) if order_file.exists() else {}
    initialized = marker == {"version": ORDER_VERSION, "anchor": int(ANCHOR)}
    awarded = scan(11, anchor=ANCHOR, journal=journal)
    print(f"Awarded scan complete: {len(awarded)} demons.", flush=True)
    anchor_row, anchor_raw = awarded[ANCHOR]
    if anchor_row["2"].casefold() != "celestial radiance":
        raise RuntimeError("Unexpected Awarded anchor name")
    if not initialized or full:
        rated = discover_rated(journal)
        print(f"Independent rated scan complete: {len(rated)} demons.", flush=True)
        # A complete independent search tells us which current rated demons
        # predate the Awarded feed. Do not infer this from their upload IDs.
        legacy = {key: value for key, value in rated.items() if key not in awarded}
        # Guard against a truncated search before replacing a large existing table.
        missing = (set(by_id) | set(previous_ids)) - set(rated) - set(awarded)
        if missing:
            print(f"Checking {len(missing)} previously known IDs missed by live searches.", flush=True)
            still_rated = lookup_ids(sorted(missing, key=int), journal)
            # Live search pages are not immutable. A verified rated level
            # belongs in the union, not in an exception.
            legacy.update(still_rated)
            print(f"Recovered {len(still_rated)} still-rated demons through ID lookup: "
                  f"{', '.join(still_rated)}", flush=True)
            if len(missing - set(still_rated)) > max(20, len(by_id) // 20):
                raise RuntimeError("Too many previously known demons could not be verified; preserving snapshot")
        # A level could have been rated during the independent scan. Check
        # the Awarded head again; newly rated levels belong at the end.
        head = scan_head(awarded)
        for key in head:
            legacy.pop(key, None)
        awarded = {**head, **{key: value for key, value in awarded.items() if key not in head}}
        if next(reversed(awarded)) != ANCHOR:
            raise RuntimeError("Awarded head unexpectedly contains the historical boundary")
    else:
        if ANCHOR not in previous_ids:
            raise RuntimeError("Initialized order is missing its anchor; rerun with --all")
        legacy_ids = previous_ids[:previous_ids.index(ANCHOR)]
        legacy = lookup_ids((key for key in legacy_ids if key not in awarded), journal)
        if len(set(legacy_ids) - set(legacy) - set(awarded)) > max(10, len(legacy_ids) // 20):
            raise RuntimeError("Unexpectedly many historical demons missing; preserving snapshot")
        missing_awarded = set(previous_ids[previous_ids.index(ANCHOR):]) - set(awarded)
        if missing_awarded:
            still_rated = lookup_ids(sorted(missing_awarded, key=int), journal)
            if still_rated:
                raise RuntimeError(f"Awarded omitted {len(still_rated)} still-rated demons; refusing to guess their order")
    # Refresh the live head even for a resumed daily scan. New levels
    # appearing while cached pages were collected must stay in Awarded.
    if initialized and not full:
        head = scan_head(awarded)
        for key in head:
            legacy.pop(key, None)
        awarded = {**head, **awarded}
    ids = ordered_ids(legacy, awarded)
    records = {**legacy, **awarded}
    result = []
    print(f"Preparing metadata for {len(ids)} classic demons.", flush=True)
    for number, key in enumerate(ids, 1):
        row, raw = records[key]
        old = by_id.get(key)
        cache_key = f"entry:{key}"
        cached = journal.get(cache_key)
        if cached and cached["row"] == row and cached["base"] == old:
            entry = dict(cached["entry"], number=number)
        else:
            entry = entry_from_search(key, (row, raw), old, number)
            journal.put(cache_key, {"row": row, "base": old, "entry": entry})
        result.append(entry)
        if number % 250 == 0 or number == len(ids):
            print(f"Classic metadata {number}/{len(ids)}", flush=True)
    removed = set(by_id) - set(ids)
    if removed:
        print(f"{len(removed)} previously listed demons not present in the rated snapshot.", flush=True)
    print(f"Classic demons: {len(legacy)} historical, {len(awarded)} Awarded, "
          f"{len(set(ids) - set(by_id))} new, "
          f"{sum(by_id.get(str(entry['ID'])) != entry for entry in result)} changed.", flush=True)
    write_if_changed(output, json.dumps(result, indent=2, ensure_ascii=False))
    write_if_changed(id_file, "".join(f"{key}\n" for key in ids))
    write_if_changed(order_file, json.dumps({"version": ORDER_VERSION, "anchor": int(ANCHOR)}) + "\n")


def scan_head(previous):
    """Read newly awarded head until we reach the earlier scan's first level."""
    result = {}
    first = next(iter(previous))
    for page in range(1000):
        raw, rows, _ = request_page(11, page)
        if raw is None or not rows:
            raise RuntimeError("Awarded head unavailable")
        for row in rows:
            if not is_classic(row):
                continue
            if row["1"] == first:
                return result
            result.setdefault(row["1"], (row, raw))
    raise RuntimeError("Could not reconcile Awarded head with earlier scan")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT)
    parser.add_argument("--all", action="store_true", help="Repeat independent rated discovery")
    args = parser.parse_args()
    sync(args.data_root.resolve(), args.all)
