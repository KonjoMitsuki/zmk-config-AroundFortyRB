#!/usr/bin/env python3
"""Capture AroundForty RB presses into OneDrive and build a SQLite snapshot."""

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from uuid import uuid4

from read_poc import validate_recent
import usb_statistics as usb
from aroundforty_profile import DEFAULT

CAPTURE_FORMAT = "aroundforty-recent-capture"
# Keep the original USB format readable by existing installations.
WINDOWS_FORMATS = {"usb": usb.FORMAT, "ble": "aroundforty-windows-ble"}
GENERIC_FORMATS = {"usb": "keyscope-windows-usb", "ble": "keyscope-windows-ble"}
ROUTES = {name: route for formats in (WINDOWS_FORMATS, GENERIC_FORMATS) for route, name in formats.items()}
LABELS = {"usb": "USB", "ble": "Bluetooth LE"}
HISTORY_FILENAME = "analytics-dashboard.json"
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE segments (
    id INTEGER PRIMARY KEY,
    start_reason TEXT NOT NULL CHECK (start_reason IN ('first', 'unlinked', 'ambiguous'))
);
CREATE TABLE windows_sessions (
    id TEXT PRIMARY KEY REFERENCES captures(id),
    started_at TEXT NOT NULL,
    revision INTEGER NOT NULL,
    stats TEXT NOT NULL,
    transport TEXT NOT NULL CHECK(transport IN ('usb', 'ble'))
);
CREATE TABLE captures (
    id TEXT PRIMARY KEY,
    captured_at TEXT NOT NULL,
    segment_id INTEGER REFERENCES segments(id),
    event_count INTEGER NOT NULL,
    newest_sequence INTEGER NOT NULL,
    sha256 TEXT NOT NULL
);
CREATE TABLE presses (
    segment_id INTEGER NOT NULL REFERENCES segments(id),
    sequence INTEGER NOT NULL,
    uptime_ms INTEGER NOT NULL,
    position INTEGER NOT NULL,
    source INTEGER NOT NULL CHECK (source IN (0, 1)),
    layer_id INTEGER CHECK (layer_id BETWEEN 0 AND 254),
    capture_id TEXT NOT NULL REFERENCES captures(id),
    PRIMARY KEY (segment_id, sequence)
);
CREATE INDEX presses_fingerprint ON presses(sequence, uptime_ms, position, source);
CREATE VIEW gaps AS
SELECT segment_id, previous + 1 AS first_missing, sequence - 1 AS last_missing,
       sequence - previous - 1 AS missing_count
