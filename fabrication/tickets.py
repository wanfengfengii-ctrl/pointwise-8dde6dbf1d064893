from dataclasses import dataclass

from fabrication.register import FabricationRecord


@dataclass(frozen=True)
class TicketCell:
    index: int
    column: int
    letter: str | None


@dataclass(frozen=True)
class ProductionTicket:
    piece: FabricationRecord
    cells: tuple[TicketCell, ...]


def build_production_ticket(piece):
    cells = tuple(TicketCell(index, piece.start + index - 1, letter)
                  for index, letter in enumerate(piece.cells, 1))
    return ProductionTicket(piece, cells)
