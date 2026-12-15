"""Local SQLite cache of successful blendshape observations."""

import json
from pathlib import Path
import sqlite3

from .features import FeatureSchema, Observation, validate_vector


class FeatureCache:
    def __init__(self, path, extractor):
        self.path = Path(path)
        self.extractor = extractor
        self.signature = json.dumps(extractor.signature)
        self.db = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS schema_registry (
                    signature TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
                    schema_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS portraits (
                    source_sha256 TEXT NOT NULL, crop TEXT NOT NULL,
                    fingerprint TEXT NOT NULL REFERENCES schema_registry(fingerprint),
                    coefficients TEXT NOT NULL,
                    PRIMARY KEY (source_sha256, crop, fingerprint)
                );
            """)
            entry = self.db.execute(
                "SELECT fingerprint, schema_json FROM schema_registry WHERE signature=?",
                (self.signature,),
            ).fetchone()
            if entry:
                schema = FeatureSchema.from_dict(json.loads(entry[1]))
                if schema.fingerprint != entry[0]:
                    raise ValueError("Corrupt feature cache schema")
                self.extractor.bind_schema(schema)
        except Exception:
            self.db.close()
            raise
        return self

    def __exit__(self, *exc):
        self.db.close()

    def get(self, source_sha256, box):
        schema = self.extractor.schema
        if schema is None:
            return None
        entry = self.db.execute(
            "SELECT coefficients FROM portraits WHERE source_sha256=? AND crop=? AND fingerprint=?",
            (source_sha256, json.dumps(box), schema.fingerprint),
        ).fetchone()
        if entry is None:
            return None
        try:
            values = validate_vector(json.loads(entry[0]), len(schema.names))
        except (TypeError, ValueError):
            return None
        return Observation(values=values, schema=schema)

    def put(self, source_sha256, box, observation):
        schema = observation.schema
        if schema is None or observation.values is None or schema != self.extractor.schema:
            raise ValueError("Only successful compatible observations may be cached")
        values = validate_vector(observation.values, len(schema.names))
        with self.db:
            self.db.execute(
                "INSERT INTO schema_registry VALUES (?, ?, ?) ON CONFLICT(signature) DO NOTHING",
                (self.signature, schema.fingerprint, json.dumps(schema.to_dict())),
            )
            entry = self.db.execute("SELECT fingerprint FROM schema_registry WHERE signature=?",
                                    (self.signature,)).fetchone()
            if entry[0] != schema.fingerprint:
                raise ValueError("Conflicting schemas for the same Face Landmarker")
            self.db.execute(
                "INSERT OR REPLACE INTO portraits VALUES (?, ?, ?, ?)",
                (source_sha256, json.dumps(box), schema.fingerprint, json.dumps(values)),
            )
