from artwork.catalog import get_artwork, register_artwork
from artwork.drafts import get_current_draft, save_draft
from artwork.revisions import get_revision, publish_revision
from artwork.rows import numbered_input, numbered_text
from workshop_web import Page, field_input, form, h, hidden, identifier, integer, link, table, textarea


_ROW_LABEL = '逐列字行（每行一个列号:字值）'


def artwork_form(db, fields):
    body = field_input('name', '画名') + textarea('row', _ROW_LABEL)
    return Page('登记原画', form('/artwork', body, '登记'))


def submit_artwork(db, fields):
    artwork, draft = register_artwork(db, fields.get('name'), numbered_input(fields.get('row')))
    body = identifier('原画号', 'artwork-id', artwork.id)
    body += identifier('当前稿号', 'draft-version', draft.version)
    body += link('打开改稿与发布', '/draft', artwork_id=artwork.id)
    return Page('已登记原画', body, {'artwork': artwork, 'draft': draft}, 201)


def _draft_page(artwork, draft):
    body = f'<p>{h(artwork.name)} · 原画 {artwork.id}</p>'
    body += identifier('当前稿号', 'draft-version', draft.version)
    fields = hidden('artwork_id', artwork.id) + hidden('seen_version', draft.version)
    fields += textarea('row', _ROW_LABEL, numbered_text(draft.row))
    body += form('/draft', fields, '保存改稿')
    body += form('/publish', fields, '发布所填字行')
    return Page('改稿与发布', body, {'artwork': artwork, 'draft': draft})


def draft_form(db, fields):
    artwork_id = integer(fields, 'artwork_id', optional=True)
    if artwork_id is None:
        return Page('按原画号打开工作稿', form('/draft', field_input('artwork_id', '原画号'),
                                                '打开', method='get'))
    return _draft_page(get_artwork(db, artwork_id), get_current_draft(db, artwork_id))


def submit_draft(db, fields):
    artwork_id = integer(fields, 'artwork_id')
    draft = save_draft(db, artwork_id, integer(fields, 'seen_version'), numbered_input(fields.get('row')))
    return _draft_page(get_artwork(db, artwork_id), draft)


def _revision_page(revision, status=200):
    body = identifier('冻结修订号', 'revision-id', revision.id)
    body += f'<p>{h(revision.name)} · 原画 {revision.artwork_id} · 所见稿 {revision.draft_version}</p>'
    body += table(('列', '冻结底字'), revision.row.numbered())
    body += f'<p>{link("按此修订校样", "/proof", revision_id=revision.id)}</p>'
    return Page('原画冻结修订', body, {'revision': revision}, status)


def submit_publish(db, fields):
    revision = publish_revision(db, integer(fields, 'artwork_id'), integer(fields, 'seen_version'),
                                numbered_input(fields.get('row')))
    return _revision_page(revision, 201)


def revision_page(db, fields):
    return _revision_page(get_revision(db, integer(fields, 'revision_id')))
