"""Local-first statistics, with an optional directory of per-session replicas."""
from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
import json
import os
import sqlite3

from aroundforty_profile import DEFAULT
import record_recent as records
from usb_statistics import empty_stats, merge_stats

SCHEMA = """
CREATE TABLE files (
    path TEXT PRIMARY KEY, modified INTEGER NOT NULL, size INTEGER NOT NULL,
    session TEXT NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE outbox (name TEXT PRIMARY KEY, digest TEXT NOT NULL);
"""


def paths(home, folder, profile):
    # Separate both layouts and destinations. Never upload local-only history
    # (or another folder's pending writes) when the user chooses a new folder.
    key = profile.layout_id + "|" + (os.path.normcase(os.path.abspath(folder)) if folder else "")
    library = home / "libraries" / hashlib.sha256(key.encode()).hexdigest()[:24]
    return library, folder


class Library:
    """Owned by the sync worker. Only the capture worker writes local JSON."""
    def __init__(self, root, folder, profile=DEFAULT):
        self.profile = profile
        self.root, self.folder = root, folder
        self.local = root / "captures"
        self.shared = folder
        if folder and profile.layout_id != DEFAULT.layout_id:
            self.shared = folder / hashlib.sha256(profile.layout_id.encode()).hexdigest()[:20]
        self.local.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(root / "history.sqlite3")
        self.db.execute("PRAGMA foreign_keys=ON")
        if not self.db.execute("PRAGMA user_version").fetchone()[0]:
            self.db.executescript("BEGIN;" + records.SCHEMA + SCHEMA + "PRAGMA user_version=1; COMMIT;")
        self.db.executescript(records.INCOMING)
        self.modified = {p: (m, n) for p, m, n in self.db.execute("SELECT path, modified, size FROM files")}
        self.dirty = True
        self.legacy = {}

    def _load(self, path, local):
        stat = path.stat()
        stamp = stat.st_mtime_ns, stat.st_size
        if self.modified.get(str(path)) == stamp:
            return
        capture = records.load_capture(path, self.profile)
        with self.db:
            records.ingest(self.db, capture)
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)",
                            (str(path), *stamp, capture[0], capture[3]))
            if local and self.folder:
                self.db.execute("INSERT OR REPLACE INTO outbox VALUES (?,?)", (path.name, capture[3]))
        if capture[2].get("format") not in records.ROUTES:
            self.legacy.clear()
        self.modified[str(path)] = stamp
        self.dirty = True

    def _scan(self, directory, local):
        errors = []
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() != ".json":
                continue
            try:
                self._load(path, local)
            except (ValueError, OSError, sqlite3.Error) as error:
                errors.append(f"{path.name} · {error}")
        return errors

    def collect(self):
        return self._scan(self.local, True)

    def sync(self):
        if not self.folder:
            return []
        if not self.folder.is_dir():
            return ["保存先に接続できません。PC 内で保存を続けます。"]
        shared = self.shared / "captures"
        shared.mkdir(parents=True, exist_ok=True)
        errors = self._scan(shared, False)
        for name, digest in self.db.execute("SELECT name, digest FROM outbox").fetchall():
            source, destination = self.local / name, shared / name
            try:
                data = source.read_bytes()
                if hashlib.sha256(data).hexdigest() != digest:
                    continue  # A newer revision is awaiting local ingestion.
                if destination.exists():
                    old = records.load_capture(destination, self.profile)
                    current = self.db.execute("""
                        SELECT id, sha256, revision FROM captures JOIN windows_sessions USING(id)
                        WHERE id=(SELECT session FROM files WHERE path=?)
                    """, (str(source),)).fetchone()
                    if (not current or current[:2] != (old[0], digest)
                            or (old[3] != digest and old[2].get("revision", 0) >= current[2])):
                        raise ValueError("同名ファイルの内容が競合しています")
                    # Do not replace a conflicting file rejected by the scan.
                    records.ingest(self.db, old)
                with records.atomic_output(destination) as handle:
                    handle.write(data)
                with self.db:
                    self.db.execute("DELETE FROM outbox WHERE name=? AND digest=?", (name, digest))
            except (ValueError, OSError, sqlite3.Error) as error:
                errors.append(f"{name} · {error}")
        return errors

    def summary(self, days=0, source="all"):
        """Combine each Windows session once. Legacy rings are deduplicated on ingest."""
        profile = self.profile
        stats = empty_stats(profile)
        counts, daily, layers = Counter(), Counter(), {}
        cutoff = date.today() - timedelta(days=days - 1) if days else date.min
        local_only = source == "local"
        sessions = self.db.execute("""
            SELECT w.id, w.started_at, w.transport, w.stats, c.captured_at
            FROM windows_sessions w JOIN captures c USING(id)
            ORDER BY c.captured_at, w.id
        """)
        own = set()
        if local_only:
            own = {session for path, session in self.db.execute("SELECT path, session FROM files")
                   if os.path.dirname(path) == str(self.local)}
        last = None
        for session, start, route, payload, saved in sessions:
            if (local_only and session not in own) or source not in ("local", "all", route):
                continue
            day = datetime.fromisoformat(start).astimezone().date()
            if day < cutoff:
                continue
            values = json.loads(payload)
            merge_stats(stats, values)
            count = sum(values["presses"])
            counts[route] += count
            daily[day] += count
            last = saved
        for i, layer in enumerate(profile.layers):
            layers[layer] = [row[i] for row in stats["layers"]]
        if source == "all":
            since = cutoff.isoformat()
            daily_rows, edges = self._legacy(since)
            for day, pos, layer, count in daily_rows:
                stats["presses"][pos] += count
                counts["legacy"] += count
                daily[date.fromisoformat(day)] += count
                if layer is not None:
                    layers.setdefault(layer, [0] * profile.size)[pos] += count
            for a, b, count in edges:
                stats["transitions"][a][b] += count
        self.dirty = False
        return dict(stats=stats, counts=counts, layers=layers, daily=daily, latest=last,
                    files=self.db.execute("SELECT count(*) FROM captures").fetchone()[0],
                    pending=self.db.execute("SELECT count(*) FROM outbox").fetchone()[0])

    def _legacy(self, since):
        # Historical rings may contain millions of rows. Recompute only when
        # their files or the requested date range changes.
        if since not in self.legacy:
            daily_rows = self.db.execute("""
                SELECT date(c.captured_at, 'localtime') AS day, p.position, p.layer_id, count(*)
                FROM presses p JOIN captures c ON c.id=p.capture_id
                WHERE date(c.captured_at, 'localtime') >= ? GROUP BY day, p.position, p.layer_id
            """, (since,)).fetchall()
            edges = self.db.execute("""
                SELECT a.position, b.position, count(*) FROM presses a
                JOIN presses b ON a.segment_id=b.segment_id AND b.sequence=a.sequence+1
                JOIN captures ca ON ca.id=a.capture_id JOIN captures cb ON cb.id=b.capture_id
                WHERE date(ca.captured_at, 'localtime') >= ? AND date(cb.captured_at, 'localtime') >= ?
                GROUP BY a.position, b.position
            """, (since, since)).fetchall()
            self.legacy[since] = daily_rows, edges
        return self.legacy[since]
