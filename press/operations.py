"""Protected pressing operations for a fabricated piece."""
from press_fixture import PressConflict, columns_for
from press.store import (collect_evidence, get_run, get_run_by_cycle, insert_run, log_attempt,
                         open_press, opening_problems)
from workshop_db import BusinessError, write_transaction


def _require_protected(piece):
    if not piece.protected_run:
        raise BusinessError(409, 'not_protected_run', '该制片件不是保护作业，没有装裱试压现场。',
                            piece_id=piece.id)


def _cover_opening(press, cycle_id, state):
    """Establish evidence covering the site's opening point before any press is allowed.

    The recording paper is mounted and clamped before the gate opens so every contact from
    the opening point on is captured on that paper.  No guard is fitted here: blocking the
    protected columns would make an actual contact undetectable, and a guard may still be
    fitted later to stop a press without touching the artwork.
    """
    if state['opened_at'] is not None:
        return
    if state['paper_id'] is None:
        press.place_paper(cycle_id)
    if state['paper_clamped_at'] is None:
        press.clamp_paper(cycle_id)
    press.open_gate(cycle_id)


def _adoptable_cycle(press, piece, db):
    """A cycle on the single press that may become this piece's site.

    A cycle arranged directly on the fixture (before the workbench heard of it) is the same
    physical site; adopting it keeps every physical action on this piece's run.  A live
    cycle is preferred.  When the press has no live cycle, the most recent unowned cycle is
    adopted as well, so a fixture-arranged site that was already pressed and closed is
    judged on its physical facts instead of being silently bypassed.
    """
    live = press.db.execute('SELECT id, width FROM press_cycles WHERE closed_at IS NULL').fetchone()
    if live is not None:
        if live['width'] != piece.expected.width:
            raise BusinessError(409, 'press_width_mismatch', '压台上未封闭现场的幅宽与本件不符。',
                                piece_id=piece.id, cycle_id=live['id'], width=live['width'])
        owner = get_run_by_cycle(db, live['id'])
        if owner is not None and owner.piece_id != piece.id:
            raise BusinessError(409, 'press_busy', '模拟压台正有别的制片件现场，不能共用。',
                                piece_id=piece.id, cycle_id=live['id'], owner_piece_id=owner.piece_id)
        return live['id']
    recent = press.db.execute('SELECT id, width FROM press_cycles ORDER BY id DESC LIMIT 1').fetchone()
    if recent is None or recent['width'] != piece.expected.width:
        return None
    if get_run_by_cycle(db, recent['id']) is not None:
        return None
    return recent['id']


def open_press_run(db, piece):
    """Open the one allowed press cycle for a protected piece and cover its opening point."""
    _require_protected(piece)
    if get_run(db, piece.id) is not None:
        raise BusinessError(409, 'press_run_exists', '该制片件已开过现场，每件至多开一次。',
                            piece_id=piece.id)
    with open_press() as press:
        cycle_id = _adoptable_cycle(press, piece, db)
        if cycle_id is None:
            try:
                cycle = press.new_cycle(piece.expected.width)
            except PressConflict as error:
                raise BusinessError(409, 'press_busy', '模拟压台还有未封闭的现场，不能另开。',
                                    piece_id=piece.id) from error
            cycle_id = cycle['id']
        state = press.get_cycle(cycle_id)
        if state['closed_at'] is None and state['opened_at'] is None:
            # Newly opened site: mount and clamp paper before the gate so the opening point
            # forward is covered.  An already-opened site keeps its recorded opening point.
            _cover_opening(press, cycle_id, state)
        with write_transaction(db):
            run = insert_run(db, piece.id, cycle_id)
    return run


def press_run(db, piece, columns):
    """Perform one simulated press against this piece's recorded site."""
    _require_protected(piece)
    run = get_run(db, piece.id)
    if run is None:
        raise BusinessError(409, 'press_run_missing', '请先开放该件的保护现场。', piece_id=piece.id)
    with open_press() as press:
        try:
            cycle = press.get_cycle(run.cycle_id)
        except LookupError as error:
            raise BusinessError(409, 'press_cycle_missing', '现场号在模拟压台上已不存在。',
                                piece_id=piece.id, cycle_id=run.cycle_id) from error
        if cycle['closed_at'] is not None:
            raise BusinessError(409, 'press_closed', '现场已封闭，该次不得再压。',
                                piece_id=piece.id, cycle_id=run.cycle_id)
        try:
            columns_for(columns, cycle['width'])
        except (ValueError, TypeError) as error:
            raise BusinessError(422, 'invalid_columns', '压下列须为幅内、无重复的正整数列。',
                                piece_id=piece.id) from error
        problems = opening_problems(cycle, tuple(piece.protected))
        if problems:
            # No approved first press may rest on a site whose opening point is not covered.
            raise BusinessError(409, 'press_evidence_incomplete',
                                '首压前未建立覆盖开放起点的取证条件，不得试压。',
                                piece_id=piece.id, cycle_id=run.cycle_id,
                                reasons=[item['code'] for item in problems])
        try:
            result = press.foot_press(run.cycle_id, columns)
        except PressConflict as error:
            raise BusinessError(409, 'press_closed', '现场已封闭，该次不得再压。',
                                piece_id=piece.id, cycle_id=run.cycle_id) from error
        except LookupError as error:
            raise BusinessError(409, 'press_cycle_missing', '现场号在模拟压台上已不存在。',
                                piece_id=piece.id, cycle_id=run.cycle_id) from error
        except (ValueError, TypeError) as error:
            raise BusinessError(422, 'invalid_columns', '压下列须为幅内、无重复的正整数列。',
                                piece_id=piece.id) from error
    with write_transaction(db):
        log_attempt(db, run.id, result['tick'], result['requested'], result['blocked'], result['contacted'])
    contacted = set(result['contacted']) & set(piece.protected)
    return {
        'cycle_id': run.cycle_id,
        'requested': result['requested'],
        'blocked': result['blocked'],
        'contacted': result['contacted'],
        'actual_contact': sorted(contacted),
        'protective_contact': bool(contacted),
        'blocked_by_guard': bool(result['blocked']),
    }


def close_press_run(db, piece):
    _require_protected(piece)
    run = get_run(db, piece.id)
    if run is None:
        raise BusinessError(409, 'press_run_missing', '请先开放该件的保护现场。', piece_id=piece.id)
    with open_press() as press:
        try:
            cycle = press.get_cycle(run.cycle_id)
        except LookupError as error:
            raise BusinessError(409, 'press_cycle_missing', '现场号在模拟压台上已不存在。',
                                piece_id=piece.id, cycle_id=run.cycle_id) from error
        if cycle['closed_at'] is None:
            press.close_gate(run.cycle_id)
    return run


def evidence_for(db, piece):
    with open_press() as press:
        return collect_evidence(db, press, piece)
