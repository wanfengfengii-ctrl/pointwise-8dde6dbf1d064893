from dataclasses import dataclass
import json

from artwork.rows import LetterRow, parse_numbered_row
from workshop_db import BusinessError, write_transaction


@dataclass(frozen=True)
class ArtworkDraft:
    artwork_id: int
    version: int
    row: LetterRow


def initialize_artwork_drafts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS artwork_drafts (
        artwork_id INTEGER PRIMARY KEY REFERENCES artworks(id),
        version INTEGER NOT NULL CHECK (version > 0),
        cells TEXT NOT NULL
    )''')


def create_initial_draft(db, artwork_id, row):
    db.execute('INSERT INTO artwork_drafts (artwork_id, version, cells) VALUES (?, 1, ?)',
               (artwork_id, json.dumps(row.cells, ensure_ascii=False)))
    return ArtworkDraft(artwork_id, 1, row)


def get_current_draft(db, artwork_id):
    entry = db.execute('SELECT * FROM artwork_drafts WHERE artwork_id = ?', (artwork_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'draft_not_found', '该原画号没有工作稿。', artwork_id=artwork_id)
    return ArtworkDraft(entry['artwork_id'], entry['version'], LetterRow(tuple(json.loads(entry['cells']))))


def require_current_draft(db, artwork_id, seen_version):
    draft = get_current_draft(db, artwork_id)
    if type(seen_version) is not int or seen_version != draft.version:
        raise BusinessError(409, 'stale_draft', '工作稿已更新，请重开改稿页。',
                            artwork_id=artwork_id, current_version=draft.version)
    return draft


def save_draft(db, artwork_id, seen_version, entries):
    with write_transaction(db):
        current = require_current_draft(db, artwork_id, seen_version)
        row = parse_numbered_row(entries)
        version = current.version + 1
        db.execute('UPDATE artwork_drafts SET version = ?, cells = ? WHERE artwork_id = ?',
                   (version, json.dumps(row.cells, ensure_ascii=False), artwork_id))
    return ArtworkDraft(artwork_id, version, row)
