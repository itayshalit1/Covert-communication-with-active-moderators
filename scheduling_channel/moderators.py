"""Moderator policies that inspect proposals and return an index, never text.

The ordering preference deliberately biases schedules towards the public
student order.  It is a selection-pressure diagnostic, not a claim that
moderation preserves the scheduling task's original uniform fairness.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from .source import parse_permutation


def validate_selection(selected: int | None, count: int) -> None:
    """Allow an explicit abort or one offered index; reject Python -1/bools."""
    if type(count) is not int or count < 0:
        raise ValueError("count must be a nonnegative integer")
    if selected is not None and (type(selected) is not int or not 0 <= selected < count):
        raise ValueError("moderator must select an offered index or abort with None")


def inversion_count(permutation: Sequence[int]) -> int:
    """Number of pairs out of the fixed public student-ID order."""
    return sum(a > b for i, a in enumerate(permutation) for b in permutation[i + 1:])


class ForwardModerator:
    """Deliver proposal zero when present."""

    def select(self, proposals: Sequence[bytes]) -> int | None:
        return 0 if proposals else None


class RandomModerator:
    """Uniformly choose an offered index using separate moderator randomness.

    A ``random.Random`` instance can be injected for reproducible policy tests.
    Production defaults to ``SystemRandom``; it does not reuse source/key coins.
    """

    def __init__(self, rng=None):
        self._rng = random.SystemRandom() if rng is None else rng
        if not callable(getattr(self._rng, "randrange", None)):
            raise TypeError("rng must provide randrange(count)")

    def select(self, proposals: Sequence[bytes]) -> int | None:
        return self._rng.randrange(len(proposals)) if proposals else None


class OrderingModerator:
    """Minimize inversions, breaking ties by the first proposal index.

    Validity is computed entirely from public proposal bytes and roster size.
    Invalid schedules are ineligible.  Abort if there is no valid proposal.
    """

    def __init__(self, n: int):
        if type(n) is not int or n < 1:
            raise ValueError("n must be a positive integer")
        self.n = n

    def score(self, message: bytes) -> int:
        """Return inversion count (smaller is preferred), raising if invalid."""
        return inversion_count(parse_permutation(message, self.n))

    def select(self, proposals: Sequence[bytes]) -> int | None:
        best = None
        best_score = None
        for index, message in enumerate(proposals):
            try:
                score = self.score(message)
            except (ValueError, TypeError):
                continue
            if best_score is None or score < best_score:
                best, best_score = index, score
        return best
