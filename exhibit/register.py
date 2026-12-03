from dataclasses import dataclass

from exhibit.snapshots import ExhibitSnapshot, decode_exhibit_snapshot, encode_exhibit_snapshot
from workshop_db import BusinessError


@dataclass(frozen=True)
class HandoverRecord:
    id: int
    snapshot: ExhibitSnapshot


def initialize_exhibit_register(db):
    db.execute('''CREATE TABLE IF NOT EXISTS exhibit_handovers (
        id INTEGER PRIMARY KEY,
        piece_id INTEGER NOT NULL REFERENCES fabrication_pieces(id),
        inspection_id INTEGER NOT NULL REFERENCES mount_inspections(id),
        snapshot TEXT NOT NULL
    )''')


def insert_handover(db, snapshot):
    cursor = db.execute('INSERT INTO exhibit_handovers (piece_id, inspection_id, snapshot) VALUES (?, ?, ?)',
                        (snapshot.piece.id, snapshot.inspection.id, encode_exhibit_snapshot(snapshot)))
    return HandoverRecord(cursor.lastrowid, snapshot)


def get_handover(db, handover_id):
    entry = db.execute('SELECT id, snapshot FROM exhibit_handovers WHERE id = ?', (handover_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'handover_not_found', '交展号不存在。', handover_id=handover_id)
    return HandoverRecord(entry['id'], decode_exhibit_snapshot(entry['snapshot']))
