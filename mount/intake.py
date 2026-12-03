from dataclasses import asdict

from fabrication.register import get_piece
from mount.inspection import compare_observed_row, insert_inspection
from mount.reports import parse_observed_report
from press.store import collect_evidence, open_press
from workshop_db import BusinessError, write_transaction


def _require_evidence(db, piece, cycle_id):
    """Gate formal acceptance on complete, contact-free evidence for this piece's own run."""
    with open_press() as press:
        evidence = collect_evidence(db, press, piece)
    if cycle_id is not None:
        own_cycle = evidence.cycle_id
        if own_cycle is None or cycle_id != own_cycle:
            raise BusinessError(409, 'press_cycle_mismatch',
                                '所据现场号不是本制片件的本次作业，按串用拒绝。',
                                piece_id=piece.id, cycle_id=cycle_id,
                                run_cycle_id=own_cycle)
    if evidence.state == 'contact':
        raise BusinessError(409, 'press_contact', '本次作业已证触压保护列，整次失格，不得验收。',
                            piece_id=piece.id, cycle_id=evidence.cycle_id,
                            contacted=list(evidence.contacted), protected=list(evidence.protected))
    if not evidence.complete:
        reasons = [reason['code'] for reason in evidence.reasons]
        raise BusinessError(409, 'press_evidence_incomplete', '保护作业取证不足，不能出正式验收号。',
                            piece_id=piece.id, cycle_id=evidence.cycle_id,
                            reasons=reasons, problems=[dict(reason) for reason in evidence.reasons])
    if not evidence.eligible:
        raise BusinessError(409, 'press_evidence_incomplete', '现场尚未封闭，不能出正式验收号。',
                            piece_id=piece.id, cycle_id=evidence.cycle_id,
                            reasons=['press_not_closed'])
    return evidence


def inspect_piece(db, piece_id, entries, cycle_id=None):
    with write_transaction(db):
        piece = get_piece(db, piece_id)
        if cycle_id is not None and not piece.protected_run:
            raise BusinessError(409, 'press_cycle_mismatch', '普通制片件没有保护现场，不能引为所据依据。',
                                piece_id=piece.id, cycle_id=cycle_id)
        report = parse_observed_report(entries, piece.expected.width)
        differences = compare_observed_row(piece.expected, report)
        if differences:
            raise BusinessError(409, 'inspection_mismatch', '现场实覆字行与该制片件的冻结要求不符。',
                                piece_id=piece.id, differences=[asdict(item) for item in differences])
        evidence = _require_evidence(db, piece, cycle_id) if piece.protected_run else None
        return insert_inspection(db, piece.id, piece.revision_id, report.row,
                                 evidence.cycle_id if evidence else None)
