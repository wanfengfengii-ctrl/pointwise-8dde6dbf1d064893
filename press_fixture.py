"""Local fixture for one press, with its own SQLite ledger."""
import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from workshop_db import connect, write_transaction


class PressConflict(Exception):
    """The requested operation is unavailable in the physical state."""


def positive(value, label):
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def columns_for(values, width):
    if not isinstance(values, (list, tuple)):
        raise ValueError("columns must be a list or tuple")
    columns = [positive(value, "column") for value in values]
    if any(column > width for column in columns) or len(set(columns)) != len(columns):
        raise ValueError("columns must be distinct and inside the press width")
    return sorted(columns)


class Press:
    def __init__(self, db):
        self.db = db
        with write_transaction(db):
            db.execute("""CREATE TABLE IF NOT EXISTS press_cycles (
                id INTEGER PRIMARY KEY, width INTEGER NOT NULL,
                tick INTEGER NOT NULL DEFAULT 0, opened_at INTEGER, closed_at INTEGER,
                guard TEXT NOT NULL, guard_latched_at INTEGER,
                paper_id INTEGER, paper_clamped_at INTEGER
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS press_papers (
                id INTEGER PRIMARY KEY, cycle_id INTEGER NOT NULL REFERENCES press_cycles(id),
                marks TEXT NOT NULL
            )""")

    def new_cycle(self, width):
        positive(width, "width")
        with write_transaction(self.db):
            live = self.db.execute("SELECT id FROM press_cycles WHERE closed_at IS NULL").fetchone()
            if live is not None:
                raise PressConflict("the press already has an unclosed cycle")
            cursor = self.db.execute("INSERT INTO press_cycles (width, guard) VALUES (?, ?)", (width, "[]"))
            return self.get_cycle(cursor.lastrowid)

    def get_cycle(self, cycle_id):
        row = self.db.execute("SELECT * FROM press_cycles WHERE id = ?",
                              (positive(cycle_id, "cycle_id"),)).fetchone()
        if row is None:
            raise LookupError("press cycle not found")
        result = dict(row)
        result["guard"] = json.loads(result["guard"])
        return result

    def read_paper(self, paper_id):
        row = self.db.execute("SELECT * FROM press_papers WHERE id = ?",
                              (positive(paper_id, "paper_id"),)).fetchone()
        if row is None:
            raise LookupError("press paper not found")
        result = dict(row)
        result["marks"] = json.loads(result["marks"])
        return result

    @contextmanager
    def _live(self, cycle_id):
        with write_transaction(self.db):
            cycle = self.get_cycle(cycle_id)
            if cycle["closed_at"] is not None:
                raise PressConflict("the cycle is closed")
            yield cycle

    def _update(self, cycle, **fields):
        fields["tick"] = cycle["tick"] + 1
        clause = ", ".join(f"{name} = ?" for name in fields)
        self.db.execute(f"UPDATE press_cycles SET {clause} WHERE id = ?", (*fields.values(), cycle["id"]))
        return self.get_cycle(cycle["id"])

    def fit_guard(self, cycle_id, columns):
        with self._live(cycle_id) as cycle:
            if cycle["guard_latched_at"] is not None:
                raise PressConflict("the guard is latched")
            return self._update(cycle, guard=json.dumps(columns_for(columns, cycle["width"])))

    def latch_guard(self, cycle_id):
        with self._live(cycle_id) as cycle:
            if cycle["guard_latched_at"] is not None:
                raise PressConflict("the guard is already latched")
            return self._update(cycle, guard_latched_at=cycle["tick"] + 1)

    def place_paper(self, cycle_id):
        with self._live(cycle_id) as cycle:
            if cycle["paper_clamped_at"] is not None:
                raise PressConflict("the recording paper is clamped")
            cursor = self.db.execute("INSERT INTO press_papers (cycle_id, marks) VALUES (?, ?)", (cycle_id, "[]"))
            return self._update(cycle, paper_id=cursor.lastrowid)

    def clamp_paper(self, cycle_id):
        with self._live(cycle_id) as cycle:
            if cycle["paper_id"] is None or cycle["paper_clamped_at"] is not None:
                raise PressConflict("a mounted unclamped paper is required")
            return self._update(cycle, paper_clamped_at=cycle["tick"] + 1)

    def open_gate(self, cycle_id):
        with self._live(cycle_id) as cycle:
            if cycle["opened_at"] is not None:
                raise PressConflict("the gate is already open")
            return self._update(cycle, opened_at=cycle["tick"] + 1)

    def close_gate(self, cycle_id):
        with self._live(cycle_id) as cycle:
            return self._update(cycle, closed_at=cycle["tick"] + 1)

    def foot_press(self, cycle_id, columns):
        with self._live(cycle_id) as cycle:
            if cycle["opened_at"] is None:
                raise PressConflict("the gate has not opened")
            requested = columns_for(columns, cycle["width"])
            if not requested:
                raise ValueError("a press needs at least one column")
            blocked = sorted(set(requested).intersection(cycle["guard"]))
            contacted = [] if blocked else requested
            if contacted and cycle["paper_id"] is not None:
                paper = self.read_paper(cycle["paper_id"])
                marks = sorted(set(paper["marks"]).union(contacted))
                self.db.execute("UPDATE press_papers SET marks = ? WHERE id = ?",
                                (json.dumps(marks), paper["id"]))
            state = self._update(cycle)
            return {"cycle_id": cycle_id, "tick": state["tick"], "requested": requested,
                    "blocked": blocked, "contacted": contacted}


