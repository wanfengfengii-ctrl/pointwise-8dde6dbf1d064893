from dataclasses import dataclass

from artwork.rows import LetterRow, parse_numbered_row
from workshop_db import BusinessError


@dataclass(frozen=True)
class ProofRequirements:
    revision_id: int
    target: LetterRow
    protected: tuple[int, ...]


@dataclass(frozen=True)
class CandidatePatch:
    start: int
    cells: tuple[str | None, ...]

    @property
    def last_column(self):
        return self.start + len(self.cells) - 1


def parse_requirements(revision_id, width, target_entries, protected):
    target = parse_numbered_row(target_entries, width)
    if not isinstance(protected, (list, tuple)):
        raise BusinessError(422, 'invalid_protected', '保护列须以列号列出。')
    for column in protected:
        if type(column) is not int or not 1 <= column <= width:
            raise BusinessError(422, 'invalid_protected', '保护列超出画幅或不是整数。', width=width)
    return ProofRequirements(revision_id, target, tuple(sorted(set(protected))))


def parse_candidate_patch(start, cells):
    if type(start) is not int or start < 1 or not isinstance(cells, (list, tuple)) or not cells:
        raise BusinessError(422, 'invalid_patch', '需填写正起列和至少一个连续片格。')
    for index, cell in enumerate(cells, 1):
        if cell is not None and (not isinstance(cell, str) or cell == ''):
            raise BusinessError(422, 'invalid_patch', '实格须有字值，透格须明确标记。', cell=index)
    return CandidatePatch(start, tuple(cells))
