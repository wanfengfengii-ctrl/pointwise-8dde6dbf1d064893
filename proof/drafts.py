from dataclasses import asdict, dataclass
import json

from artwork.rows import LetterRow
from proof.coverage import CoverageProjection
from proof.requirements import CandidatePatch, ProofRequirements
from workshop_db import BusinessError


@dataclass(frozen=True)
class ProofDraft:
    id: int
    version: int
    requirements: ProofRequirements
    patch: CandidatePatch


@dataclass(frozen=True)
class ConfirmedProof:
    id: int
    draft: ProofDraft
    projection: CoverageProjection


def initialize_proofs(db):
    db.execute('''CREATE TABLE IF NOT EXISTS proof_drafts (
        id INTEGER PRIMARY KEY,
        version INTEGER NOT NULL CHECK (version > 0),
        revision_id INTEGER NOT NULL REFERENCES artwork_revisions(id),
        target TEXT NOT NULL,
        protected TEXT NOT NULL,
        start INTEGER NOT NULL CHECK (start > 0),
        cells TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS proof_confirmations (
        id INTEGER PRIMARY KEY,
        proof_id INTEGER NOT NULL REFERENCES proof_drafts(id),
        version INTEGER NOT NULL,
        revision_id INTEGER NOT NULL REFERENCES artwork_revisions(id),
        target TEXT NOT NULL,
        protected TEXT NOT NULL,
        start INTEGER NOT NULL,
        cells TEXT NOT NULL,
        projection TEXT NOT NULL,
        UNIQUE (proof_id, version)
    )''')


def _values(requirements, patch):
    return (requirements.revision_id, json.dumps(requirements.target.cells, ensure_ascii=False),
            json.dumps(requirements.protected), patch.start, json.dumps(patch.cells, ensure_ascii=False))


def _decode_draft(entry, proof_id):
    requirements = ProofRequirements(entry['revision_id'], LetterRow(tuple(json.loads(entry['target']))),
                                     tuple(json.loads(entry['protected'])))
    patch = CandidatePatch(entry['start'], tuple(json.loads(entry['cells'])))
    return ProofDraft(proof_id, entry['version'], requirements, patch)


def get_proof_draft(db, proof_id):
    entry = db.execute('SELECT * FROM proof_drafts WHERE id = ?', (proof_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'proof_not_found', '校样作业号不存在。', proof_id=proof_id)
    return _decode_draft(entry, entry['id'])


def save_proof_draft(db, requirements, patch, *, proof_id=None, seen_version=None):
    values = _values(requirements, patch)
    if proof_id is None:
        cursor = db.execute('''INSERT INTO proof_drafts (version, revision_id, target, protected, start, cells)
                               VALUES (1, ?, ?, ?, ?, ?)''', values)
        return ProofDraft(cursor.lastrowid, 1, requirements, patch)
    cursor = db.execute('''UPDATE proof_drafts
                           SET version = version + 1, revision_id = ?, target = ?, protected = ?, start = ?, cells = ?
                           WHERE id = ? AND version = ?''', (*values, proof_id, seen_version))
    if cursor.rowcount != 1:
        current = get_proof_draft(db, proof_id)
        raise BusinessError(409, 'stale_proof', '校样已更新，请重开最新草案。',
                            proof_id=proof_id, current_version=current.version)
    return ProofDraft(proof_id, seen_version + 1, requirements, patch)


def save_confirmation(db, draft, projection):
    values = _values(draft.requirements, draft.patch)
    db.execute('''INSERT INTO proof_confirmations
                  (proof_id, version, revision_id, target, protected, start, cells, projection)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(proof_id, version) DO NOTHING''',
               (draft.id, draft.version, *values, json.dumps(asdict(projection), ensure_ascii=False)))
    entry = db.execute('SELECT id FROM proof_confirmations WHERE proof_id = ? AND version = ?',
                       (draft.id, draft.version)).fetchone()
    return get_confirmation(db, entry['id'])


def get_confirmation(db, confirmation_id):
    entry = db.execute('SELECT * FROM proof_confirmations WHERE id = ?', (confirmation_id,)).fetchone()
    if entry is None:
        raise BusinessError(404, 'confirmation_not_found', '确认校样号不存在。', confirmation_id=confirmation_id)
    draft = _decode_draft(entry, entry['proof_id'])
    saved = json.loads(entry['projection'])
    projection = CoverageProjection(LetterRow(tuple(saved['row']['cells'])), tuple(saved['covered']),
                                    tuple(saved['protected_conflicts']), tuple(saved['differences']))
    return ConfirmedProof(entry['id'], draft, projection)
