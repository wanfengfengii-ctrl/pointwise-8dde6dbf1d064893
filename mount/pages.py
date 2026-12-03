from artwork.rows import numbered_input
from fabrication.register import get_piece
from mount.intake import inspect_piece
from mount.status import get_inspection_status
from press.store import collect_evidence, open_press
from workshop_db import BusinessError
from workshop_web import Page, error_page, field_input, form, h, hidden, identifier, integer, link, table, textarea


def _inspection_controls(piece, value, cycle_id=None):
    controls = hidden('piece_id', piece.id)
    if cycle_id is not None:
        controls += hidden('cycle_id', cycle_id)
    controls += textarea('observed', '现场实见（每行一个列号:字值）', value)
    return form('/inspection', controls, '提交实覆验收')


def inspection_form(db, fields):
    piece_id = integer(fields, 'piece_id', optional=True)
    if piece_id is None:
        return Page('按制片号打开实覆', form('/inspection', field_input('piece_id', '制片号'),
                                               '打开', method='get'))
    piece = get_piece(db, piece_id)
    body = identifier('制片号', 'piece-id', piece.id)
    body += f'<p>原画修订 {piece.revision_id} · 固定第 {piece.start} 列起正放</p>'
    cycle_id = None
    if piece.protected_run:
        with open_press() as press:
            evidence = collect_evidence(db, press, piece)
        cycle_id = evidence.cycle_id
        body += (f'<p>保护作业 · 冻结保护列 '
                 f'{",".join(map(str, piece.protected)) or "无"} · 现场号 {cycle_id if cycle_id is not None else "—"}</p>')
        body += f'<p>取证{"完整" if evidence.complete else "不足"} · '
        body += f'{"可出正式验收" if evidence.eligible else "不得验收"}</p>'
        if evidence.reasons:
            body += '<ul>' + ''.join(f'<li>{h(item["code"])}：{h(item["message"])}</li>'
                                     for item in evidence.reasons) + '</ul>'
        body += f'<p>{link("打开保护作业现场", "/press-run", piece_id=piece.id)}</p>'
    blank = '\n'.join(f'{column}:' for column in range(1, piece.expected.width + 1))
    body += _inspection_controls(piece, blank, cycle_id)
    return Page('填报现场实覆', body, {'piece': piece})


def submit_inspection(db, fields):
    piece_id = integer(fields, 'piece_id')
    cycle_id = integer(fields, 'cycle_id', optional=True)
    raw = fields.get('observed')
    try:
        inspection = inspect_piece(db, piece_id, numbered_input(raw), cycle_id)
    except BusinessError as error:
        if error.code not in {'invalid_row', 'inspection_mismatch', 'press_contact',
                              'press_evidence_incomplete', 'press_cycle_mismatch'}:
            raise
        page = error_page(error)
        body = f'<p>{h(error)}</p>'
        if error.code == 'inspection_mismatch':
            body += table(('问题列', '实际', '应有'), (
                (item['column'], item['actual'], item['expected']) for item in error.details['differences']
            ))
        elif error.code == 'press_contact':
            body += table(('项目', '读数'), (
                ('所据现场号', error.details.get('cycle_id')),
                ('触压保护列', ','.join(map(str, error.details.get('contacted') or []))),
                ('冻结保护列', ','.join(map(str, error.details.get('protected') or []))),
            ))
        elif error.code == 'press_evidence_incomplete':
            body += table(('项目', '读数'), (
                ('所据现场号', error.details.get('cycle_id')),
                ('挡办原因', ','.join(error.details.get('reasons') or [])),
            ))
        elif error.code == 'press_cycle_mismatch':
            body += table(('项目', '读数'), (
                ('所据现场号', error.details.get('cycle_id')),
                ('本件现场号', error.details.get('run_cycle_id')),
            ))
        else:
            body = page.body
        if isinstance(raw, str):
            body += _inspection_controls(get_piece(db, piece_id), raw, cycle_id)
        body += f'<p>{link("查看验收状态", "/status", piece_id=piece_id)}</p>'
        return Page('实覆未收', body, page.data, page.status)
    body = identifier('合格验收号', 'inspection-id', inspection.id)
    body += table(('列', '实覆字值'), inspection.observed.numbered())
    if inspection.cycle_id is not None:
        body += identifier('所据现场号', 'cycle-id', inspection.cycle_id)
    body += f'<p>{link("凭此验收交展", "/handover", piece_id=piece_id, inspection_id=inspection.id)}</p>'
    return Page('实覆已收', body, {'inspection': inspection}, 201)


def inspection_status_page(db, fields):
    piece_id = integer(fields, 'piece_id', optional=True)
    if piece_id is None:
        return Page('查看验收状态', form('/status', field_input('piece_id', '制片号'), '查询', method='get'))
    status = get_inspection_status(db, piece_id)
    body = identifier('制片号', 'piece-id', piece_id)
    if status.qualified:
        body += '<p>已有合格验收。</p><ul>'
        body += ''.join(f'<li>{link(f"用验收 {item.id} 交展", "/handover", piece_id=piece_id, inspection_id=item.id)}</li>'
                        for item in status.inspections)
        body += '</ul>'
    else:
        body += f'<p>欠验。{link("填报实覆", "/inspection", piece_id=piece_id)}</p>'
    return Page('制片验收状态', body, {'status': status})
