import argparse
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qsl, urlsplit

from artwork.catalog import initialize_catalog
from artwork.drafts import initialize_artwork_drafts
from artwork.pages import artwork_form, draft_form, revision_page, submit_artwork, submit_draft, submit_publish
from artwork.revisions import initialize_revisions
from exhibit.pages import archive_page, handover_form, submit_handover
from exhibit.register import initialize_exhibit_register
from fabrication.pages import issue_form, pickup_form, submit_issue, submit_pickup
from fabrication.register import initialize_fabrication
from mount.inspection import initialize_inspections
from mount.pages import inspection_form, inspection_status_page, submit_inspection
from press.pages import press_run_page, submit_close, submit_open, submit_press
from press.store import initialize_press_records
from proof.drafts import initialize_proofs
from proof.pages import proof_form, submit_proof_confirmation, submit_proof_preview
from workshop_db import BusinessError, connect, write_transaction
from workshop_web import Page, error_page, link, render_page


def initialize_workbench(db_path):
    with closing(connect(db_path)) as db, write_transaction(db):
        initialize_catalog(db)
        initialize_artwork_drafts(db)
        initialize_revisions(db)
        initialize_proofs(db)
        initialize_fabrication(db)
        initialize_inspections(db)
        initialize_exhibit_register(db)
        initialize_press_records(db)


def _home(db, fields):
    return Page('书画勘误作业台',
                '<p>登记转录并发布冻结修订，按更正单校样，经签片、领片和实覆后交展。</p>'
                f'<p>{link("登记一幅原画", "/artwork")} · {link("按交展号查档", "/archive")}</p>')


_ROUTES = {
    ('GET', '/'): _home,
    ('GET', '/artwork'): artwork_form,
    ('POST', '/artwork'): submit_artwork,
    ('GET', '/draft'): draft_form,
    ('POST', '/draft'): submit_draft,
    ('POST', '/publish'): submit_publish,
    ('GET', '/revision'): revision_page,
    ('GET', '/proof'): proof_form,
    ('POST', '/proof/preview'): submit_proof_preview,
    ('POST', '/proof/confirm'): submit_proof_confirmation,
    ('GET', '/issue'): issue_form,
    ('POST', '/issue'): submit_issue,
    ('GET', '/pickup'): pickup_form,
    ('POST', '/pickup'): submit_pickup,
    ('GET', '/inspection'): inspection_form,
    ('POST', '/inspection'): submit_inspection,
    ('GET', '/status'): inspection_status_page,
    ('GET', '/press-run'): press_run_page,
    ('POST', '/press-run/open'): submit_open,
    ('POST', '/press-run/press'): submit_press,
    ('POST', '/press-run/close'): submit_close,
    ('GET', '/handover'): handover_form,
    ('POST', '/handover'): submit_handover,
    ('GET', '/archive'): archive_page,
}


def dispatch_request(db, method, path, fields):
    handler = _ROUTES.get((method, path))
    if handler is None:
        raise BusinessError(404, 'route_not_found', '未找到该办理入口。')
    return handler(db, fields)


def _unique_fields(pairs):
    values = {}
    for name, value in pairs:
        if name in values:
            raise BusinessError(422, 'duplicate_field', '同一请求字段重复提交。', field=name)
        values[name] = value
    return values


def _form_values(text):
    return _unique_fields(parse_qsl(text, keep_blank_values=True, encoding='utf-8', errors='strict'))


class WorkbenchHandler(BaseHTTPRequestHandler):
    server_version = 'SongfengWorkbench/1'

    def do_GET(self):
        self._handle('GET')

    def do_POST(self):
        self._handle('POST')

    def _read_body(self):
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            raise BusinessError(400, 'invalid_length', '请求正文长度无效。')
        length = int(length)
        if length > 1024 * 1024:
            raise BusinessError(413, 'body_too_large', '请求正文超过 1 MiB。')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise BusinessError(400, 'incomplete_body', '请求正文不完整。')
        text = raw.decode('utf-8')
        content_type = self.headers.get_content_type()
        if content_type == 'application/json':
            result = json.loads(text, object_pairs_hook=_unique_fields)
            if not isinstance(result, dict):
                raise BusinessError(422, 'invalid_fields', 'JSON 正文须为对象。')
            return result
        if content_type == 'application/x-www-form-urlencoded':
            return _form_values(text)
        raise BusinessError(415, 'unsupported_media_type', '请使用表单或 JSON 请求正文。')

    def _handle(self, method):
        api = self.path.startswith('/api/')
        try:
            target = urlsplit(self.path)
            path = target.path[4:] if api else target.path
            fields = _form_values(target.query) if method == 'GET' else self._read_body()
            with closing(connect(self.server.db_path)) as db:
                page = dispatch_request(db, method, path, fields)
        except BusinessError as error:
            page = error_page(error)
        except (ValueError, UnicodeError, RecursionError):
            page = error_page(BusinessError(400, 'invalid_request', '无法解析请求内容。'))
        if api:
            body = json.dumps(page.data, ensure_ascii=False, default=asdict).encode('utf-8')
            content_type = 'application/json; charset=utf-8'
        else:
            body = render_page(page).encode('utf-8')
            content_type = 'text/html; charset=utf-8'
        self.send_response(page.status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)


def start_workbench(db_path, port=8000):
    initialize_workbench(db_path)
    with ThreadingHTTPServer(('127.0.0.1', port), WorkbenchHandler) as server:
        server.db_path = db_path
        print(f'Serving http://127.0.0.1:{server.server_port}', flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description='松风书画勘误作业台')
    parser.add_argument('--db', required=True, help='SQLite 账本路径')
    parser.add_argument('--port', type=int, default=8000, help='本机端口，0 为由系统分配')
    parser.add_argument('--init-only', action='store_true', help='只初始化账本')
    options = parser.parse_args()
    if not 0 <= options.port <= 65535:
        parser.error('--port 须在 0 至 65535 之间')
    if options.init_only:
        initialize_workbench(options.db)
    else:
        try:
            start_workbench(options.db, options.port)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
