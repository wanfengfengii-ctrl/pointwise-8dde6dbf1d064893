from contextlib import closing

from artwork.drafts import save_draft
from artwork.revisions import get_revision, publish_revision
from exhibit.handover import handover_piece
from exhibit.lookup import lookup_archive
from exhibit.workbench import initialize_workbench
from fabrication.pickup import pickup_piece
from mount.intake import inspect_piece
from mount.status import get_inspection_status
from tests.test_fabrication import issued_piece
from tests.test_proof import DatabaseTestCase, numbered
from workshop_db import connect


class ExhibitTests(DatabaseTestCase):
    def test_wrong_letter_blocks_handover(self):
        revision = self.revision()
        piece = issued_piece(self.db, revision.id).piece
        pickup_piece(self.db, piece.id)
        error = self.assert_business_error(409, 'inspection_mismatch', inspect_piece, self.db,
                                           piece.id, numbered('ABCD'))
        self.assertEqual(error['differences'], [{'column': 2, 'expected': 'X', 'actual': 'B'}])
        self.assertEqual(self.count('mount_inspections'), 0)
        self.assertFalse(get_inspection_status(self.db, piece.id).qualified)
        self.assert_business_error(409, 'inspection_required', handover_piece, self.db, piece.id)
        self.assertEqual(self.count('exhibit_handovers'), 0)

    def test_foreign_inspection(self):
        revision = self.revision()
        first = issued_piece(self.db, revision.id).piece
        second = issued_piece(self.db, revision.id).piece
        self.assertNotEqual(first.id, second.id)
        pickup_piece(self.db, second.id)
        other = inspect_piece(self.db, second.id, numbered('AXCD'))
        self.assert_business_error(409, 'foreign_inspection', handover_piece, self.db, first.id, other.id)
        self.assertFalse(get_inspection_status(self.db, first.id).qualified)
        self.assertTrue(get_inspection_status(self.db, second.id).qualified)
        self.assertEqual(self.count('exhibit_handovers'), 0)
        self.assertEqual(handover_piece(self.db, second.id, other.id).snapshot.inspection, other)

    def test_archive_after_reopen(self):
        old = self.revision()
        ticket = issued_piece(self.db, old.id)
        piece = ticket.piece
        pickup_piece(self.db, piece.id)
        inspection = inspect_piece(self.db, piece.id, numbered('AXCD'))
        handover = handover_piece(self.db, piece.id, inspection.id)
        updated = save_draft(self.db, old.artwork_id, old.draft_version, numbered('ZBCD'))
        new = publish_revision(self.db, old.artwork_id, updated.version, numbered('ZBCD'))
        self.assertNotEqual(new.id, old.id)
        self.db.close()
        initialize_workbench(self.path)
        with closing(connect(self.path)) as reopened:
            result = lookup_archive(reopened, handover.id)
            self.assertEqual(result.id, handover.id)
            self.assertEqual(result.snapshot.revision.id, old.id)
            self.assertEqual(result.snapshot.revision.name, '松风')
            self.assertEqual(result.snapshot.revision.row.cells, ('A', 'B', 'C', 'D'))
            self.assertEqual(result.snapshot.piece.id, piece.id)
            self.assertEqual(result.snapshot.piece.cells, ('X', None))
            self.assertEqual(result.snapshot.piece.start, 2)
            self.assertEqual(result.snapshot.inspection.id, inspection.id)
            self.assertEqual(result.snapshot.inspection.observed.cells, ('A', 'X', 'C', 'D'))
            self.assertEqual(get_revision(reopened, new.id).row.cells, ('Z', 'B', 'C', 'D'))

    def test_unknown_archive_does_not_write(self):
        self.assert_business_error(404, 'handover_not_found', lookup_archive, self.db, 300)
        self.assertEqual(self.count('exhibit_handovers'), 0)
