from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionStart,
    ExtractionView,
)
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.stored_data import read_stored_json


def read_extraction_snapshot(row: ExtractionRow) -> ExtractionView:
    failure: StoredExtractionCorrupt = StoredExtractionCorrupt("stored_extraction_corrupt")
    view: ExtractionView = read_stored_json(ExtractionView, row.snapshot_json, failure=failure)
    command: ExtractionStart = read_stored_json(ExtractionStart, row.command_json, failure=failure)
    if view.id != row.id or view.status != row.status or command.operation_id != row.operation_id:
        raise failure
    # Command owns source selection and scope. Historical snapshots serialized the
    # response defaults []/"" even when the command was populated; these fields
    # have always been read projections, not a second authoritative selection.
    view.version_ids = command.version_ids
    view.analysis_scope = command.analysis_scope
    return view
