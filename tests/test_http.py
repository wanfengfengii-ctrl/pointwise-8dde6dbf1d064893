from contextlib import contextmanager
import json
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def running_workbench(db_path):
    process = subprocess.Popen(
        [sys.executable, '-B', '-m', 'exhibit.workbench', '--db', str(db_path), '--port', '0'],
        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, encoding='utf-8',
    )
    lines = Queue(maxsize=1)
    reader = Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        try:
            line = lines.get(timeout=10).strip()
        except Empty as error:
            raise AssertionError('HTTP service did not report a listening port') from error
        match = re.fullmatch(r'Serving (http://127\.0\.0\.1:[0-9]+)', line)
        if match is None:
            raise AssertionError(f'Unexpected startup line {line!r}, exit status {process.poll()!r}')
        yield match.group(1)
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        process.stdout.close()


def numbered_text(cells):
    return '\n'.join(f'{index}:{cell}' for index, cell in enumerate(cells, 1))


def _response(url, *, form=None, payload=None):
    headers = {}
    body = None
    if form is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        body = urlencode(form).encode('ascii')
    elif payload is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    request = Request(url, data=body, headers=headers)
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        text = response.read().decode('utf-8')
        if response.headers.get_content_type() == 'application/json':
            return response.code, json.loads(text)
        return response.code, text


