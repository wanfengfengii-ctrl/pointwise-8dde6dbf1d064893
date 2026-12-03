from fabrication.register import get_piece, record_pickup
from fabrication.tickets import build_production_ticket
from workshop_db import write_transaction


def pickup_piece(db, piece_id):
    with write_transaction(db):
        piece = get_piece(db, piece_id)
        pickup = record_pickup(db, piece.id)
        return pickup, build_production_ticket(piece)
