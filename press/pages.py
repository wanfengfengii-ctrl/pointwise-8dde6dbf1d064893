from fabrication.register import get_piece
from press.operations import close_press_run, open_press_run, press_run
from press.store import POLICY, collect_evidence, evidence_summary, open_press
from workshop_web import Page, field_input, form, h, identifier, integer, link, table


_STANDARD = POLICY

_STATE_LABELS = {
    'normal': '普通作业',
    'no_run': '尚未开放现场',
    'missing': '现场号缺失',
    'incomplete': '取证不足',
    'open': '现场开放中',
    'closed': '现场已封闭',
    'contact': '已证触压，整次失格',
}


def _columns_input(value):
    if value is None or value == '':
        return []
    if isinstance(value, str):
        terms = [term.strip() for term in value.split(',') if term.strip()]
        return [integer({'column': term}, 'column') for term in terms]
    return value


def _evidence_page(db, piece):
    with open_press() as press:
        evidence = collect_evidence(db, press, piece)
    body = identifier('制片号', 'piece-id', piece.id)
    body += f'<p>原画修订 {piece.revision_id} · 固定第 {piece.start} 列起正放</p>'
    if piece.protected_run:
        body += f'<p>保护作业 · 冻结保护列 {",".join(map(str, piece.protected)) or "无"}</p>'
        body += identifier('现场号', 'cycle-id', evidence.cycle_id if evidence.cycle_id is not None else '')
        body += f'<p>现场状态：{h(_STATE_LABELS.get(evidence.state, evidence.state))}</p>'
    else:
        body += '<p>普通签片，无保护试压现场。</p>'
    body += '<h2>本次采用的作业口径</h2><p>' + h(_STANDARD) + '</p>'
    body += '<h2>取证依据</h2>'
    body += table(('项目', '读数'), (
        ('现场号', evidence.cycle_id if evidence.cycle_id is not None else '—'),
        ('画幅', evidence.width if evidence.width is not None else '—'),
        ('固定挡条列', ','.join(map(str, evidence.guard)) if evidence.guard else '—'),
        ('锁挡条序位', evidence.guard_latched_at if evidence.guard_latched_at is not None else '—'),
        ('开闸序位', evidence.opened_at if evidence.opened_at is not None else '—'),
        ('夹纸序位', evidence.paper_clamped_at if evidence.paper_clamped_at is not None else '—'),
        ('封闭序位', evidence.closed_at if evidence.closed_at is not None else '—'),
        ('压痕纸接触列', ','.join(map(str, evidence.paper_marks)) if evidence.paper_marks else '—'),
        ('请求列', ','.join(map(str, evidence.requested)) if evidence.requested else '—'),
        ('实际接触列', ','.join(map(str, evidence.contacted)) if evidence.contacted else '—'),
        ('被挡列', ','.join(map(str, evidence.blocked)) if evidence.blocked else '—'),
        ('整程依据完整', '是' if evidence.complete else '否'),
        ('可出正式验收', '是' if evidence.eligible else '否'),
    ))
    if evidence.attempts:
        body += '<h2>试压记录</h2>'
        body += table(('次', '序位', '请求', '被挡', '接触'), (
            (index, item['tick'], ','.join(map(str, item['requested'])),
             ','.join(map(str, item['blocked'])) or '—', ','.join(map(str, item['contacted'])) or '—')
            for index, item in enumerate(evidence.attempts, 1)
        ))
    if evidence.reasons:
        body += '<h2>挡办原因</h2><ul>'
        body += ''.join(f'<li>{h(reason["code"])}：{h(reason["message"])}</li>' for reason in evidence.reasons)
        body += '</ul>'
    return evidence, body


def _action_form(action, piece, label, extra=''):
    controls = field_input('piece_id', '制片号', piece.id)
    controls += extra
    return form(action, controls, label)


def press_run_page(db, fields):
    piece_id = integer(fields, 'piece_id', optional=True)
    if piece_id is None:
        return Page('按制片号打开保护作业', form('/press-run', field_input('piece_id', '制片号'), '打开',
                                                  method='get'))
    piece = get_piece(db, piece_id)
    evidence, body = _evidence_page(db, piece)
    if piece.protected_run:
        body += '<h2>办理</h2>'
        if evidence.run_id is None:
            body += _action_form('/press-run/open', piece, '开放本次现场')
        else:
            if evidence.state != 'contact' and evidence.closed_at is None:
                body += _action_form('/press-run/press', piece, '试压所报列',
                                     field_input('columns', '压下列（半角逗号分开）'))
            if evidence.closed_at is None:
                body += _action_form('/press-run/close', piece, '封闭现场')
            else:
                body += '<p>现场已封闭，该次不得再压。</p>'
        body += f'<p>{link("查看验收状态", "/status", piece_id=piece.id)} · '
        body += f'{link("填报实覆", "/inspection", piece_id=piece.id)}</p>'
    data = {'piece': piece, 'evidence': evidence_summary(evidence)}
    return Page('保护作业现场', body, data)


def submit_open(db, fields):
    piece = get_piece(db, integer(fields, 'piece_id'))
    open_press_run(db, piece)
    evidence, body = _evidence_page(db, piece)
    body += f'<p>{link("继续试压或封闭", "/press-run", piece_id=piece.id)}</p>'
    return Page('现场已开放', body, {'piece': piece, 'evidence': evidence_summary(evidence)}, 201)


def submit_press(db, fields):
    piece = get_piece(db, integer(fields, 'piece_id'))
    result = press_run(db, piece, _columns_input(fields.get('columns')))
    evidence, body = _evidence_page(db, piece)
    if result['protective_contact']:
        body = ('<p>本次试压实压触到保护列，整次作业失格。</p>' + body)
    elif result['blocked']:
        body = ('<p>本次试压被挡条拦住，未发生实际接触，可以继续办理。</p>' + body)
    else:
        body = ('<p>本次试压有实际接触，未触保护列。</p>' + body)
    body += f'<p>{link("返回现场", "/press-run", piece_id=piece.id)}</p>'
    return Page('试压结果', body, {'piece': piece, 'attempt': result,
                                   'evidence': evidence_summary(evidence)})


def submit_close(db, fields):
    piece = get_piece(db, integer(fields, 'piece_id'))
    close_press_run(db, piece)
    evidence, body = _evidence_page(db, piece)
    body += f'<p>{link("按现场依据验收", "/inspection", piece_id=piece.id)}</p>'
    return Page('现场已封闭', body, {'piece': piece, 'evidence': evidence_summary(evidence)})
