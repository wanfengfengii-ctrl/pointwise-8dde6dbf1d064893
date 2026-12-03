from fabrication.register import insert_piece
from fabrication.tickets import build_production_ticket
from proof.review import require_current_confirmation
from workshop_db import write_transaction


def issue_piece(db, confirmation_id, seen_version):
    with write_transaction(db):
        confirmation = require_current_confirmation(db, confirmation_id, seen_version)
        draft = confirmation.draft
        piece = insert_piece(db, confirmation.id, draft.requirements.revision_id,
                             draft.patch.start, draft.patch.cells, confirmation.projection.row)
        return build_production_ticket(piece)
