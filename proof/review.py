from artwork.revisions import get_revision
from proof.coverage import project_coverage
from proof.drafts import get_confirmation, get_proof_draft, save_confirmation, save_proof_draft
from proof.requirements import parse_candidate_patch, parse_requirements
from workshop_db import BusinessError, write_transaction


def review_proof(db, revision_id, target, protected, start, cells, *, proof_id=None, seen_version=None):
    revision = get_revision(db, revision_id)
    requirements = parse_requirements(revision.id, revision.row.width, target, protected)
    patch = parse_candidate_patch(start, cells)
    projection = project_coverage(revision.row, requirements, patch)
    with write_transaction(db):
        if proof_id is not None and type(seen_version) is not int:
            raise BusinessError(409, 'stale_proof', '修改草案须带所见版本。', proof_id=proof_id)
        draft = save_proof_draft(db, requirements, patch, proof_id=proof_id, seen_version=seen_version)
    return draft, projection


def confirm_proof(db, proof_id, seen_version):
    with write_transaction(db):
        draft = get_proof_draft(db, proof_id)
        if type(seen_version) is not int or seen_version != draft.version:
            raise BusinessError(409, 'stale_proof', '只能确认当前试放校样。',
                                proof_id=proof_id, current_version=draft.version)
        revision = get_revision(db, draft.requirements.revision_id)
        projection = project_coverage(revision.row, draft.requirements, draft.patch)
        if not projection.eligible:
            raise BusinessError(409, 'proof_conflict', '校样尚有保护或目标冲突。',
                                columns=projection.issue_columns, projected=projection.row.cells,
                                protected=projection.protected_conflicts, differences=projection.differences)
        return save_confirmation(db, draft, projection)


def require_current_confirmation(db, confirmation_id, seen_version):
    try:
        confirmation = get_confirmation(db, confirmation_id)
    except BusinessError as error:
        if error.code != 'confirmation_not_found':
            raise
        raise BusinessError(409, 'unconfirmed_proof', '签发需要一份已确认校样。',
                            confirmation_id=confirmation_id) from error
    current = get_proof_draft(db, confirmation.draft.id)
    if type(seen_version) is not int or seen_version != confirmation.draft.version or current.version != seen_version:
        raise BusinessError(409, 'stale_confirmation', '所见确认已失效，请核对当前校样。',
                            proof_id=current.id, current_version=current.version)
    return confirmation
