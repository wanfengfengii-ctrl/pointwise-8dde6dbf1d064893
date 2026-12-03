from dataclasses import asdict

from fabrication.register import get_piece
from mount.inspection import compare_observed_row, insert_inspection
from mount.reports import parse_observed_report
from workshop_db import BusinessError, write_transaction


def inspect_piece(db, piece_id, entries):
    with write_transaction(db):
        piece = get_piece(db, piece_id)
        report = parse_observed_report(entries, piece.expected.width)
        differences = compare_observed_row(piece.expected, report)
        if differences:
            raise BusinessError(409, 'inspection_mismatch', '现场实覆字行与该制片件的冻结要求不符。',
                                piece_id=piece.id, differences=[asdict(item) for item in differences])
        return insert_inspection(db, piece.id, piece.revision_id, report.row)
