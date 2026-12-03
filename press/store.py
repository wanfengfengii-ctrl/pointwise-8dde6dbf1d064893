"""Business records that bind a protected fabrication piece to one physical press cycle.

The press itself lives in its own SQLite ledger (see ``press_fixture``).  This module keeps
only the workbench-side references and interprets the physical facts for acceptance.
"""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import os
import sqlite3

from press_fixture import Press
from workshop_db import BusinessError, connect

@dataclass(frozen=True)
class PressRun:
    id: int
    piece_id: int
    cycle_id: int


@dataclass(frozen=True)
class PressAttempt:
    id: int
    run_id: int
    tick: int
    requested: tuple[int, ...]
    blocked: tuple[int, ...]
    contacted: tuple[int, ...]


@dataclass(frozen=True)
class PressEvidence:
    piece_id: int
    protected_run: bool
    protected: tuple[int, ...] = ()
    run_id: int | None = None
    cycle_id: int | None = None
    width: int | None = None
    guard: tuple[int, ...] = ()
    guard_latched_at: int | None = None
    paper_id: int | None = None
    paper_clamped_at: int | None = None
    opened_at: int | None = None
    closed_at: int | None = None
    paper_marks: tuple[int, ...] = ()
    requested: tuple[int, ...] = ()
    contacted: tuple[int, ...] = ()
    blocked: tuple[int, ...] = ()
    attempts: tuple[dict, ...] = ()
    complete: bool = False
    eligible: bool = True
    state: str = 'normal'
    reasons: tuple[dict, ...] = ()


def press_database_path():
    return os.environ.get('WORKSHOP_PRESS_DB') or 'press.sqlite3'


@contextmanager
def open_press():
    with closing(connect(press_database_path())) as db:
        yield Press(db)


def initialize_press_records(db):
    db.execute('''CREATE TABLE IF NOT EXISTS press_runs (
        id INTEGER PRIMARY KEY,
        piece_id INTEGER NOT NULL UNIQUE REFERENCES fabrication_pieces(id),
        cycle_id INTEGER NOT NULL UNIQUE
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS press_attempts (
        id INTEGER PRIMARY KEY,
        run_id INTEGER NOT NULL REFERENCES press_runs(id),
        tick INTEGER,
        requested TEXT NOT NULL,
        blocked TEXT NOT NULL,
        contacted TEXT NOT NULL
    )''')


def _decode_attempt(entry):
    return PressAttempt(entry['id'], entry['run_id'], entry['tick'],
                        tuple(json.loads(entry['requested'])), tuple(json.loads(entry['blocked'])),
                        tuple(json.loads(entry['contacted'])))


def get_run(db, piece_id):
    entry = db.execute('SELECT id, piece_id, cycle_id FROM press_runs WHERE piece_id = ?',
                       (piece_id,)).fetchone()
    return None if entry is None else PressRun(entry['id'], entry['piece_id'], entry['cycle_id'])


def get_run_by_cycle(db, cycle_id):
    entry = db.execute('SELECT id, piece_id, cycle_id FROM press_runs WHERE cycle_id = ?',
                       (cycle_id,)).fetchone()
    return None if entry is None else PressRun(entry['id'], entry['piece_id'], entry['cycle_id'])


def insert_run(db, piece_id, cycle_id):
    try:
        cursor = db.execute('INSERT INTO press_runs (piece_id, cycle_id) VALUES (?, ?)', (piece_id, cycle_id))
    except sqlite3.IntegrityError as error:
        raise BusinessError(409, 'press_run_exists', '该制片件已开过保护现场，每件至多开一次。',
                            piece_id=piece_id) from error
    return PressRun(cursor.lastrowid, piece_id, cycle_id)


def list_attempts(db, run_id):
    entries = db.execute('SELECT * FROM press_attempts WHERE run_id = ? ORDER BY id', (run_id,))
    return tuple(_decode_attempt(entry) for entry in entries)


def log_attempt(db, run_id, tick, requested, blocked, contacted):
    db.execute('''INSERT INTO press_attempts (run_id, tick, requested, blocked, contacted)
                  VALUES (?, ?, ?, ?, ?)''',
               (run_id, tick, json.dumps(list(requested)), json.dumps(list(blocked)),
                json.dumps(list(contacted))))


def cycle_papers(press, cycle_id):
    entries = press.db.execute('SELECT id, marks FROM press_papers WHERE cycle_id = ? ORDER BY id',
                               (cycle_id,))
    return tuple((entry['id'], tuple(json.loads(entry['marks']))) for entry in entries)


def _reason(code, message):
    return {'code': code, 'message': message}


def opening_problems(cycle, protected):
    """Conditions that must already cover the site's opening point before the first press."""
    problems = []
    if cycle['opened_at'] is None:
        problems.append(_reason('press_not_open', '现场尚未开闸。'))
        return problems
    if cycle['paper_id'] is None or cycle['paper_clamped_at'] is None \
            or cycle['paper_clamped_at'] > cycle['opened_at']:
        problems.append(_reason('press_paper', '压痕纸未在开闸前夹定，开放起点无覆盖取证。'))
    return problems


