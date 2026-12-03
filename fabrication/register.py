from dataclasses import dataclass
import json

from artwork.rows import LetterRow
from workshop_db import BusinessError


@dataclass(frozen=True)
class FabricationRecord:
    id: int
    confirmation_id: int
    revision_id: int
    start: int
    cells: tuple[str | None, ...]
    expected: LetterRow
    protected_run: bool = False
    protected: tuple[int, ...] = ()


@dataclass(frozen=True)
class PickupRecord:
    id: int
    piece_id: int


def initialize_fabrication(db):
    db.execute('''CREATE TABLE IF NOT EXISTS fabrication_pieces (
        id INTEGER PRIMARY KEY,
        confirmation_id INTEGER NOT NULL REFERENCES proof_confirmations(id),
        revision_id INTEGER NOT NULL REFERENCES artwork_revisions(id),
        start INTEGER NOT NULL CHECK (start > 0),
        cells TEXT NOT NULL,
        expected TEXT NOT NULL,
        protected_run INTEGER NOT NULL DEFAULT 0,
        protected TEXT NOT NULL DEFAULT '[]'
    )''')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(fabrication_pieces)')}
    if 'protected_run' not in columns:
        db.execute('ALTER TABLE fabrication_pieces ADD COLUMN protected_run INTEGER NOT NULL DEFAULT 0')
    if 'protected' not in columns:
        db.execute("ALTER TABLE fabrication_pieces ADD COLUMN protected TEXT NOT NULL DEFAULT '[]'")
    db.execute('''CREATE TABLE IF NOT EXISTS fabrication_pickups (
        id INTEGER PRIMARY KEY,
        piece_id INTEGER NOT NULL UNIQUE REFERENCES fabrication_pieces(id)
    )''')


def insert_piece(db, confirmation_id, revision_id, start, cells, expected, *, protected_run=False, protected=()):
    cursor = db.execute('''INSERT INTO fabrication_pieces
                           (confirmation_id, revision_id, start, cells, expected, protected_run, protected)
                           VALUES (?, ?, ?, ?, ?, ?, ?)''',
                        (confirmation_id, revision_id, start, json.dumps(cells, ensure_ascii=False),
                         json.dumps(expected.cells, ensure_ascii=False), 1 if protected_run else 0,
                         json.dumps(list(protected), ensure_ascii=False)))
    return FabricationRecord(cursor.lastrowid, confirmation_id, revision_id, start, tuple(cells), expected,
                             bool(protected_run), tuple(protected))


def get_piece(db, piece_id):
    entry = db.execute('SELECT * FROM fabrication_pieces WHERE id = ?', (piece_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'piece_not_found', '制片号不存在。', piece_id=piece_id)
    return FabricationRecord(entry['id'], entry['confirmation_id'], entry['revision_id'], entry['start'],
                             tuple(json.loads(entry['cells'])), LetterRow(tuple(json.loads(entry['expected']))),
                             bool(entry['protected_run']), tuple(json.loads(entry['protected'])))


def record_pickup(db, piece_id):
    db.execute('INSERT INTO fabrication_pickups (piece_id) VALUES (?) ON CONFLICT(piece_id) DO NOTHING', (piece_id,))
    entry = db.execute('SELECT id FROM fabrication_pickups WHERE piece_id = ?', (piece_id,)).fetchone()
    return PickupRecord(entry['id'], piece_id)
