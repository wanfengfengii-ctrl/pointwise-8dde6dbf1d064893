from dataclasses import dataclass

from artwork.rows import LetterRow, parse_numbered_row


@dataclass(frozen=True)
class ObservedReport:
    row: LetterRow


def parse_observed_report(entries, width):
    return ObservedReport(parse_numbered_row(entries, width))