def describe_cycle(press, cycle_id):
    try:
        return press.get_cycle(cycle_id)
    except LookupError:
        return None


def collect_evidence(db, press, piece):
    """Read the physical facts for one piece's protected run and judge the evidence."""
    if not piece.protected_run:
        return PressEvidence(piece.id, False, state='normal', complete=True, eligible=True)
    run = get_run(db, piece.id)
    if run is None:
        return PressEvidence(piece.id, True, tuple(piece.protected), state='no_run', complete=False,
                             eligible=False,
                             reasons=(_reason('press_run_missing', '该保护件尚未开放现场。'),))
    attempts = list_attempts(db, run.id)
    cycle = describe_cycle(press, run.cycle_id)
    if cycle is None:
        return PressEvidence(piece.id, True, tuple(piece.protected), run_id=run.id, cycle_id=run.cycle_id,
                             attempts=tuple(_attempt_dict(item) for item in attempts),
                             state='missing', complete=False, eligible=False,
                             reasons=(_reason('press_cycle_missing', '现场号在模拟压台上已不存在。'),))
    papers = cycle_papers(press, cycle['id'])
    marks = sorted({column for _, marks_ in papers for column in marks_})
    requested = sorted({column for item in attempts for column in item.requested})
    blocked = sorted({column for item in attempts for column in item.blocked})
    # Contact is read from the physical paper and the workbench's own attempt log.  A press
    # may have happened before the workbench saw the cycle, so any paper of the cycle counts.
    contacted = sorted((set(marks) | {column for item in attempts for column in item.contacted})
                       & set(piece.protected))
    guard = tuple(cycle['guard'])
    protected = tuple(piece.protected)
    problems = opening_problems(cycle, protected)
    complete = not problems
    if contacted:
        state = 'contact'
        reasons = (_reason('press_contact', '本次作业已证实触压保护列，整次失格。'),)
    elif not complete:
        state = 'incomplete'
        reasons = tuple(problems)
    elif cycle['closed_at'] is None:
        state = 'open'
        reasons = (_reason('press_not_closed', '现场尚未封闭，尚不能验收。'),)
    else:
        state = 'closed'
        reasons = ()
    eligible = complete and not contacted and cycle['closed_at'] is not None
    return PressEvidence(piece.id, True, protected, run_id=run.id, cycle_id=run.cycle_id,
                         width=cycle['width'], guard=guard, guard_latched_at=cycle['guard_latched_at'],
                         paper_id=cycle['paper_id'], paper_clamped_at=cycle['paper_clamped_at'],
                         opened_at=cycle['opened_at'], closed_at=cycle['closed_at'],
                         paper_marks=tuple(marks), requested=tuple(requested), contacted=tuple(contacted),
                         blocked=tuple(blocked), attempts=tuple(_attempt_dict(item) for item in attempts),
                         complete=complete, eligible=eligible, state=state, reasons=reasons)


def _attempt_dict(attempt):
    return {'id': attempt.id, 'tick': attempt.tick, 'requested': list(attempt.requested),
            'blocked': list(attempt.blocked), 'contacted': list(attempt.contacted)}


POLICY = (
    '保护作业：只用一个模拟压台，每件至多开放一次现场。'
    '首压前须先装夹压痕纸并在开闸前完成，使压痕覆盖现场开放起点；开放到封闭之间的每次实压'
    '都留在纸上。实压触到任一冻结保护列即整次作业失格，同字照算，换片或恢复原样不能消除。'
    '封闭后该次不得再压。正式验收须凭同制片、同次作业的完整无接触依据，'
    '原交展入口按该次验收签出。'
)


def evidence_summary(evidence):
    summary = {
        'piece_id': evidence.piece_id,
        'protected_run': evidence.protected_run,
        'protected': list(evidence.protected),
        'policy': POLICY,
        'run_id': evidence.run_id,
        'cycle_id': evidence.cycle_id,
        'width': evidence.width,
        'state': evidence.state,
        'open_point_covered': evidence.complete,
        'complete': evidence.complete,
        'eligible': evidence.eligible,
        'qualified': evidence.eligible,
        'guard': list(evidence.guard),
        'guard_latched_at': evidence.guard_latched_at,
        'paper_id': evidence.paper_id,
        'paper_clamped_at': evidence.paper_clamped_at,
        'opened_at': evidence.opened_at,
        'closed_at': evidence.closed_at,
        'paper_marks': list(evidence.paper_marks),
        'requested': list(evidence.requested),
        'contacted': list(evidence.contacted),
        'blocked': list(evidence.blocked),
        'attempts': [dict(item) for item in evidence.attempts],
        'reasons': [dict(reason) for reason in evidence.reasons],
        'reason_codes': [reason['code'] for reason in evidence.reasons],
    }
    return summary
