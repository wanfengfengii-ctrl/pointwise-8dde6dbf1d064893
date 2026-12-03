from exhibit.handover import handover_piece
from exhibit.lookup import lookup_archive
from fabrication.pages import render_production_ticket
from fabrication.tickets import build_production_ticket
from workshop_web import Page, field_input, form, h, identifier, integer, link, table


def handover_form(db, fields):
    piece_id = integer(fields, 'piece_id', optional=True)
    inspection_id = integer(fields, 'inspection_id', optional=True)
    controls = field_input('piece_id', '制片号', piece_id if piece_id is not None else '')
    controls += field_input('inspection_id', '该件的合格验收号', inspection_id if inspection_id is not None else '')
    return Page('办理交展', form('/handover', controls, '签出交展件'))


def render_archive_record(handover):
    snapshot = handover.snapshot
    piece = snapshot.piece
    body = identifier('交展号', 'handover-id', handover.id)
    body += f'<h2>{h(snapshot.revision.name)}</h2>'
    body += identifier('冻结修订号', 'revision-id', snapshot.revision.id)
    body += f'<p>原画 {snapshot.revision.artwork_id} · 发布所见稿 {snapshot.revision.draft_version}</p>'
    body += table(('列', '原画底字', '实际实覆'), (
        (column, base, observed) for column, (base, observed) in
        enumerate(zip(snapshot.revision.row.cells, snapshot.inspection.observed.cells, strict=True), 1)
    ))
    if piece.protected_run:
        protected = ','.join(str(column) for column in piece.protected) or '无'
        body += f'<h2>保护作业</h2><p>保护作业 · 冻结保护列 {protected} · 每件至多开一次现场</p>'
        evidence = snapshot.evidence or {}
        if evidence:
            body += table(('现场依据', '读数'), (
                ('所据现场号', evidence.get('cycle_id')),
                ('验收所据现场号', evidence.get('inspection_cycle_id')),
                ('现场状态', evidence.get('state')),
                ('开放起点已覆盖', '是' if evidence.get('open_point_covered') else '否'),
                ('整程依据完整', '是' if evidence.get('complete') else '否'),
                ('压痕纸接触列', ','.join(map(str, evidence.get('paper_marks') or [])) or '—'),
                ('实际接触列', ','.join(map(str, evidence.get('contacted') or [])) or '—'),
                ('被挡列', ','.join(map(str, evidence.get('blocked') or [])) or '—'),
            ))
            if evidence.get('attempts'):
                body += table(('次', '请求', '被挡', '接触'), (
                    (index, ','.join(map(str, item['requested'])),
                     ','.join(map(str, item['blocked'])) or '—',
                     ','.join(map(str, item['contacted'])) or '—')
                    for index, item in enumerate(evidence['attempts'], 1)
                ))
    body += '<h2>原制作单</h2>' + render_production_ticket(build_production_ticket(piece))
    body += identifier('合格验收号', 'inspection-id', snapshot.inspection.id)
    return body


def submit_handover(db, fields):
    record = handover_piece(db, integer(fields, 'piece_id'), integer(fields, 'inspection_id', optional=True))
    body = render_archive_record(record) + f'<p>{link("按原号查档", "/archive", handover_id=record.id)}</p>'
    return Page('交展已办', body, {'handover': record}, 201)


def archive_page(db, fields):
    handover_id = integer(fields, 'handover_id', optional=True)
    if handover_id is None:
        return Page('按原交展号查档', form('/archive', field_input('handover_id', '交展号'), '查阅', method='get'))
    record = lookup_archive(db, handover_id)
    return Page('原交展档案', render_archive_record(record), {'handover': record})
