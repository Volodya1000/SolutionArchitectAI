from enum import StrEnum


class SketchGraphIssue(StrEnum):
    DUPLICATE_NODE_KEY = "duplicate_node_key"
    DUPLICATE_SOURCE_REF = "duplicate_source_ref"
    DUPLICATE_EDGE_KEY = "duplicate_edge_key"
    UNKNOWN_SOURCE_REF = "unknown_source_ref"
    QUOTE_NOT_IN_SOURCE = "quote_not_in_referenced_source"
    EDGE_SOURCE_MISSING = "edge_source_not_in_nodes"
    EDGE_TARGET_MISSING = "edge_target_not_in_nodes"
    SELF_REFERENCE = "edge_source_and_target_must_differ"
    READ_DIRECTION = "read_direction_must_be_data_to_consumer"
    WRITE_DIRECTION = "write_direction_must_be_producer_to_data"
    CALL_DIRECTION = "call_direction_must_connect_participants"


class SketchGraphViolation(ValueError):
    """Only code-owned field paths and reason codes cross the correction boundary."""

    def __init__(self, field_path: str, reason: SketchGraphIssue) -> None:
        super().__init__(reason.value)
        self.field_path: str = field_path
        self.reason: SketchGraphIssue = reason
