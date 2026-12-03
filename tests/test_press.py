import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from exhibit.handover import handover_piece
from exhibit.lookup import lookup_archive
from fabrication.issue import issue_piece
from fabrication.pickup import pickup_piece
from mount.intake import inspect_piece
from mount.status import get_inspection_status
from press.operations import close_press_run, open_press_run, press_run
from press.store import collect_evidence, evidence_summary, open_press
from proof.review import confirm_proof, review_proof
from tests.test_proof import DatabaseTestCase, numbered


class PressTestCase(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.press_dir = Path(directory.name)
        self.previous_press = os.environ.get('WORKSHOP_PRESS_DB')
        self.set_press_db('press.sqlite3')
        self.addCleanup(self._restore_press)

    def _restore_press(self):
        if self.previous_press is None:
            os.environ.pop('WORKSHOP_PRESS_DB', None)
        else:
            os.environ['WORKSHOP_PRESS_DB'] = self.previous_press

    def set_press_db(self, name):
        os.environ['WORKSHOP_PRESS_DB'] = str(self.press_dir / name)

    def protected_piece(self):
        revision = self.revision()
        draft, preview = review_proof(self.db, revision.id, numbered('AXCD'), [3], 2, ['X', None])
        self.assertTrue(preview.eligible)
        confirmation = confirm_proof(self.db, draft.id, draft.version)
        return issue_piece(self.db, confirmation.id, draft.version, protected_run=True).piece

    def evidence(self, piece):
        with open_press() as press:
            return collect_evidence(self.db, press, piece)


class ProtectedRunTests(PressTestCase):
    def test_complete_contact_free_run_is_accepted_and_archived(self):
        piece = self.protected_piece()
        pickup_piece(self.db, piece.id)
        run = open_press_run(self.db, piece)
        with open_press() as press:
            cycle = press.get_cycle(run.cycle_id)
        self.assertIsNotNone(cycle['paper_clamped_at'])
        self.assertLessEqual(cycle['paper_clamped_at'], cycle['opened_at'])
        result = press_run(self.db, piece, [2])
        self.assertEqual(result['contacted'], [2])
        self.assertFalse(result['protective_contact'])
        close_press_run(self.db, piece)
        inspection = inspect_piece(self.db, piece.id, numbered('AXCD'), run.cycle_id)
        self.assertEqual(inspection.cycle_id, run.cycle_id)
        handover = handover_piece(self.db, piece.id, inspection.id)
        self.assertEqual(handover.snapshot.evidence['cycle_id'], run.cycle_id)
        self.assertEqual(handover.snapshot.evidence['contacted'], [])
        self.assertTrue(handover.snapshot.evidence['complete'])
        self.assertEqual(lookup_archive(self.db, handover.id).snapshot.evidence['protected'], [3])

    def test_equal_letter_contact_on_protected_column_fails_whole_run(self):
        piece = self.protected_piece()
        run = open_press_run(self.db, piece)
        contact = press_run(self.db, piece, [3])
        self.assertTrue(contact['protective_contact'])
        self.assertEqual(contact['actual_contact'], [3])
        press_run(self.db, piece, [2])
        close_press_run(self.db, piece)
        error = self.assert_business_error(409, 'press_contact', inspect_piece, self.db, piece.id,
                                           numbered('AXCD'), run.cycle_id)
        self.assertEqual(error['contacted'], [3])
        self.assertEqual(self.count('mount_inspections'), 0)
        self.assert_business_error(409, 'inspection_required', handover_piece, self.db, piece.id)
        self.assertEqual(self.count('exhibit_handovers'), 0)

    def test_blocked_attempt_does_not_contact_artwork(self):
        piece = self.protected_piece()
        with open_press() as press:
            cycle = press.new_cycle(piece.expected.width)
            press.fit_guard(cycle['id'], [3])
            press.latch_guard(cycle['id'])
            press.place_paper(cycle['id'])
            press.clamp_paper(cycle['id'])
            press.open_gate(cycle['id'])
        run = open_press_run(self.db, piece)
        self.assertEqual(run.cycle_id, cycle['id'])
        stopped = press_run(self.db, piece, [2, 3])
        self.assertEqual(stopped['blocked'], [3])
        self.assertEqual(stopped['contacted'], [])
        self.assertFalse(stopped['protective_contact'])
        press_run(self.db, piece, [2])
        close_press_run(self.db, piece)
        inspection = inspect_piece(self.db, piece.id, numbered('AXCD'), run.cycle_id)
        self.assertEqual(inspection.cycle_id, run.cycle_id)
        self.assertTrue(get_inspection_status(self.db, piece.id).qualified)
        handover_piece(self.db, piece.id, inspection.id)

    def test_site_without_covering_paper_cannot_press_or_accept(self):
        piece = self.protected_piece()
        with open_press() as press:
            cycle = press.new_cycle(piece.expected.width)
            press.open_gate(cycle['id'])
        run = open_press_run(self.db, piece)
        self.assertEqual(run.cycle_id, cycle['id'])
        error = self.assert_business_error(409, 'press_evidence_incomplete', press_run,
                                           self.db, piece, [2])
        self.assertIn('press_paper', error['reasons'])
        close_press_run(self.db, piece)
        error = self.assert_business_error(409, 'press_evidence_incomplete', inspect_piece,
                                           self.db, piece.id, numbered('AXCD'))
        self.assertIn('press_paper', error['reasons'])
        self.assertEqual(self.count('mount_inspections'), 0)

    def test_open_needs_unknown_piece_404_and_only_once(self):
        piece = self.protected_piece()
        open_press_run(self.db, piece)
        self.assert_business_error(409, 'press_run_exists', open_press_run, self.db, piece)
        self.assertEqual(self.count('press_runs'), 1)

    def test_foreign_cycle_reference_is_rejected(self):
        piece = self.protected_piece()
        open_press_run(self.db, piece)
        press_run(self.db, piece, [2])
        close_press_run(self.db, piece)
        error = self.assert_business_error(409, 'press_cycle_mismatch', inspect_piece,
                                           self.db, piece.id, numbered('AXCD'), 999)
        self.assertEqual(error['cycle_id'], 999)
        self.assertEqual(self.count('mount_inspections'), 0)
        self.assertFalse(get_inspection_status(self.db, piece.id).qualified)

    def test_paper_marks_survive_a_paper_swap(self):
        piece = self.protected_piece()
        with open_press() as press:
            cycle = press.new_cycle(piece.expected.width)
            press.place_paper(cycle['id'])
            press.open_gate(cycle['id'])
        run = open_press_run(self.db, piece)
        with open_press() as press:
            press.foot_press(run.cycle_id, [3])
            press.place_paper(run.cycle_id)
            press.clamp_paper(run.cycle_id)
        self.assert_business_error(409, 'press_evidence_incomplete', press_run,
                                   self.db, piece, [2])
        close_press_run(self.db, piece)
        self.assert_business_error(409, 'press_contact', inspect_piece,
                                   self.db, piece.id, numbered('AXCD'))

    def test_normal_piece_has_no_press_site(self):
        revision = self.revision()
        draft, _ = review_proof(self.db, revision.id, numbered('AXCD'), [3], 2, ['X', None])
        confirmation = confirm_proof(self.db, draft.id, draft.version)
        piece = issue_piece(self.db, confirmation.id, draft.version).piece
        self.assertFalse(piece.protected_run)
        self.assert_business_error(409, 'not_protected_run', open_press_run, self.db, piece)
        inspection = inspect_piece(self.db, piece.id, numbered('AXCD'))
        self.assertIsNone(inspection.cycle_id)

    def test_evidence_summary_reports_policy_and_reasons(self):
        piece = self.protected_piece()
        summary = evidence_summary(self.evidence(piece))
        self.assertEqual(summary['state'], 'no_run')
        self.assertIn('保护作业', summary['policy'])
        self.assertEqual(summary['reason_codes'], ['press_run_missing'])
        self.assertEqual(summary['protected'], [3])

    def test_fixture_press_on_the_workbench_site_still_counts(self):
        piece = self.protected_piece()
        run = open_press_run(self.db, piece)
        with open_press() as press:
            press.foot_press(run.cycle_id, [3])
            press.foot_press(run.cycle_id, [2])
            press.close_gate(run.cycle_id)
        error = self.assert_business_error(409, 'press_contact', inspect_piece,
                                           self.db, piece.id, numbered('AXCD'))
        self.assertEqual(error['contacted'], [3])
        self.assertEqual(self.count('mount_inspections'), 0)
        self.assertEqual(self.count('exhibit_handovers'), 0)

    def test_second_piece_cannot_share_a_live_site(self):
        first = self.protected_piece()
        open_press_run(self.db, first)
        revision = self.revision()
        draft, _ = review_proof(self.db, revision.id, numbered('AXCD'), [3], 2, ['X', None])
        confirmation = confirm_proof(self.db, draft.id, draft.version)
        second = issue_piece(self.db, confirmation.id, draft.version, protected_run=True).piece
        self.assert_business_error(409, 'press_busy', open_press_run, self.db, second)
        close_press_run(self.db, first)
        reopened = open_press_run(self.db, second)
        self.assertNotEqual(reopened.cycle_id, self.get_first_cycle(first))

    def get_first_cycle(self, piece):
        return self.db.execute('SELECT cycle_id FROM press_runs WHERE piece_id = ?',
                               (piece.id,)).fetchone()[0]


if __name__ == '__main__':
    unittest.main()
