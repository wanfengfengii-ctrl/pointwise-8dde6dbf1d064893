from artwork.revisions import get_revision
from exhibit.register import insert_handover
from exhibit.snapshots import build_exhibit_snapshot
from fabrication.register import get_piece
from mount.status import get_qualified_inspection
from press.store import collect_evidence, evidence_summary, open_press
from workshop_db import BusinessError, write_transaction


def handover_piece(db, piece_id, inspection_id=None):
    with write_transaction(db):
        piece = get_piece(db, piece_id)
        inspection = get_qualified_inspection(db, piece, inspection_id)
        evidence = None
        if piece.protected_run:
            with open_press() as press:
                record = collect_evidence(db, press, piece)
            if record.state == 'contact':
                raise BusinessError(409, 'press_contact', '本次作业已证触压保护列，整次失格，不得交展。',
                                    piece_id=piece.id, cycle_id=record.cycle_id,
                                    contacted=list(record.contacted))
            if not record.complete:
                raise BusinessError(409, 'press_evidence_incomplete', '保护作业取证不足，不能交展。',
                                    piece_id=piece.id, cycle_id=record.cycle_id,
                                    reasons=[reason['code'] for reason in record.reasons])
            if inspection.cycle_id != record.cycle_id:
                raise BusinessError(409, 'press_cycle_mismatch', '验收所据现场号与本次作业不符，按串用拒绝。',
                                    piece_id=piece.id, cycle_id=inspection.cycle_id,
                                    run_cycle_id=record.cycle_id)
            if not record.eligible:
                raise BusinessError(409, 'press_evidence_incomplete', '现场尚未封闭或取证不足，不能交展。',
                                    piece_id=piece.id, cycle_id=record.cycle_id,
                                    reasons=[reason['code'] for reason in record.reasons])
            evidence = evidence_summary(record)
            evidence['inspection_cycle_id'] = inspection.cycle_id
        revision = get_revision(db, piece.revision_id)
        return insert_handover(db, build_exhibit_snapshot(revision, piece, inspection, evidence))
