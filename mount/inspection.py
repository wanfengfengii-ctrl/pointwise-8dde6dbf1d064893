from dataclasses import dataclass
import json

from artwork.rows import LetterRow
from workshop_db import BusinessError


@dataclass(frozen=True)
class InspectionDifference:
    column: int
    expected: str
    actual: str


@dataclass(frozen=True)
class InspectionRecord:
    id: int
    piece_id: int
    revision_id: int
    observed: LetterRow
    cycle_id: int | None = None


def compare_observed_row(expected, report):
    if expected.width != report.row.width:
        raise BusinessError(422, 'report_width', '实报列数应与该件画幅一致。', width=expected.width)
    pairs = zip(expected.cells, report.row.cells, strict=True)
    return tuple(InspectionDifference(column, planned, actual)
                 for column, (planned, actual) in enumerate(pairs, 1) if planned != actual)


def initialize_inspections(db):
    db.execute('''CREATE TABLE IF NOT EXISTS mount_inspections (
        id INTEGER PRIMARY KEY,
        piece_id INTEGER NOT NULL REFERENCES fabrication_pieces(id),
        revision_id INTEGER NOT NULL REFERENCES artwork_revisions(id),
        observed TEXT NOT NULL,
        cycle_id INTEGER
    )''')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(mount_inspections)')}
    if 'cycle_id' not in columns:
        db.execute('ALTER TABLE mount_inspections ADD COLUMN cycle_id INTEGER')
    db.execute('CREATE INDEX IF NOT EXISTS mount_inspections_piece ON mount_inspections (piece_id, id)')


def insert_inspection(db, piece_id, revision_id, observed, cycle_id=None):
    cursor = db.execute('''INSERT INTO mount_inspections (piece_id, revision_id, observed, cycle_id)
                           VALUES (?, ?, ?, ?)''',
                        (piece_id, revision_id, json.dumps(observed.cells, ensure_ascii=False), cycle_id))
    return InspectionRecord(cursor.lastrowid, piece_id, revision_id, observed, cycle_id)


def _read_inspection(entry):
    return InspectionRecord(entry['id'], entry['piece_id'], entry['revision_id'],
                            LetterRow(tuple(json.loads(entry['observed']))), entry['cycle_id'])


def get_inspection(db, inspection_id):
    entry = db.execute('SELECT * FROM mount_inspections WHERE id = ?', (inspection_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'inspection_not_found', '验收号不存在。', inspection_id=inspection_id)
    return _read_inspection(entry)


def list_piece_inspections(db, piece_id):
    entries = db.execute('SELECT * FROM mount_inspections WHERE piece_id = ? ORDER BY id', (piece_id,))
    return tuple(_read_inspection(entry) for entry in entries)
