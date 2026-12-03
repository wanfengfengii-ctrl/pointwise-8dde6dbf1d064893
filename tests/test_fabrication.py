from fabrication.issue import issue_piece
from fabrication.pickup import pickup_piece
from fabrication.register import get_piece
from mount.intake import inspect_piece
from mount.status import get_inspection_status
from proof.drafts import get_confirmation
from proof.review import confirm_proof, review_proof
from tests.test_proof import DatabaseTestCase, numbered


def confirmed_job(db, revision_id, *, start=2, cells=('X', None)):
    draft, _ = review_proof(db, revision_id, numbered('AXCD'), [3], start, cells)
    return confirm_proof(db, draft.id, draft.version)


def issued_piece(db, revision_id, *, start=2, cells=('X', None)):
    confirmation = confirmed_job(db, revision_id, start=start, cells=cells)
    return issue_piece(db, confirmation.id, confirmation.draft.version)


class FabricationTests(DatabaseTestCase):
    def test_stale_proof_issue(self):
        revision = self.revision()
        first = confirmed_job(self.db, revision.id)
        existing = issue_piece(self.db, first.id, first.draft.version)
        second_draft, preview = review_proof(self.db, revision.id, numbered('AYCD'), [3], 2, ['Y', None],
                                            proof_id=first.draft.id, seen_version=first.draft.version)
        self.assertEqual(preview.row.cells, ('A', 'Y', 'C', 'D'))
        self.assert_business_error(409, 'stale_confirmation', issue_piece, self.db, first.id, first.draft.version)
        second = confirm_proof(self.db, second_draft.id, second_draft.version)
        self.assertNotEqual(first.id, second.id)
        self.assert_business_error(409, 'stale_confirmation', issue_piece, self.db, first.id, first.draft.version)
        self.assert_business_error(409, 'stale_confirmation', issue_piece, self.db, second.id, first.draft.version)
        self.assertEqual(self.count('fabrication_pieces'), 1)
        self.assertEqual(get_confirmation(self.db, first.id), first)
        self.assertEqual(pickup_piece(self.db, existing.piece.id)[1], existing)
        self.assertEqual(issue_piece(self.db, second.id, second.draft.version).piece.cells, ('Y', None))

    def test_unconfirmed_draft_cannot_issue(self):
        revision = self.revision()
        draft, preview = review_proof(self.db, revision.id, numbered('AXCD'), [3], 2, ['X', None])
        self.assertTrue(preview.eligible)
        self.assert_business_error(409, 'unconfirmed_proof', issue_piece, self.db, draft.id, draft.version)
        self.assertEqual(self.count('fabrication_pieces'), 0)

    def test_issue_pickup_and_inspection(self):
        revision = self.revision()
        ticket = issued_piece(self.db, revision.id)
        piece = ticket.piece
        self.assertEqual((piece.revision_id, piece.start, piece.cells), (revision.id, 2, ('X', None)))
        self.assertEqual(piece.expected.cells, ('A', 'X', 'C', 'D'))
        pickup, picked_ticket = pickup_piece(self.db, piece.id)
        self.assertEqual(pickup.piece_id, piece.id)
        self.assertEqual(picked_ticket, ticket)
        self.assertEqual([(c.index, c.column, c.letter) for c in picked_ticket.cells], [(1, 2, 'X'), (2, 3, None)])
        self.assertFalse(get_inspection_status(self.db, piece.id).qualified)
        accepted = inspect_piece(self.db, piece.id, [(4, 'D'), (2, 'X'), (1, 'A'), (3, 'C')])
        self.assertEqual(accepted.observed.cells, ('A', 'X', 'C', 'D'))
        self.assertEqual((accepted.piece_id, accepted.revision_id), (piece.id, revision.id))
        status = get_inspection_status(self.db, piece.id)
        self.assertTrue(status.qualified)
        self.assertEqual(status.inspections, (accepted,))
        self.assertEqual(self.count('mount_inspections'), 1)
        self.assertEqual(get_piece(self.db, piece.id), piece)

    def test_leading_transparent_is_a_real_slot(self):
        revision = self.revision()
        ticket = issued_piece(self.db, revision.id, start=1, cells=(None, 'X', None))
        first, picked = pickup_piece(self.db, ticket.piece.id)
        self.assertEqual(picked.piece.cells, (None, 'X', None))
        self.assertEqual(picked.piece.start, 1)
        self.assertEqual([(c.index, c.column, c.letter) for c in picked.cells],
                         [(1, 1, None), (2, 2, 'X'), (3, 3, None)])
        self.assertEqual(pickup_piece(self.db, ticket.piece.id), (first, picked))
        self.assertEqual(self.count('fabrication_pickups'), 1)
        self.assertEqual(inspect_piece(self.db, ticket.piece.id, numbered('AXCD')).observed.cells,
                         ('A', 'X', 'C', 'D'))

    def test_unknown_pickup_does_not_write(self):
        self.assert_business_error(404, 'piece_not_found', pickup_piece, self.db, 400)
        self.assertEqual(self.count('fabrication_pickups'), 0)

    def test_missing_and_duplicate_columns_do_not_count(self):
        revision = self.revision()
        piece = issued_piece(self.db, revision.id).piece
        cases = [([(1, 'A'), (3, 'C'), (4, 'D')], []),
                 ([(1, 'A'), (1, 'A'), (3, 'C'), (4, 'D')], [1])]
        for entries, duplicates in cases:
            with self.subTest(entries=entries):
                error = self.assert_business_error(422, 'invalid_row', inspect_piece, self.db, piece.id, entries)
                self.assertEqual(error['missing'], [2])
                self.assertEqual(error['duplicate'], duplicates)
                self.assertEqual(self.count('mount_inspections'), 0)
                self.assertFalse(get_inspection_status(self.db, piece.id).qualified)
        accepted = inspect_piece(self.db, piece.id, numbered('AXCD'))
        self.assertEqual(get_inspection_status(self.db, piece.id).inspections, (accepted,))
