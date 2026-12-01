
import pytest

from app.models import PartLine


@pytest.mark.parametrize(
    "ordered, received, expected",
    [
        (5, 0, False),
        (5, 2, False),
        (5, 5, True),
        (5, 6, True),
        (1, 0, False),
        (1, 1, True),
    ]
)
def test_part_is_fully_received(ordered, received, expected):
    part = PartLine(
        part_number="TEST-PART",
        quantity_ordered=ordered,
        quantity_received=received
    )

    assert part.is_fully_received == expected
