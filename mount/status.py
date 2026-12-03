from dataclasses import dataclass

from fabrication.register import get_piece
from mount.inspection import InspectionRecord, get_inspection, list_piece_inspections
from workshop_db import BusinessError


@dataclass(frozen=True)
class InspectionStatus:
    piece_id: int
    revision_id: int
    qualified: bool
    inspections: tuple[InspectionRecord, ...]


def get_inspection_status(db, piece_id):
    piece = get_piece(db, piece_id)
    inspections = tuple(item for item in list_piece_inspections(db, piece_id) if item.revision_id == piece.revision_id)
    return InspectionStatus(piece.id, piece.revision_id, bool(inspections), inspections)


def get_qualified_inspection(db, piece, inspection_id):
    if inspection_id is None:
        raise BusinessError(409, 'inspection_required', '交展时须提供该件的合格验收号。', piece_id=piece.id)
    try:
        inspection = get_inspection(db, inspection_id)
    except BusinessError as error:
        if error.code != 'inspection_not_found':
            raise
        raise BusinessError(409, 'inspection_required', '该验收号无正式合格记录。',
                            piece_id=piece.id, inspection_id=inspection_id) from error
    if inspection.piece_id != piece.id or inspection.revision_id != piece.revision_id:
        raise BusinessError(409, 'foreign_inspection', '该验收号不属于所办制片件及其原修订。',
                            piece_id=piece.id, inspection_id=inspection_id)
    return inspection
