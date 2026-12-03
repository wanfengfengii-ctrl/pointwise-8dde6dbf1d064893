from dataclasses import dataclass

from artwork.drafts import create_initial_draft
from artwork.rows import parse_numbered_row
from workshop_db import BusinessError, write_transaction


@dataclass(frozen=True)
class Artwork:
    id: int
    name: str


def initialize_catalog(db):
    db.execute('''CREATE TABLE IF NOT EXISTS artworks (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL CHECK (length(name) > 0)
    )''')


def register_artwork(db, name, entries):
    if not isinstance(name, str) or not name.strip():
        raise BusinessError(422, 'invalid_name', '请填写画名。')
    row = parse_numbered_row(entries)
    name = name.strip()
    with write_transaction(db):
        cursor = db.execute('INSERT INTO artworks (name) VALUES (?)', (name,))
        artwork = Artwork(cursor.lastrowid, name)
        draft = create_initial_draft(db, artwork.id, row)
    return artwork, draft


def get_artwork(db, artwork_id):
    entry = db.execute('SELECT id, name FROM artworks WHERE id = ?', (artwork_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'artwork_not_found', '原画号不存在。', artwork_id=artwork_id)
    return Artwork(entry['id'], entry['name'])
