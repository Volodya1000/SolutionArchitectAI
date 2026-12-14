import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.export.snapshot import (
    ensure_safe_content,
)


@pytest.mark.parametrize(
    "value",
    [
        '{"name":"api_key","value":"secret"}',
        '{"original_name":"../other/task"}',
        '{"title":"/home/user/secrets"}',
        '{"password":"sensitive"}',
        '{"path":".env"}',
    ],
)
def test_sensitive_snapshot_is_refused_instead_of_changing_canonical_bytes(value: str) -> None:
    with pytest.raises(ArchitectureFailure, match="секрета"):
        ensure_safe_content(value)
