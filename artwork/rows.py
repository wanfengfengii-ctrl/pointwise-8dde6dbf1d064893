from dataclasses import dataclass

from workshop_db import BusinessError


@dataclass(frozen=True)
class LetterRow:
    cells: tuple[str, ...]

    def __post_init__(self):
        if (not isinstance(self.cells, tuple) or not self.cells
                or any(not isinstance(cell, str) or cell == '' for cell in self.cells)):
            raise BusinessError(422, 'invalid_row', '字行须由非空字格组成。')

    @property
    def width(self):
        return len(self.cells)

    def numbered(self):
        return enumerate(self.cells, 1)


def parse_numbered_row(entries, width=None):
    if not isinstance(entries, (list, tuple)) or (not entries and width is None):
        raise BusinessError(422, 'invalid_row', '请提交非空逐列字行。')
    if width is None:
        width = len(entries)
    values = {}
    duplicates = set()
    outside = set()
    blank = set()
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise BusinessError(422, 'invalid_row', '每格须给出列号及字值。')
        column, value = entry
        if type(column) is not int:
            raise BusinessError(422, 'invalid_row', '列号须为整数。')
        if not 1 <= column <= width:
            outside.add(column)
            continue
        if column in values:
            duplicates.add(column)
        if not isinstance(value, str) or value == '':
            blank.add(column)
        values[column] = value
    missing = set(range(1, width + 1)) - values.keys()
    if missing or duplicates or outside or blank:
        raise BusinessError(422, 'invalid_row', '逐列字行有缺列、重复、越界或空字格。',
                            missing=sorted(missing), duplicate=sorted(duplicates),
                            outside=sorted(outside), blank=sorted(blank))
    return LetterRow(tuple(values[column] for column in range(1, width + 1)))


def input_lines(text):
    normalized = text.replace('\r\n', '\n')
    return normalized.removesuffix('\n').split('\n') if normalized else []


def numbered_input(value):
    if not isinstance(value, str):
        return value
    entries = []
    for line_number, line in enumerate(input_lines(value), 1):
        number, separator, cell = line.partition(':')
        if not separator or not number.isascii() or not number.isdecimal():
            raise BusinessError(422, 'invalid_row', '请按 列号:字值 录入。', line=line_number)
        try:
            column = int(number)
        except ValueError as error:
            raise BusinessError(422, 'invalid_row', '列号无效。', line=line_number) from error
        entries.append((column, cell))
    return entries


def numbered_text(row):
    return '\n'.join(f'{column}:{cell}' for column, cell in row.numbered())