def expect_conflict(call, *args):
    try:
        call(*args)
    except PressConflict:
        return
    raise AssertionError(f"Expected a physical conflict from {call.__name__}")


def check_primitives(press):
    first = press.new_cycle(4)["id"]
    expect_conflict(press.new_cycle, 4)
    expect_conflict(press.foot_press, first, [2])
    press.fit_guard(first, [3])
    latched = press.latch_guard(first)
    opened = press.open_gate(first)
    expect_conflict(press.fit_guard, first, [])
    stopped = press.foot_press(first, [2, 3])
    assert stopped["blocked"] == [3] and stopped["contacted"] == []
    assert press.foot_press(first, [2])["contacted"] == [2]
    closed = press.close_gate(first)
    assert latched["guard_latched_at"] < opened["opened_at"] < closed["closed_at"]
    expect_conflict(press.open_gate, first)
    expect_conflict(press.foot_press, first, [2])

    second = press.new_cycle(4)["id"]
    old = press.place_paper(second)["paper_id"]
    opened = press.open_gate(second)
    assert press.foot_press(second, [2, 3])["contacted"] == [2, 3]
    new = press.place_paper(second)["paper_id"]
    state = press.clamp_paper(second)
    assert state["paper_clamped_at"] > opened["opened_at"]
    expect_conflict(press.place_paper, second)
    press.foot_press(second, [4])
    press.foot_press(second, [2])
    press.close_gate(second)
    assert new != old and press.read_paper(new)["marks"] == [2, 4]
    assert press.read_paper(old)["marks"] == [2, 3]

    third = press.new_cycle(4)["id"]
    mounted = press.place_paper(third)
    clamped = press.clamp_paper(third)
    opened = press.open_gate(third)
    press.foot_press(third, [3])
    press.foot_press(third, [2])
    closed = press.close_gate(third)
    assert clamped["paper_clamped_at"] < opened["opened_at"] < closed["closed_at"]
    assert press.read_paper(mounted["paper_id"])["marks"] == [2, 3]
    return second, old


def check():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "fixture.sqlite3"
        with closing(connect(path)) as db:
            cycle, paper = check_primitives(Press(db))
        with closing(connect(path)) as db:
            press = Press(db)
            assert press.get_cycle(cycle)["closed_at"] is not None
            assert press.read_paper(paper)["marks"] == [2, 3]
            expect_conflict(press.foot_press, cycle, [2])
    print("PRESS_FIXTURE_OK")


def main():
    actions = ("new_cycle", "get_cycle", "read_paper", "fit_guard", "latch_guard", "place_paper",
               "clamp_paper", "open_gate", "close_gate", "foot_press")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="press.sqlite3")
    parser.add_argument("action", choices=(*actions, "check"))
    parser.add_argument("arguments", nargs="?", default="[]", help="JSON array of operation arguments")
    options = parser.parse_args()
    if options.action == "check":
        check()
        return
    try:
        arguments = json.loads(options.arguments)
        if not isinstance(arguments, list):
            raise ValueError("arguments must be an array")
        with closing(connect(options.db)) as db:
            result = getattr(Press(db), options.action)(*arguments)
    except (PressConflict, LookupError, ValueError, TypeError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
