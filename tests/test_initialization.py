from contextlib import closing

from artwork.catalog import get_artwork
from artwork.drafts import get_current_draft, save_draft
from artwork.revisions import get_revision
from exhibit.handover import handover_piece
from exhibit.lookup import lookup_archive
from exhibit.workbench import initialize_workbench
from fabrication.issue import issue_piece
from fabrication.pickup import pickup_piece
from fabrication.register import get_piece
from mount.inspection import get_inspection
from mount.intake import inspect_piece
from proof.drafts import get_confirmation, get_proof_draft
from tests.test_fabrication import confirmed_job
from tests.test_proof import DatabaseTestCase, numbered
from workshop_db import connect


class InitializationTests(DatabaseTestCase):
    def test_repeat_init_keeps_user_work_and_original_ids(self):
        revision = self.revision()
        artwork = get_artwork(self.db, revision.artwork_id)
        updated = save_draft(self.db, artwork.id, revision.draft_version, numbered('YBCD'))
        confirmation = confirmed_job(self.db, revision.id, start=1, cells=(None, 'X', None))
        ticket = issue_piece(self.db, confirmation.id, confirmation.draft.version)
        pickup, _ = pickup_piece(self.db, ticket.piece.id)
        inspection = inspect_piece(self.db, ticket.piece.id, numbered('AXCD'))
        handover = handover_piece(self.db, ticket.piece.id, inspection.id)
        self.db.close()

        for run in range(2):
            with self.subTest(run=run):
                initialize_workbench(self.path)
                with closing(connect(self.path)) as db:
                    self.assertEqual(get_artwork(db, artwork.id), artwork)
                    self.assertEqual(get_current_draft(db, artwork.id), updated)
                    self.assertEqual(get_revision(db, revision.id), revision)
                    self.assertEqual(get_proof_draft(db, confirmation.draft.id), confirmation.draft)
                    self.assertEqual(get_confirmation(db, confirmation.id), confirmation)
                    self.assertEqual(get_piece(db, ticket.piece.id), ticket.piece)
                    stored_pickup = db.execute('SELECT id, piece_id FROM fabrication_pickups').fetchall()
                    self.assertEqual([tuple(row) for row in stored_pickup], [(pickup.id, ticket.piece.id)])
                    self.assertEqual(get_inspection(db, inspection.id), inspection)
                    self.assertEqual(lookup_archive(db, handover.id), handover)
                    self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
