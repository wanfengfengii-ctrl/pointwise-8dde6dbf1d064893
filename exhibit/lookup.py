from exhibit.register import get_handover
from workshop_db import BusinessError


def lookup_archive(db, handover_id):
    if type(handover_id) is not int or not 1 <= handover_id <= 2**63 - 1:
        raise BusinessError(422, 'invalid_handover_id', '交展号须为有效正整数。')
    return get_handover(db, handover_id)
