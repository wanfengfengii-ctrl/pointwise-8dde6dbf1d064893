from dataclasses import asdict, dataclass
import json

from artwork.revisions import ArtworkRevision
from artwork.rows import LetterRow
from fabrication.register import FabricationRecord
from mount.inspection import InspectionRecord


@dataclass(frozen=True)
class ExhibitSnapshot:
    revision: ArtworkRevision
    piece: FabricationRecord
    inspection: InspectionRecord
    evidence: dict | None = None


def build_exhibit_snapshot(revision, piece, inspection, evidence=None):
    return ExhibitSnapshot(revision, piece, inspection, evidence)


def encode_exhibit_snapshot(snapshot):
    return json.dumps(asdict(snapshot), ensure_ascii=False, separators=(',', ':'))


def decode_exhibit_snapshot(data):
    saved = json.loads(data)
    revision = saved['revision']
    piece = saved['piece']
    inspection = saved['inspection']
    revision['row'] = LetterRow(tuple(revision['row']['cells']))
    piece['expected'] = LetterRow(tuple(piece['expected']['cells']))
    piece['cells'] = tuple(piece['cells'])
    piece.setdefault('protected_run', False)
    piece['protected'] = tuple(piece.get('protected', ()))
    inspection['observed'] = LetterRow(tuple(inspection['observed']['cells']))
    inspection.setdefault('cycle_id', None)
    return ExhibitSnapshot(ArtworkRevision(**revision), FabricationRecord(**piece), InspectionRecord(**inspection),
                           saved.get('evidence'))
