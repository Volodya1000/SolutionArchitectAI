import pytest

from solution_architect_ai.application.internal.models.design_routes import LogicalData


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Opening hours (opensAt, closesAt).", "Opening hours (opensAt, closesAt)."),
        ("Opening hours", "Opening hours (opensAt, closesAt)"),
        ("Opening hours (UTC)", "Opening hours (UTC) (opensAt, closesAt)"),
    ],
)
def test_explicit_dataset_fields_are_visible_once(description: str, expected: str) -> None:
    record: LogicalData = LogicalData(
        key="hours",
        name="Opening hours",
        refs=("R1",),
        owner="catalogue",
        storage=None,
        purpose=description,
        specified_fields=("opensAt", "closesAt"),
    )

    assert record.dataset().purpose == expected
