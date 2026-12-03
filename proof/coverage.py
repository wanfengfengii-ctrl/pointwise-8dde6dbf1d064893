from dataclasses import dataclass

from artwork.rows import LetterRow
from workshop_db import BusinessError


@dataclass(frozen=True)
class CoverageProjection:
    row: LetterRow
    covered: tuple[int, ...]
    protected_conflicts: tuple[int, ...]
    differences: tuple[int, ...]

    @property
    def eligible(self):
        return not (self.protected_conflicts or self.differences)

    @property
    def issue_columns(self):
        return tuple(sorted(set(self.protected_conflicts) | set(self.differences)))


def project_coverage(base, requirements, patch):
    if base.width != requirements.target.width:
        raise BusinessError(422, 'target_width', '目标与底画的列数必须相同。', width=base.width)
    if patch.start < 1 or not patch.cells or patch.last_column > base.width:
        raise BusinessError(422, 'patch_outside', '整张片须放在画幅内，透格也占一列。',
                            start=patch.start, last_column=patch.last_column, width=base.width)
    cells = list(base.cells)
    covered = []
    for column, letter in enumerate(patch.cells, patch.start):
        if letter is not None:
            cells[column - 1] = letter
            covered.append(column)
    protected = set(requirements.protected)
    conflicts = tuple(column for column in covered if column in protected)
    differences = tuple(column for column, (actual, target) in
                        enumerate(zip(cells, requirements.target.cells, strict=True), 1) if actual != target)
    return CoverageProjection(LetterRow(tuple(cells)), tuple(covered), conflicts, differences)
