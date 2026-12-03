from artwork.revisions import get_revision
from artwork.rows import input_lines, numbered_input, numbered_text
from proof.drafts import get_proof_draft
from proof.review import confirm_proof, review_proof
from workshop_db import BusinessError
from workshop_web import Page, field_input, form, h, hidden, identifier, integer, link, table, textarea


def _patch_input(value):
    if not isinstance(value, str):
        return value
    cells = []
    for index, line in enumerate(input_lines(value), 1):
        if line == '透':
            cells.append(None)
        elif line.startswith('字:'):
            cells.append(line[2:])
        else:
            raise BusinessError(422, 'invalid_patch', '片格逐行填 透 或 字:值。', cell=index)
    return cells


def _protected_input(value):
    if value is None or value == '':
        return []
    if isinstance(value, str):
        return [integer({'protected': term.strip()}, 'protected') for term in value.split(',')]
    return value


def proof_form(db, fields):
    proof_id = integer(fields, 'proof_id', optional=True)
    draft = get_proof_draft(db, proof_id) if proof_id is not None else None
    revision_id = draft.requirements.revision_id if draft else integer(fields, 'revision_id', optional=True)
    revision = get_revision(db, revision_id) if revision_id is not None else None
    body = ''
    controls = field_input('revision_id', '冻结修订号', revision_id if revision_id is not None else '')
    if revision:
        body += f'<p>{h(revision.name)} · 修订 {revision.id}</p>'
        body += table(('列', '底字'), revision.row.numbered())
    if draft:
        controls += hidden('proof_id', draft.id) + hidden('seen_version', draft.version)
        body += identifier('草案版本', 'proof-version', draft.version)
    target = numbered_text(draft.requirements.target) if draft else ''
    protected = ','.join(str(column) for column in draft.requirements.protected) if draft else ''
    patch = '\n'.join('透' if value is None else f'字:{value}' for value in draft.patch.cells) if draft else ''
    controls += textarea('target', '逐列目标（列号:字值）', target)
    controls += field_input('protected', '保护列（半角逗号分开）', protected, required=False)
    controls += field_input('start', '固定起列', draft.patch.start if draft else '')
    controls += textarea('cells', '连续片格（逐行填 透 或 字:值）', patch)
    body += form('/proof/preview', controls, '保存并试放')
    data = {'revision': revision, 'draft': draft}
    return Page('单幅校样', body, data)


def _projection_rows(base, draft, projection):
    covered = set(projection.covered)
    protected = set(projection.protected_conflicts)
    differences = set(projection.differences)
    for column, letter in base.numbered():
        issues = []
        if column in protected:
            issues.append('保护列被覆盖')
        if column in differences:
            issues.append('偏离目标')
        yield (column, letter, draft.requirements.target.cells[column - 1], projection.row.cells[column - 1],
               '实格' if column in covered else '保留底字', '、'.join(issues))


def submit_proof_preview(db, fields):
    draft, projection = review_proof(
        db, integer(fields, 'revision_id'), numbered_input(fields.get('target')),
        _protected_input(fields.get('protected')), integer(fields, 'start'), _patch_input(fields.get('cells')),
        proof_id=integer(fields, 'proof_id', optional=True), seen_version=integer(fields, 'seen_version', optional=True))
    revision = get_revision(db, draft.requirements.revision_id)
    body = identifier('校样作业号', 'proof-id', draft.id)
    body += identifier('所见版本', 'proof-version', draft.version)
    body += table(('列', '底字', '目标', '投影', '覆盖', '问题'), _projection_rows(revision.row, draft, projection))
    body += f'<p>{link("继续改校样", "/proof", proof_id=draft.id)}</p>'
    if projection.eligible:
        controls = hidden('proof_id', draft.id) + hidden('seen_version', draft.version)
        body += form('/proof/confirm', controls, '确认当前校样')
    else:
        body += '<p>请纠正问题列后重新试放。</p>'
    return Page('试放结果', body, {'draft': draft, 'projection': projection, 'eligible': projection.eligible})


def submit_proof_confirmation(db, fields):
    confirmation = confirm_proof(db, integer(fields, 'proof_id'), integer(fields, 'seen_version'))
    body = identifier('确认校样号', 'confirmation-id', confirmation.id)
    body += identifier('所见版本', 'proof-version', confirmation.draft.version)
    body += link('打开签片页', '/issue', confirmation_id=confirmation.id)
    return Page('校样已确认', body, {'confirmation': confirmation}, 201)
