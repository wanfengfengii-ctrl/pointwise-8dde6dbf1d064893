from artwork.revisions import get_revision
from exhibit.register import insert_handover
from exhibit.snapshots import build_exhibit_snapshot
from fabrication.register import get_piece
from mount.status import get_qualified_inspection
from workshop_db import write_transaction


def handover_piece(db, piece_id, inspection_id=None):
    with write_transaction(db):
        piece = get_piece(db, piece_id)
        inspection = get_qualified_inspection(db, piece, inspection_id)
        revision = get_revision(db, piece.revision_id)
        return insert_handover(db, build_exhibit_snapshot(revision, piece, inspection))