class HttpTests(unittest.TestCase):
    def request(self, base, path, status=200, **kwargs):
        actual, body = _response(base + path, **kwargs)
        self.assertEqual(actual, status, body)
        return body

    def identifier(self, html, element):
        match = re.search(rf'<strong id="{re.escape(element)}">([0-9]+)</strong>', html)
        self.assertIsNotNone(match, f'Missing {element} in HTTP response')
        return int(match.group(1))

    def test_http_archive(self):
        sample = json.loads((ROOT / 'samples' / 'single_piece.json').read_text(encoding='utf-8'))
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / 'http.sqlite3'
            with running_workbench(db_path) as base:
                home = self.request(base, '/')
                self.assertIn('href="/artwork"', home)
                self.assertIn('name="row"', self.request(base, '/artwork'))
                initial = self.request(base, '/artwork', 201, form={
                    'name': sample['name'], 'row': numbered_text(sample['base']),
                })
                artwork_id = self.identifier(initial, 'artwork-id')
                version = self.identifier(initial, 'draft-version')
                edit = self.request(base, f'/draft?artwork_id={artwork_id}')
                self.assertIn(f'name="seen_version" value="{version}"', edit)
                published = self.request(base, '/publish', 201, form={
                    'artwork_id': artwork_id, 'seen_version': version, 'row': numbered_text(sample['base']),
                })
                revision_id = self.identifier(published, 'revision-id')
                self.assertIn(f'name="revision_id" type="text" value="{revision_id}"',
                              self.request(base, f'/proof?revision_id={revision_id}'))
                cells = '\n'.join('透' if letter is None else f'字:{letter}' for letter in sample['cells'])
                preview = self.request(base, '/proof/preview', form={
                    'revision_id': revision_id, 'target': numbered_text(sample['target']),
                    'protected': ','.join(map(str, sample['protected'])), 'start': sample['start'], 'cells': cells,
                })
                self.assertIn('<td>2</td><td>B</td><td>X</td><td>X</td><td>实格</td>', preview)
                self.assertIn('<td>3</td><td>C</td><td>C</td><td>C</td><td>保留底字</td>', preview)
                proof_id = self.identifier(preview, 'proof-id')
                proof_version = self.identifier(preview, 'proof-version')
                confirmation = self.request(base, '/proof/confirm', 201, form={
                    'proof_id': proof_id, 'seen_version': proof_version,
                })
                confirmation_id = self.identifier(confirmation, 'confirmation-id')
                issue = self.request(base, f'/issue?confirmation_id={confirmation_id}')
                self.assertIn(f'name="seen_version" value="{proof_version}"', issue)
                piece = self.request(base, '/issue', 201, form={
                    'confirmation_id': confirmation_id, 'seen_version': proof_version,
                })
                piece_id = self.identifier(piece, 'piece-id')
                receipt = self.request(base, '/pickup', form={'piece_id': piece_id})
                self.assertEqual(self.identifier(receipt, 'piece-id'), piece_id)
                self.assertIn('<tr><td>1</td><td>2</td><td>字:X</td></tr>', receipt)
                self.assertIn('<tr><td>2</td><td>3</td><td>透</td></tr>', receipt)
                self.assertIn('name="observed"', self.request(base, f'/inspection?piece_id={piece_id}'))
                refused = self.request(base, '/inspection', 409, form={
                    'piece_id': piece_id, 'observed': numbered_text(sample['base']),
                })
                self.assertIn('<tr><td>2</td><td>B</td><td>X</td></tr>', refused)
                status = self.request(base, f'/api/status?piece_id={piece_id}')['status']
                self.assertFalse(status['qualified'])
                self.assertEqual(status['inspections'], [])
                missing = self.request(base, '/api/handover', 409, payload={'piece_id': piece_id})
                self.assertEqual(missing['error'], 'inspection_required')
                acceptance = self.request(base, '/inspection', 201, form={
                    'piece_id': piece_id, 'observed': numbered_text(sample['observed']),
                })
                inspection_id = self.identifier(acceptance, 'inspection-id')
                handover = self.request(base, '/handover', 201, form={
                    'piece_id': piece_id, 'inspection_id': inspection_id,
                })
                handover_id = self.identifier(handover, 'handover-id')
                before = self.request(base, f'/api/archive?handover_id={handover_id}')['handover']
                new_entries = list(enumerate(sample['later'], 1))
                updated = self.request(base, '/api/draft', payload={
                    'artwork_id': artwork_id, 'seen_version': version, 'row': new_entries,
                })['draft']
                stale = self.request(base, '/api/publish', 409, payload={
                    'artwork_id': artwork_id, 'seen_version': version, 'row': list(enumerate(sample['base'], 1)),
                })
                self.assertEqual(stale['error'], 'stale_draft')
                new_revision = self.request(base, '/api/publish', 201, payload={
                    'artwork_id': artwork_id, 'seen_version': updated['version'], 'row': new_entries,
                })['revision']
                self.assertNotEqual(new_revision['id'], revision_id)
                self.assertEqual(new_revision['row']['cells'], ['Y', 'B', 'C', 'D'])

            with running_workbench(db_path) as base:
                found = self.request(base, f'/api/archive?handover_id={handover_id}')['handover']
                self.assertEqual(found, before)
                html = self.request(base, f'/archive?handover_id={handover_id}')
                self.assertEqual(self.identifier(html, 'revision-id'), revision_id)
                self.assertEqual(self.identifier(html, 'inspection-id'), inspection_id)
                self.assertEqual(self.identifier(html, 'piece-id'), piece_id)
                self.assertEqual(self.request(base, '/api/archive?handover_id=999999', 404)['error'],
                                 'handover_not_found')
                snapshot = found['snapshot']
                self.assertEqual(snapshot['piece']['confirmation_id'], confirmation_id)
                self.assertEqual(snapshot['piece']['revision_id'], revision_id)
                self.assertEqual(snapshot['inspection']['revision_id'], revision_id)
                self.assertEqual(snapshot['inspection']['piece_id'], piece_id)
                expected = {'base': ['A', 'B', 'C', 'D'], 'start': 2, 'cells': ['X', None]}
                actual = {'base': snapshot['revision']['row']['cells'], 'start': snapshot['piece']['start'],
                          'cells': snapshot['piece']['cells']}
                self.assertEqual(actual, expected)
                downstream_expected = {'handover_id': handover_id, 'revision_id': revision_id, 'piece_id': piece_id,
                                       'inspection_id': inspection_id, 'observed': ['A', 'X', 'C', 'D']}
                downstream_actual = {'handover_id': found['id'], 'revision_id': snapshot['revision']['id'],
                                     'piece_id': snapshot['piece']['id'], 'inspection_id': snapshot['inspection']['id'],
                                     'observed': snapshot['inspection']['observed']['cells']}
                self.assertEqual(downstream_actual, downstream_expected)

        event = {
            'case_id': 'v8.http_archive', 'input': sample, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['proof/coverage.py', 'fabrication/issue.py', 'mount/intake.py',
                           'exhibit/handover.py', 'exhibit/snapshots.py', 'exhibit/lookup.py', 'exhibit/workbench.py'],
            'oracle': '第 2 列落 X，第 3 列透出 C，片外 A 和 D 保留。按各办理响应的原号核对重开档案。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(event, ensure_ascii=False, separators=(',', ':')), flush=True)
