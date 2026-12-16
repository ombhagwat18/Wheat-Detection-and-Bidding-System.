"""SQLite storage for inspection history."""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS inspections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    batch_id TEXT,
    file_name TEXT NOT NULL,
    predicted_label TEXT NOT NULL,
    confidence REAL NOT NULL,
    uncertain INTEGER NOT NULL,
    probabilities TEXT NOT NULL,
    quality_warnings TEXT,
    model TEXT NOT NULL,
    notes TEXT
)
"""
COLUMNS = ["timestamp", "batch_id", "file_name", "predicted_label", "confidence", "uncertain",
           "probabilities", "quality_warnings", "model", "notes"]


class InspectionDB:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as c, c:
            c.execute(SCHEMA)

    def _conn(self):
        return sqlite3.connect(self.path)

    def add(self, file_name, predicted_label, confidence, uncertain, probabilities,
            quality_warnings, model, batch_id=None, notes=None):
        import json
        row = (datetime.now().isoformat(timespec="seconds"), batch_id, file_name, predicted_label,
               float(confidence), int(bool(uncertain)), json.dumps(probabilities),
               "; ".join(quality_warnings or []), model, notes)
        with closing(self._conn()) as c, c:
            # Parameterised insert: file names come from user uploads.
            cur = c.execute(f"INSERT INTO inspections ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})", row)
            return cur.lastrowid

    def fetch(self, label=None, since=None, until=None) -> pd.DataFrame:
        q, params = "SELECT * FROM inspections WHERE 1=1", []
        if label:
            q += " AND predicted_label = ?"
            params.append(label)
        if since:
            q += " AND timestamp >= ?"
            params.append(since)
        if until:
            q += " AND timestamp <= ?"
            params.append(until)
        with closing(self._conn()) as c:
            return pd.read_sql_query(q + " ORDER BY id DESC", c, params=params)

    def delete(self, ids):
        ids = [int(i) for i in ids]
        if not ids:
            return 0
        with closing(self._conn()) as c, c:
            return c.execute(f"DELETE FROM inspections WHERE id IN ({', '.join('?' * len(ids))})", ids).rowcount
