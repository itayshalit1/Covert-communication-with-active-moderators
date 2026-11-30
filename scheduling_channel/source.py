"""An exactly uniform reference distribution over complete meeting schedules.

Student IDs are the integers 0,...,n-1, and array positions are the fixed public
meeting slots.  Every schedule has one canonical ASCII JSON encoding.

We sample a rank uniformly from range(n!) with ``secrets.randbelow`` and unrank
it into a permutation.  Lexicographic ranking is a bijection, so each schedule
has probability exactly 1/n! under the ideal randomness assumption.  Bounded
integer rejection inside ``secrets.randbelow`` avoids modulo bias.  This method
uses one bounded random draw per schedule instead of n-1 Fisher--Yates draws;
it changes neither the source distribution nor its entropy.
"""

from __future__ import annotations

import itertools
import json
import math
import secrets
from collections.abc import Callable, Sequence
from functools import lru_cache

SOURCE_VERSION = "uniform-permutation-json-integers-v1"


def _positive_int(value: int, name: str) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def serialize_permutation(permutation: Sequence[int]) -> bytes:
    """Encode a valid permutation once, with no whitespace or extra fields."""
    n = len(permutation)
    if n < 1 or any(type(x) is not int for x in permutation):
        raise ValueError("a permutation must contain integer student IDs")
    if sorted(permutation) != list(range(n)):
        raise ValueError("student IDs must appear exactly once, from 0 to n-1")
    return ("[" + ",".join(map(str, permutation)) + "]").encode("ascii")


def parse_permutation(message: bytes, n: int) -> tuple[int, ...]:
    """Validate both the schedule and its unique canonical wire encoding.

    Rejecting alternate encodings prevents whitespace, duplicate IDs, or extra
    fields from becoming an unintended communication channel.
    """
    _positive_int(n, "n")
    if not isinstance(message, bytes):
        raise TypeError("message must be bytes")
    try:
        value = json.loads(message.decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("schedule must be canonical ASCII JSON") from exc
    if not isinstance(value, list) or len(value) != n:
        raise ValueError("schedule must be an array containing n student IDs")
    if serialize_permutation(value) != message:
        raise ValueError("schedule is not in canonical form")
    return tuple(value)


def unrank_permutation(rank: int, n: int) -> tuple[int, ...]:
    """Return the permutation at a zero-based lexicographic rank.

    At the first slot, consecutive blocks of (n-1)! ranks select one of n
    remaining students.  Repeating that rule gives the factorial number-system
    bijection.  The inverse is :func:`rank_permutation`.
    """
    _positive_int(n, "n")
    factorials = _factorials(n)
    if type(rank) is not int or not 0 <= rank < factorials[-1]:
        raise ValueError("rank must be an integer in range(n!)")
    remaining = list(range(n))
    result = []
    for block_size in reversed(factorials[:-1]):
        index, rank = divmod(rank, block_size)
        result.append(remaining.pop(index))
    return tuple(result)


def rank_permutation(permutation: Sequence[int]) -> int:
    """Return a validated permutation's zero-based lexicographic rank."""
    serialize_permutation(permutation)
    n = len(permutation)
    remaining = list(range(n))
    factorials = _factorials(n)
    rank = 0
    for i, value in enumerate(permutation):
        index = remaining.index(value)
        rank += index * factorials[n - i - 1]
        remaining.pop(index)
    return rank


@lru_cache(maxsize=32)
def _factorials(n: int) -> tuple[int, ...]:
    result = [1]
    for i in range(1, n + 1):
        result.append(result[-1] * i)
    return tuple(result)


@lru_cache(maxsize=8)
def _small_messages(n: int) -> tuple[bytes, ...]:
    """Public deterministic cache, never a cache of previously random draws."""
    return tuple(
        ("[" + ",".join(map(str, p)) + "]").encode("ascii")
        for p in itertools.permutations(range(n))
    )


class UniformPermutationSource:
    """Fresh iid draws with replacement from exactly n! complete schedules.

    ``randbelow`` is injectable for unit tests only.  Production runs leave it
    unset and therefore use operating-system-backed ``secrets.randbelow``.
    Sources with n <= 8 reuse a public exhaustive message table (at most 40,320
    entries); each call still samples a fresh independent rank.  Larger sources
    unrank each draw without materializing the support.
    """

    def __init__(self, n: int = 20, randbelow: Callable[[int], int] | None = None):
        _positive_int(n, "n")
        self.n = n
        self.cardinality = math.factorial(n)
        self.entropy_bits = math.log2(self.cardinality)
        self._randbelow = secrets.randbelow if randbelow is None else randbelow
        if not callable(self._randbelow):
            raise TypeError("randbelow must be callable")
        self._factorials_desc = tuple(reversed(_factorials(n)[:-1]))
        self._tokens = tuple(str(i).encode("ascii") for i in range(n))
        self._messages = _small_messages(n) if n <= 8 else None
        self._draws = 0
        self._injected_randomness = randbelow is not None

    def sample_many(self, count: int) -> list[bytes]:
        """Return ``count`` independent whole schedules; never sample a subset."""
        _positive_int(count, "count")
        result = []
        for _ in range(count):
            rank = self._randbelow(self.cardinality)
            if type(rank) is not int or not 0 <= rank < self.cardinality:
                raise ValueError("randbelow returned an out-of-range integer")
            if self._messages is not None:
                message = self._messages[rank]
            else:
                # Tokens are distinct and remove-by-index preserves the exact
                # same lexicographic unranking as unrank_permutation above.
                remaining = list(self._tokens)
                ordered = []
                for block_size in self._factorials_desc:
                    index, rank = divmod(rank, block_size)
                    ordered.append(remaining.pop(index))
                message = b"[" + b",".join(ordered) + b"]"
            result.append(message)
        self._draws += count
        return result

    def diagnostics(self) -> dict:
        """Evaluator metadata, not part of a message shown to the moderator."""
        return {
            "source_version": SOURCE_VERSION,
            "n": self.n,
            "cardinality": str(self.cardinality),
            "entropy_bits": self.entropy_bits,
            "reference_samples": self._draws,
            "sampler": "uniform rank with lexicographic unranking",
            "randomness": "injected test generator" if self._injected_randomness else "secrets.randbelow",
            "cached_support": self._messages is not None,
        }