FROM (
    SELECT segment_id, sequence,
           lag(sequence, 1, 0) OVER (PARTITION BY segment_id ORDER BY sequence) AS previous
    FROM presses
)
WHERE sequence > previous + 1;
"""
INCOMING = """
CREATE TEMP TABLE incoming (
    sequence INTEGER PRIMARY KEY, uptime_ms INTEGER NOT NULL,
    position INTEGER NOT NULL, source INTEGER NOT NULL, layer_id INTEGER
);
"""


def log_status(logger, state, **fields):
    if logger:
        logger.info(json.dumps({"time": datetime.now().astimezone().isoformat(),
                                "state": state, **fields}))


def default_directory():
    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        root = os.environ.get(variable)
        if root and Path(root).is_dir():
            return Path(root) / "AroundFortyAnalytics"
    raise ValueError("OneDrive folder not found. Pass --directory with its full path.")


@contextmanager
def atomic_output(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="aroundforty-", suffix=".tmp", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            yield handle
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_capture(directory, recent):
    now = datetime.now(timezone.utc)
    capture_id = uuid4().hex
    doc = {
        "format": CAPTURE_FORMAT,
        "version": 1,
        "id": capture_id,
        "captured_at": now.isoformat(timespec="microseconds"),
        "recent": recent,
    }
    stamp = now.strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / "captures" / f"{stamp}-{capture_id}.json"
    with atomic_output(path) as handle:
        handle.write(json.dumps(doc, separators=(",", ":")).encode("utf-8") + b"\n")
    return path


def load_capture(path, profile=DEFAULT):
    limit = max(128 * 1024, 12 * profile.size ** 2 + 1024 * profile.size)
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"{path.name}: capture is too large")
    try:
        doc = json.loads(raw)
        if (not isinstance(doc, dict) or doc.get("format") not in (CAPTURE_FORMAT, *ROUTES)
                or type(doc.get("version")) is not int or doc["version"] != 1
                or not isinstance(doc.get("id"), str) or not re.fullmatch("[a-f0-9]{32}", doc["id"])):
            raise ValueError("invalid capture header")
        if doc.get("physical_layout_id", DEFAULT.layout_id) != profile.layout_id:
            raise ValueError("different keyboard layout")
        timestamp = datetime.fromisoformat(doc["captured_at"])
        if timestamp.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError("capture time must be UTC")
        if doc["format"] in ROUTES:
            started = datetime.fromisoformat(doc["started_at"])
            if (started.utcoffset() != timezone.utc.utcoffset(None)
                    or type(doc["revision"]) is not int or not 0 < doc["revision"] < 2**63):
                raise ValueError("invalid Windows session")
            doc["transport"] = ROUTES[doc["format"]]
            usb.validate_stats(doc["stats"], profile)
            return doc["id"], timestamp.isoformat(timespec="microseconds"), doc, hashlib.sha256(raw).hexdigest()
        if profile.layout_id != DEFAULT.layout_id:
            raise ValueError("legacy firmware captures are AroundForty only")
        recent = validate_recent(json.dumps(doc["recent"]))
        if recent.get("format") in ROUTES or recent["positions"] != 42:
            raise ValueError("expected the AroundForty RB 42-position layout")
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path.name}: {error}") from error
    return doc["id"], timestamp.isoformat(timespec="microseconds"), recent, hashlib.sha256(raw).hexdigest()


def match_segment(db):
    # Require at least one matching event and reject any conflicting shared sequence.
    candidates = db.execute("""
        WITH candidates AS (
            SELECT DISTINCT p.segment_id
            FROM incoming AS i
            JOIN presses AS p USING (sequence, uptime_ms, position, source)
        )
        SELECT candidate.segment_id
        FROM candidates AS candidate
        WHERE NOT EXISTS (
            SELECT 1 FROM incoming AS other
            JOIN presses AS old ON old.segment_id = candidate.segment_id AND old.sequence = other.sequence
            WHERE (old.uptime_ms, old.position, old.source) !=
                  (other.uptime_ms, other.position, other.source)
               OR (old.layer_id IS NOT NULL AND other.layer_id IS NOT NULL
                   AND old.layer_id != other.layer_id)
        )
        LIMIT 2
    """).fetchall()
    if len(candidates) == 1:
        return candidates[0][0]
    has_segments = db.execute("SELECT 1 FROM segments LIMIT 1").fetchone()
    reason = "ambiguous" if candidates else "unlinked" if has_segments else "first"
    return db.execute("INSERT INTO segments(start_reason) VALUES (?)", (reason,)).lastrowid


def ingest_windows(db, capture):
    capture_id, captured_at, doc, digest = capture
    revision = doc["revision"]
    previous = db.execute("""
        SELECT sha256, started_at, revision, stats, transport
        FROM captures LEFT JOIN windows_sessions USING(id) WHERE id = ?
    """, (capture_id,)).fetchone()
    count = sum(doc["stats"]["presses"])
    if previous:
        old_digest, started, old_revision, old_stats, old_transport = previous
        if old_digest == digest:
            return
        if started != doc["started_at"] or old_revision == revision or old_transport != doc["transport"]:
            raise ValueError(f"conflicting copies of capture {capture_id}")
        newer, older = doc["stats"], json.loads(old_stats)
        if old_revision > revision:
            newer, older = older, newer
        if not usb.contains_previous(newer, older):
            raise ValueError(f"conflicting copies of capture {capture_id}")
        if old_revision > revision:
            return
        db.execute("UPDATE captures SET captured_at=?, event_count=?, sha256=? WHERE id=?",
                   (captured_at, count, digest, capture_id))
    else:
        segment = db.execute("INSERT INTO segments(start_reason) VALUES ('unlinked')").lastrowid
        db.execute("INSERT INTO captures VALUES (?, ?, ?, ?, 0, ?)",
                   (capture_id, captured_at, segment, count, digest))
    db.execute("INSERT OR REPLACE INTO windows_sessions VALUES (?, ?, ?, ?, ?)",
               (capture_id, doc["started_at"], revision, json.dumps(doc["stats"], separators=(",", ":")),
                doc["transport"]))


def ingest(db, capture):
    capture_id, captured_at, recent, digest = capture
    if recent.get("format") in ROUTES:
        return ingest_windows(db, capture)
    previous = db.execute("SELECT sha256 FROM captures WHERE id = ?", (capture_id,)).fetchone()
    if previous:
        if previous[0] != digest:
            raise ValueError(f"conflicting copies of capture {capture_id}")
        return

    events = recent["events"]
    segment_id = None
    if events:
        db.execute("DELETE FROM incoming")
        layers = recent.get("layers", [None] * len(events))
        db.executemany("INSERT INTO incoming VALUES (?, ?, ?, ?, ?)",
                       ((*event, layer) for event, layer in zip(events, layers)))
        segment_id = match_segment(db)
    db.execute("INSERT INTO captures VALUES (?, ?, ?, ?, ?, ?)", (
        capture_id, captured_at, segment_id, len(events), recent["next_sequence"], digest,
    ))
    if events:
        db.execute("""
            INSERT INTO presses (segment_id, sequence, uptime_ms, position, source, layer_id, capture_id)
            SELECT ?, sequence, uptime_ms, position, source, layer_id, ? FROM incoming WHERE true
            ON CONFLICT(segment_id, sequence) DO UPDATE SET layer_id = excluded.layer_id
            WHERE presses.layer_id IS NULL AND excluded.layer_id IS NOT NULL
        """, (segment_id, capture_id))


def has_windows(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='windows_sessions'").fetchone()


def transport_column(db):
    # Databases generated before Bluetooth support only contain USB sessions.
    columns = db.execute("PRAGMA table_info(windows_sessions)")
    return "transport" if any(row[1] == "transport" for row in columns) else "'usb'"


def check_previous_publish(db, output):
    if not output.exists():
        return
    with closing(sqlite3.connect(output.resolve().as_uri() + "?mode=ro", uri=True)) as previous:
        present = dict(db.execute("SELECT id, sha256 FROM captures"))
        advanced = set()
        if has_windows(previous):
            sessions = previous.execute(f"""
                SELECT id, started_at, revision, stats, {transport_column(previous)} FROM windows_sessions
            """)
            for session, started, revision, stats, route in sessions:
                current = db.execute("SELECT started_at, revision, stats, transport FROM windows_sessions WHERE id=?",
                                     (session,)).fetchone()
                if current and current[0] == started and current[1] > revision and current[3] == route:
                    if not usb.contains_previous(json.loads(current[2]), json.loads(stats)):
                        raise ValueError(f"Windows session counters went backwards: {session}")
                    # A newer cumulative snapshot legitimately has a new digest.
                    advanced.add(session)
        for capture_id, digest in previous.execute("SELECT id, sha256 FROM captures"):
            if capture_id in advanced:
                continue
            if present.get(capture_id) != digest:
                raise ValueError("Previously published records are missing or changed. "
                                 "Check OneDrive sync before publishing again.")


def build_database(directory, output, *, publishing=False):
    capture_directory = directory / "captures"
    if capture_directory.resolve() in output.resolve().parents:
        raise ValueError("Choose an output path outside the captures folder.")
    paths = sorted(capture_directory.glob("*.json"))
    if not paths:
        raise ValueError(f"No captures found under {capture_directory}.")
    # Build outside the synced folder and publish only the closed, standalone database.
    with tempfile.TemporaryDirectory(prefix="aroundforty-db-") as scratch:
        generated = Path(scratch) / "analytics.sqlite3"
        with closing(sqlite3.connect(generated)) as db:
            db.executescript(SCHEMA + INCOMING)
            with db:
                for path in paths:
                    ingest(db, load_capture(path))
            if publishing:
                check_previous_publish(db, output)
            counts = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                      for table in ("captures", "presses", "segments", "gaps")]
            counts[1] += db.execute("""
                SELECT coalesce(sum(event_count), 0) FROM captures JOIN windows_sessions USING(id)
            """).fetchone()[0]
            summary = tuple(counts)
        with generated.open("rb") as source, atomic_output(output) as destination:
            shutil.copyfileobj(source, destination)
    return summary


def export_dashboard(database, output):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        # Keep all query results on the same database snapshot.
        db.execute("BEGIN")
        presses = [[0, 0] for _ in range(42)]
        for position, source, count in db.execute("""
            SELECT position, source, count(*) FROM presses GROUP BY position, source
        """):
            presses[position][source] = count
        transitions = [[0] * 42 for _ in range(42)]
        for origin, target, count in db.execute("""
            WITH ordered AS (
                SELECT position, sequence,
                       lag(position) OVER history AS origin,
                       lag(sequence) OVER history AS previous
                FROM presses
                WINDOW history AS (PARTITION BY segment_id ORDER BY sequence)
            )
            SELECT origin, position, count(*) FROM ordered
            WHERE previous + 1 = sequence GROUP BY origin, position
        """):
            transitions[origin][target] = count
        captures, first, last = db.execute("""
            SELECT count(*), min(captured_at), max(captured_at) FROM captures
        """).fetchone()
        segments = db.execute("SELECT count(*) FROM segments").fetchone()[0]
        gaps = db.execute("SELECT count(*) FROM gaps").fetchone()[0]
        position_counts = {}
        has_layers = any(column[1] == "layer_id" for column in db.execute("PRAGMA table_info(presses)"))
        if has_layers:
            for position, layer, count in db.execute("""
                SELECT position, layer_id, count(*) FROM presses WHERE layer_id IS NOT NULL
                GROUP BY position, layer_id
            """):
                position_counts.setdefault(position, {})[f"L{layer}"] = count
        layer_column = "presses.layer_id" if has_layers else "NULL"
        latest = db.execute(f"""
            SELECT captures.captured_at, presses.position, presses.source, {layer_column}
            FROM presses JOIN captures ON captures.id = presses.capture_id
            ORDER BY captures.captured_at DESC, presses.capture_id DESC, presses.sequence DESC
            LIMIT 50
        """).fetchall()
        windows = None
        saved = None
        counts = {"usb": 0, "ble": 0}
        if has_windows(db):
            for started, saved, payload, route in db.execute(f"""
                SELECT started_at, captured_at, stats, {transport_column(db)}
                FROM windows_sessions JOIN captures USING(id)
                ORDER BY captured_at, id
            """):
                first = min(first, started)
                windows = windows or usb.empty_stats()
                stats = json.loads(payload)
                counts[route] += sum(stats["presses"])
                usb.merge_stats(windows, stats)
    doc = {
        "format": "aroundforty-analytics-history",
        "version": 1,
        "physical_layout_id": "aroundforty-rb:matrix-v1",
        "first_capture": first,
        "last_capture": last,
        "captures": captures,
        "segments": segments,
        "gaps": gaps,
        "presses": presses,
        "transitions": transitions,
        "events": [event[:3] for event in latest],
        "event_layers": [event[3] for event in latest],
        "position_counts": position_counts,
    }
    if windows:
        usb.add_to_history(doc, windows, saved)
        # Retain the history v1 field name for existing dashboards.
        doc["windows_usb"].update(by_transport=counts, latest_transport=route)
    with atomic_output(output) as handle:
        handle.write(json.dumps(doc, separators=(",", ":")).encode("utf-8") + b"\n")


class Recorder:
    def __init__(self, directory, interval, logger=None, profile=DEFAULT):
        self.profile = profile
        self.directory = directory
        self.interval = interval
        self.logger = logger
        self.routes = {}
        self.current = None
        self.pending = {}
        self.deadline = 0

    def connect(self, handle, route="usb"):
        self.routes[handle] = route
        print(f"{self.profile.title} {LABELS[route]} detected.", flush=True)
        log_status(self.logger, "detected", transport=route)

    def input(self, handle, make, flags, now):
        route = self.routes[handle]
        # Windows can keep the paired BLE node around while USB is active.
        # Only reports determine which transport is in use. Never bridge a switch.
        switching = not self.current or self.current[0] != handle
        if switching:
            # A late release from the old endpoint must not interrupt the new one.
            if flags & 1:
                return
            capture_id, stats = uuid4().hex, usb.Statistics(self.profile)
        else:
            _, capture_id, stats = self.current
        revision = stats.revision
        stats.feed(make, flags, now)
        if stats.revision == revision:
            return
        if switching:
            self.current = (handle, capture_id, stats)
            stats.started = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            print(f"Recording {self.profile.title} via {LABELS[route]}.", flush=True)
            log_status(self.logger, "recording", transport=route)
        self.pending[capture_id] = (route, stats)

    def disconnect(self, handle):
        route = self.routes.pop(handle)
        if self.current and self.current[0] == handle:
            self.current = None
        print(f"{self.profile.title} {LABELS[route]} disconnected.", flush=True)
        log_status(self.logger, "disconnected", transport=route)
        self.tick(time.monotonic(), force=True)

    def tick(self, now, force=False):
        if force or now >= self.deadline:
            self.deadline = now + self.interval
            try:
                self.flush()
            except OSError as error:
                log_status(self.logger, "capture_error", detail=str(error))
                print(f"Save failed (will retry): {error}", file=sys.stderr, flush=True)

    def flush(self):
        for capture_id, (route, stats) in list(self.pending.items()):
            path = self.directory / "captures" / f"{route}-{capture_id}.json"
            formats = WINDOWS_FORMATS if self.profile.layout_id == DEFAULT.layout_id else GENERIC_FORMATS
            doc = dict(format=formats[route], version=1, id=capture_id, revision=stats.revision,
                       started_at=stats.started, captured_at=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                       physical_layout_id=self.profile.layout_id, stats=stats.stats)
            with atomic_output(path) as handle:
                handle.write(json.dumps(doc, separators=(",", ":")).encode("utf-8") + b"\n")
            del self.pending[capture_id]
            print(f"Saved {sum(stats.stats['presses'])} mapped presses this {LABELS[route]} session.", flush=True)


def capture(args, directory):
    from windows_usb import WindowsKeyboards
    logger = None
    if args.connection_log:
        args.connection_log.parent.mkdir(parents=True, exist_ok=True)
        logger = logging.getLogger("connection")
        logger.setLevel(logging.INFO)
        logger.addHandler(RotatingFileHandler(args.connection_log, maxBytes=4 * 1024 * 1024,
                                              backupCount=3, encoding="utf-8"))
    print(f"AroundFortyRB USB + Bluetooth LE statistics -> {directory}. Ctrl+C to save and stop.", flush=True)
    WindowsKeyboards().run(Recorder(directory, args.interval, logger))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="count matching USB and Bluetooth LE keyboards without registering for input")
    collect = sub.add_parser("capture", help="record Windows USB and Bluetooth LE keyboard statistics until Ctrl+C")
    collect.add_argument("--interval", type=int, default=10, metavar="SECONDS")
    collect.add_argument("--connection-log", type=Path, help="log connections and save errors locally")
    build = sub.add_parser("build", help="rebuild a closed SQLite snapshot from synced captures")
    target = build.add_mutually_exclusive_group(required=True)
    target.add_argument("--publish", action="store_true", help="replace analytics.sqlite3 in OneDrive (use one PC)")
    target.add_argument("--output", type=Path, help="build a separate SQLite file")
    export = sub.add_parser("export", help="export web dashboard JSON from an existing analytics.sqlite3")
    for command in (collect, build, export):
        command.add_argument("--directory", type=Path, help="shared capture folder (default OneDrive/AroundFortyAnalytics)")
    args = parser.parse_args()
    if args.command == "capture" and args.interval < 1:
        parser.error("--interval must be at least 1 second")
    try:
        if args.command == "check":
            from windows_usb import WindowsKeyboards
            WindowsKeyboards().run(None, check_only=True)
            return
        directory = args.directory or default_directory()
        if args.command == "capture":
            capture(args, directory)
        elif args.command == "build":
            output = directory / "analytics.sqlite3" if args.publish else args.output
            captures, presses, segments, gaps = build_database(directory, output, publishing=args.publish)
            print(f"{output}: {captures} captures, {presses} presses, {segments} segments, {gaps} gap ranges.")
        if args.command == "export" or (args.command == "build" and args.publish):
            dashboard = directory / HISTORY_FILENAME
            export_dashboard(directory / "analytics.sqlite3", dashboard)
            print(f"Open {dashboard} in the web dashboard.")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
