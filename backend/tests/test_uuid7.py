from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from time import sleep
from uuid import RFC_4122, UUID

from sqlalchemy.dialects.mysql import dialect
from uuid6 import uuid7

from coframe_backend.db.types import UUIDBinary


def test_uuid7_version_variant_and_binary_round_trip() -> None:
    value = uuid7()
    codec = UUIDBinary()
    mysql_dialect = dialect()

    encoded = codec.process_bind_param(value, mysql_dialect)
    decoded = codec.process_result_value(encoded, mysql_dialect)

    assert value.version == 7
    assert value.variant == RFC_4122
    assert isinstance(encoded, bytes)
    assert len(encoded) == 16
    assert decoded == value
    assert UUID(str(value)) == value


def test_uuid7_samples_are_unique_and_timestamp_ordered() -> None:
    samples = [uuid7() for _ in range(2_000)]
    assert len(set(samples)) == len(samples)

    early = uuid7()
    sleep(0.002)
    late = uuid7()
    assert early.bytes[:6] <= late.bytes[:6]


def test_uuid7_thread_samples_are_unique() -> None:
    def generate(_: int) -> list[UUID]:
        return [uuid7() for _ in range(500)]

    with ThreadPoolExecutor(max_workers=8) as executor:
        batches = list(executor.map(generate, range(8)))

    samples = [value for batch in batches for value in batch]
    assert len(set(samples)) == 4_000
