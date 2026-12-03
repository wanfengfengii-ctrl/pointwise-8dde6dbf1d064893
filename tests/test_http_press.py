import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.test_http import ROOT, _response, running_workbench


class HttpProtectedRunTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self.db_path = root / 'http.sqlite3'
        self.previous_press = os.environ.get('WORKSHOP_PRESS_DB')
        os.environ['WORKSHOP_PRESS_DB'] = str(root / 'press.sqlite3')
        self.addCleanup(self._restore_press)

    def _restore_press(self):
        if self.previous_press is None:
            os.environ.pop('WORKSHOP_PRESS_DB', None)
        else:
            os.environ['WORKSHOP_PRESS_DB'] = self.previous_press

    def request(self, base, path, status=200, **kwargs):
        actual, body = _response(base + path, **kwargs)
        self.assertEqual(actual, status, body)
        return body

    def identifier(self, html, element):
        import re
        match = re.search(rf'<strong id="{re.escape(element)}">([0-9]+)</strong>', html)
        self.assertIsNotNone(match, f'Missing {element} in HTTP response')
        return int(match.group(1))

    def _protected_piece(self, base, sample):
        initial = self.request(base, '/api/artwork', 201, payload={
            'name': sample['name'], 'row': list(enumerate(sample['base'], 1)),
        })
        artwork_id = initial['artwork']['id']
        revision = self.request(base, '/api/publish', 201, payload={
            'artwork_id': artwork_id, 'seen_version': initial['draft']['version'],
            'row': list(enumerate(sample['base'], 1)),
        })['revision']
        preview = self.request(base, '/api/proof/preview', payload={
            'revision_id': revision['id'], 'target': list(enumerate(sample['target'], 1)),
            'protected': sample['protected'], 'start': sample['start'], 'cells': sample['cells'],
        })
        confirmation = self.request(base, '/api/proof/confirm', 201, payload={
            'proof_id': preview['draft']['id'], 'seen_version': preview['draft']['version'],
        })['confirmation']
        ticket = self.request(base, '/api/issue', 201, payload={
            'confirmation_id': confirmation['id'], 'seen_version': confirmation['draft']['version'],
            'protected_run': True,
        })['ticket']
        return artwork_id, revision, confirmation, ticket

    def test_clean_protected_run_archives_with_evidence(self):
        sample = json.loads((ROOT / 'samples' / 'single_piece.json').read_text(encoding='utf-8'))
        with running_workbench(self.db_path) as base:
            artwork_id, revision, confirmation, ticket = self._protected_piece(base, sample)
            piece_id = ticket['piece']['id']
            self.assertTrue(ticket['piece']['protected_run'])
            receipt = self.request(base, '/pickup', form={'piece_id': piece_id})
            self.assertIn('保护作业', receipt)
            self.assertIn('name="protected_run"', self.request(base, f'/issue?confirmation_id={confirmation["id"]}'))
            opened = self.request(base, '/api/press-run/open', 201, payload={'piece_id': piece_id})
            self.assertIsNotNone(opened['evidence']['cycle_id'])
            self.assertEqual(opened['evidence']['protected'], [3])
            blocked = self.request(base, '/api/press-run/press', payload={'piece_id': piece_id, 'columns': [3]})
            self.assertEqual(blocked['attempt']['contacted'], [3])
            self.assertTrue(blocked['attempt']['protective_contact'])
            self.request(base, '/api/press-run/press', payload={'piece_id': piece_id, 'columns': [2]})
            self.request(base, '/api/press-run/close', payload={'piece_id': piece_id})
            self.request(base, '/api/press-run/press', 409, payload={'piece_id': piece_id, 'columns': [2]})
            contact = self.request(base, '/api/inspection', 409, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': opened['evidence']['cycle_id'],
            })
            self.assertEqual(contact['error'], 'press_contact')
            self.assertEqual(contact['details']['contacted'], [3])
            missing = self.request(base, '/api/handover', 409, payload={'piece_id': piece_id})
            self.assertEqual(missing['error'], 'inspection_required')
            page = self.request(base, f'/api/press-run?piece_id={piece_id}')
            self.assertEqual(page['evidence']['state'], 'contact')
            self.assertIn('保护作业', page['evidence']['policy'])
            self.assertEqual(page['evidence']['reason_codes'], ['press_contact'])
            self.request(base, '/api/press-run?piece_id=999999', 404)

    def test_second_piece_clean_run_and_archive_survives_reopen(self):
        sample = json.loads((ROOT / 'samples' / 'single_piece.json').read_text(encoding='utf-8'))
        with running_workbench(self.db_path) as base:
            artwork_id, revision, confirmation, ticket = self._protected_piece(base, sample)
            piece_id = ticket['piece']['id']
            opened = self.request(base, '/api/press-run/open', 201, payload={'piece_id': piece_id})
            cycle_id = opened['evidence']['cycle_id']
            self.request(base, '/api/press-run/press', payload={'piece_id': piece_id, 'columns': [2]})
            self.request(base, '/api/press-run/close', payload={'piece_id': piece_id})
            acceptance = self.request(base, '/api/inspection', 201, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': cycle_id,
            })['inspection']
            self.assertEqual(acceptance['cycle_id'], cycle_id)
            handover = self.request(base, '/api/handover', 201, payload={
                'piece_id': piece_id, 'inspection_id': acceptance['id'],
            })['handover']
            handover_id = handover['id']
            before = self.request(base, f'/api/archive?handover_id={handover_id}')['handover']
            self.assertEqual(before['snapshot']['evidence']['cycle_id'], cycle_id)
            self.assertEqual(before['snapshot']['piece']['protected'], [3])
            # A settled site cannot be pressed after closing.
            self.request(base, '/api/press-run/press', 409, payload={'piece_id': piece_id, 'columns': [2]})
        with running_workbench(self.db_path) as base:
            found = self.request(base, f'/api/archive?handover_id={handover_id}')['handover']
            self.assertEqual(found, before)
            html = self.request(base, f'/archive?handover_id={handover_id}')
            self.assertIn('保护作业', html)
            self.assertIn('所据现场号', html)
            self.request(base, '/api/archive?handover_id=999999', 404)

    def test_invalid_columns_and_foreign_cycle_reference_are_rejected(self):
        sample = json.loads((ROOT / 'samples' / 'single_piece.json').read_text(encoding='utf-8'))
        with running_workbench(self.db_path) as base:
            _, revision, _, ticket = self._protected_piece(base, sample)
            piece_id = ticket['piece']['id']
            opened = self.request(base, '/api/press-run/open', 201, payload={'piece_id': piece_id})
            cycle_id = opened['evidence']['cycle_id']
            # A malformed press never reaches the press.
            self.request(base, '/api/press-run/press', 422, payload={'piece_id': piece_id, 'columns': []})
            self.request(base, '/api/press-run/close', payload={'piece_id': piece_id})
            # Using a foreign/unknown site number as the basis is misuse, not a clean run.
            misuse = self.request(base, '/api/inspection', 409, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': cycle_id + 100,
            })
            self.assertEqual(misuse['error'], 'press_cycle_mismatch')
            accepted = self.request(base, '/api/inspection', 201, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': cycle_id,
            })['inspection']
            self.request(base, '/api/handover', 201, payload={
                'piece_id': piece_id, 'inspection_id': accepted['id'],
            })

    def test_clean_run_without_press_and_misused_site(self):
        sample = json.loads((ROOT / 'samples' / 'single_piece.json').read_text(encoding='utf-8'))
        with running_workbench(self.db_path) as base:
            _, revision, _, ticket = self._protected_piece(base, sample)
            piece_id = ticket['piece']['id']
            opened = self.request(base, '/api/press-run/open', 201, payload={'piece_id': piece_id})
            cycle_id = opened['evidence']['cycle_id']
            self.request(base, '/api/press-run/press', 422, payload={'piece_id': piece_id, 'columns': []})
            self.request(base, '/api/press-run/close', payload={'piece_id': piece_id})
            misuse = self.request(base, '/api/inspection', 409, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': cycle_id + 100,
            })
            self.assertEqual(misuse['error'], 'press_cycle_mismatch')
            accepted = self.request(base, '/api/inspection', 201, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': cycle_id,
            })['inspection']
            self.request(base, '/api/handover', 201, payload={
                'piece_id': piece_id, 'inspection_id': accepted['id'],
            })

    def test_fixture_opened_uncovered_site_is_not_rescued(self):
        sample = json.loads((ROOT / 'samples' / 'single_piece.json').read_text(encoding='utf-8'))
        with running_workbench(self.db_path) as base:
            _, revision, _, ticket = self._protected_piece(base, sample)
            piece_id = ticket['piece']['id']
            # Arrange the physical site directly on the fixture with no paper before opening.
            from press.store import open_press
            with open_press() as press:
                cycle = press.new_cycle(4)
                press.open_gate(cycle['id'])
            opened = self.request(base, '/api/press-run/open', 201, payload={'piece_id': piece_id})
            self.assertEqual(opened['evidence']['cycle_id'], cycle['id'])
            self.assertFalse(opened['evidence']['complete'])
            refused = self.request(base, '/api/press-run/press', 409, payload={
                'piece_id': piece_id, 'columns': [2],
            })
            self.assertEqual(refused['error'], 'press_evidence_incomplete')
            self.request(base, '/api/press-run/close', payload={'piece_id': piece_id})
            # Later evidence cannot repair an uncovered opening point.
            refused = self.request(base, '/api/inspection', 409, payload={
                'piece_id': piece_id, 'observed': list(enumerate(sample['observed'], 1)),
                'cycle_id': cycle['id'],
            })
            self.assertEqual(refused['error'], 'press_evidence_incomplete')


if __name__ == '__main__':
    unittest.main()
