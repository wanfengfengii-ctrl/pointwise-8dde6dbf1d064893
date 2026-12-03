from dataclasses import dataclass
import json

from artwork.catalog import get_artwork
from artwork.drafts import require_current_draft
from artwork.rows import LetterRow, parse_numbered_row
from workshop_db import BusinessError, write_transaction


@dataclass(frozen=True)
class ArtworkRevision:
    id: int
    artwork_id: int
    draft_version: int
    name: str
    row: LetterRow


def initialize_revisions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS artwork_revisions (
        id INTEGER PRIMARY KEY,
        artwork_id INTEGER NOT NULL REFERENCES artworks(id),
        draft_version INTEGER NOT NULL,
        name TEXT NOT NULL,
        cells TEXT NOT NULL
    )''')


def publish_revision(db, artwork_id, seen_version, entries):
    with write_transaction(db):
        artwork = get_artwork(db, artwork_id)
        draft = require_current_draft(db, artwork_id, seen_version)
        row = parse_numbered_row(entries)
        cursor = db.execute('''INSERT INTO artwork_revisions (artwork_id, draft_version, name, cells)
                               VALUES (?, ?, ?, ?)''',
                            (artwork.id, draft.version, artwork.name, json.dumps(row.cells, ensure_ascii=False)))
        return ArtworkRevision(cursor.lastrowid, artwork.id, draft.version, artwork.name, row)


def get_revision(db, revision_id):
    entry = db.execute('SELECT * FROM artwork_revisions WHERE id = ?', (revision_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'revision_not_found', '修订号不存在。', revision_id=revision_id)
    return ArtworkRevision(entry['id'], entry['artwork_id'], entry['draft_version'], entry['name'],
                           LetterRow(tuple(json.loads(entry['cells']))))
