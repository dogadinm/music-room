import random

import pytest

from app.services.ordering import key_between


def test_keys_between_edges_and_neighbours():
    first = key_between(None, None)
    before = key_between(None, first)
    after = key_between(first, None)
    middle = key_between(before, first)
    assert before < middle < first < after


def test_rejects_unordered_bounds():
    with pytest.raises(ValueError):
        key_between("b", "a")


def test_random_inserts_keep_a_total_order():
    rng = random.Random(42)
    keys: list[str] = []
    for _ in range(2000):
        index = rng.randint(0, len(keys))
        before = keys[index - 1] if index > 0 else None
        after = keys[index] if index < len(keys) else None
        key = key_between(before, after)
        assert (before is None or before < key) and (after is None or key < after)
        assert not key.endswith("0")
        keys.insert(index, key)
    assert keys == sorted(keys) and len(set(keys)) == len(keys)


def test_repeated_inserts_at_the_same_spot_stay_short():
    low, high = key_between(None, None), None
    for _ in range(200):
        high = key_between(low, high)
    assert len(high) < 60
