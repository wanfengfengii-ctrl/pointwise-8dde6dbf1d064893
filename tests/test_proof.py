from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from artwork.catalog import get_artwork, register_artwork
from artwork.drafts import get_current_draft, save_draft
from artwork.revisions import get_revision, publish_revision
from exhibit.workbench import initialize_workbench
from proof.drafts import get_proof_draft
from proof.review import confirm_proof, review_proof
from workshop_db import BusinessError, connect


def numbered(cells):
    return list(enumerate(cells, 1))


class DatabaseTestCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'workshop.sqlite3'
        initialize_workbench(self.path)
        self.db = connect(self.path)
        self.addCleanup(self.db.close)

    def revision(self, base='ABCD'):
        artwork, draft = register_artwork(self.db, '松风', numbered(base))
        return publish_revision(self.db, artwork.id, draft.version, numbered(base))

    def count(self, table):
        return self.db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def assert_business_error(self, status, code, action, *args, **kwargs):
        with self.assertRaises(BusinessError) as captured:
            action(*args, **kwargs)
        self.assertEqual((captured.exception.status, captured.exception.code), (status, code))
        return captured.exception.details


class ProofTests(DatabaseTestCase):
    def test_normal_preview(self):
        revision = self.revision()
        draft, preview = review_proof(self.db, revision.id, numbered('AXCD'), [3], 2, ['X', None])
        self.assertEqual(preview.row.cells, ('A', 'X', 'C', 'D'))
        self.assertEqual(preview.covered, (2,))
        self.assertEqual(preview.issue_columns, ())
        self.assertTrue(preview.eligible)
        self.assertEqual(get_proof_draft(self.db, draft.id), draft)
        confirmed = confirm_proof(self.db, draft.id, draft.version)
        self.assertEqual(confirmed.draft, draft)
        self.assertEqual(confirmed.projection, preview)
        self.assertEqual(confirm_proof(self.db, draft.id, draft.version), confirmed)
        self.assertEqual(self.count('proof_confirmations'), 1)

    def test_stale_artwork_publish(self):
        artwork, first = register_artwork(self.db, '同看一稿', numbered('ABCD'))
        self.assertEqual(get_artwork(self.db, artwork.id), artwork)
        self.assertEqual(get_current_draft(self.db, artwork.id), first)
        current = save_draft(self.db, artwork.id, first.version, numbered('ABCE'))
        self.assertGreater(current.version, first.version)
        revision = publish_revision(self.db, artwork.id, current.version, numbered('ABCE'))
        error = self.assert_business_error(409, 'stale_draft', publish_revision, self.db, artwork.id,
                                           first.version, numbered('ABCD'))
        self.assertEqual(error['current_version'], current.version)
        self.assert_business_error(409, 'stale_draft', save_draft, self.db, artwork.id,
                                   first.version, numbered('WXYZ'))
        self.assertEqual(self.count('artwork_revisions'), 1)
        self.assertEqual(get_revision(self.db, revision.id).row.cells, ('A', 'B', 'C', 'E'))
        self.assertEqual(get_current_draft(self.db, artwork.id), current)

    def test_invalid_row_does_not_publish(self):
        artwork, first = register_artwork(self.db, '空行复核', numbered('ABCD'))
        self.assert_business_error(422, 'invalid_row', publish_revision, self.db, artwork.id, first.version, [])
        self.assert_business_error(422, 'invalid_row', register_artwork, self.db, '不能登记', [(1, '')])
        self.assertEqual(self.count('artwork_revisions'), 0)
        self.assertEqual(self.count('artworks'), 1)
        self.assertEqual(self.count('artwork_drafts'), 1)

    def test_right_edge_and_overflow(self):
        revision = self.revision()
        draft, preview = review_proof(self.db, revision.id, numbered('ABCX'), [], 4, ['X'])
        self.assertEqual(preview.row.cells, ('A', 'B', 'C', 'X'))
        self.assertEqual(preview.covered, (4,))
        self.assertTrue(preview.eligible)
        self.assertEqual(confirm_proof(self.db, draft.id, draft.version).projection.row.cells, ('A', 'B', 'C', 'X'))
        error = self.assert_business_error(422, 'patch_outside', review_proof, self.db, revision.id,
                                           numbered('ABCX'), [], 4, ['X', None],
                                           proof_id=draft.id, seen_version=draft.version)
        self.assertEqual((error['last_column'], error['width']), (5, 4))
        self.assertEqual(get_proof_draft(self.db, draft.id), draft)
        self.assertEqual(self.count('proof_confirmations'), 1)

    def test_target_width_does_not_create_proof(self):
        revision = self.revision()
        details = self.assert_business_error(422, 'invalid_row', review_proof, self.db, revision.id,
                                             numbered('AXC'), [], 2, ['X', None])
        self.assertEqual(details['missing'], [4])
        self.assertEqual(self.count('proof_drafts'), 0)
        self.assertEqual(self.count('proof_confirmations'), 0)

    def test_opaque_equal_on_protected_cell(self):
        revision = self.revision()
        draft, preview = review_proof(self.db, revision.id, numbered('AXCD'), [3], 2, ['X', 'C'])
        self.assertEqual(preview.row.cells, ('A', 'X', 'C', 'D'))
        self.assertEqual(preview.covered, (2, 3))
        self.assertEqual(preview.protected_conflicts, (3,))
        self.assertEqual(preview.differences, ())
        self.assertFalse(preview.eligible)
        error = self.assert_business_error(409, 'proof_conflict', confirm_proof, self.db, draft.id, draft.version)
        self.assertEqual(error['columns'], (3,))
        self.assertEqual(self.count('proof_confirmations'), 0)
        self.assertEqual(self.count('fabrication_pieces'), 0)

    def test_outside_target_and_multiple_problem_reasons(self):
        revision = self.revision()
        draft, preview = review_proof(self.db, revision.id, numbered('AXCE'), [], 2, ['X', None])
        self.assertEqual(preview.row.cells, ('A', 'X', 'C', 'D'))
        self.assertEqual(preview.differences, (4,))
        self.assert_business_error(409, 'proof_conflict', confirm_proof, self.db, draft.id, draft.version)
        updated, preview = review_proof(self.db, revision.id, numbered('AXCE'), [3], 2, ['X', 'Y'],
                                        proof_id=draft.id, seen_version=draft.version)
        self.assertEqual(updated.version, draft.version + 1)
        self.assertEqual(preview.protected_conflicts, (3,))
        self.assertEqual(preview.differences, (3, 4))
        self.assertEqual(preview.issue_columns, (3, 4))
        self.assert_business_error(409, 'stale_proof', confirm_proof, self.db, draft.id, draft.version)
        self.assertEqual(self.count('proof_confirmations'), 0)
