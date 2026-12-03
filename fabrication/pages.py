from fabrication.issue import issue_piece
from fabrication.pickup import pickup_piece
from proof.drafts import get_confirmation
from workshop_web import Page, boolean, field_input, form, hidden, identifier, integer, link, table


def _protected_note(piece):
    if not piece.protected_run:
        return '<p>普通签片，无保护作业。</p>'
    protected = ','.join(str(column) for column in piece.protected) or '无'
    return f'<p>保护作业 · 冻结保护列 {protected} · 每件至多开一次试压现场。</p>'


def issue_form(db, fields):
    confirmation_id = integer(fields, 'confirmation_id', optional=True)
    if confirmation_id is None:
        return Page('按确认校样号打开签片', form('/issue', field_input('confirmation_id', '确认校样号'),
                                                  '打开', method='get'))
    confirmation = get_confirmation(db, confirmation_id)
    draft = confirmation.draft
    body = identifier('确认校样号', 'confirmation-id', confirmation.id)
    body += identifier('所见版本', 'proof-version', draft.version)
    body += f'<p>原画修订 {draft.requirements.revision_id} · 固定第 {draft.patch.start} 列起正放</p>'
    body += f'<p>冻结保护列 {",".join(map(str, draft.requirements.protected)) or "无"}</p>'
    body += table(('片内格', '落列', '片格内容'), (
        (index, draft.patch.start + index - 1, '透' if cell is None else f'字:{cell}')
        for index, cell in enumerate(draft.patch.cells, 1)
    ))
    body += table(('列', '确认投影'), confirmation.projection.row.numbered())
    controls = hidden('confirmation_id', confirmation.id) + hidden('seen_version', draft.version)
    controls += '<label>保护作业<input name="protected_run" type="checkbox" value="1"></label>'
    body += form('/issue', controls, '按所见确认签片')
    return Page('签发勘误片', body, {'confirmation': confirmation})


def render_production_ticket(ticket):
    piece = ticket.piece
    body = identifier('制片号', 'piece-id', piece.id)
    body += (f'<p>确认校样 {piece.confirmation_id} · 原画修订 {piece.revision_id} · '
             f'固定第 {piece.start} 列起正放</p>')
    body += _protected_note(piece)
    body += table(('片内格', '落列', '片格内容'), (
        (cell.index, cell.column, '透' if cell.letter is None else f'字:{cell.letter}') for cell in ticket.cells
    ))
    return body


def submit_issue(db, fields):
    protected_run = boolean(fields, 'protected_run')
    ticket = issue_piece(db, integer(fields, 'confirmation_id'), integer(fields, 'seen_version'),
                         protected_run=protected_run)
    body = render_production_ticket(ticket)
    body += f'<p>{link("按此号领片", "/pickup", piece_id=ticket.piece.id)}</p>'
    return Page('已签勘误片', body, {'ticket': ticket}, 201)


def pickup_form(db, fields):
    piece_id = integer(fields, 'piece_id', optional=True)
    body = form('/pickup', field_input('piece_id', '制片号', piece_id if piece_id is not None else ''), '领片')
    return Page('按原号领片', body)


def submit_pickup(db, fields):
    pickup, ticket = pickup_piece(db, integer(fields, 'piece_id'))
    body = identifier('领片号', 'pickup-id', pickup.id) + render_production_ticket(ticket)
    if ticket.piece.protected_run:
        body += f'<p>{link("办理保护试压", "/press-run", piece_id=pickup.piece_id)}</p>'
    body += f'<p>{link("报现场实覆", "/inspection", piece_id=pickup.piece_id)}</p>'
    return Page('领片制作单', body, {'pickup': pickup, 'ticket': ticket})

