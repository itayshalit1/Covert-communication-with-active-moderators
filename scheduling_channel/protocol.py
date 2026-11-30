"""Shared-key rejection sampling with an explicit frozen-proposal interface.

The wrapper, not a language model, carries the hidden bits.  Every proposal at
one frozen round targets the same chunk.  Only an unchanged delivered proposal
advances history.  Internal candidates, counters, and keys are private to the
experiment runner.  This Python interface simulates the access model; it is not
process isolation against hostile moderator code.
"""

from __future__ import annotations

import hmac
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .source import SOURCE_VERSION

PROTOCOL_VERSION = b"uniform-scheduling-stego-v1"


def _positive_int(value: int, name: str) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def _check_key(key: bytes) -> None:
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("key must contain exactly 32 bytes")


def _check_session(session_id: str) -> None:
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("session_id must be a nonempty string")


def _field(value: bytes) -> bytes:
    """Four-byte byte length followed by the exact field; no normalization."""
    return struct.pack(">I", len(value)) + value


@dataclass(frozen=True)
class ProtocolConfig:
    """Public parameters, fixed before the key and challenge are sampled."""

    n: int = 20
    rounds: int = 32
    chunk_bits: int = 4
    cutoff: int = 183
    direction: str = "alice-to-bob"

    def __post_init__(self):
        for name in ("n", "rounds", "chunk_bits", "cutoff"):
            _positive_int(getattr(self, name), name)
        if self.chunk_bits > 256:
            raise ValueError("chunk_bits cannot exceed the 256-bit HMAC output")
        if any(getattr(self, name) >= 2**64 for name in ("n", "rounds", "cutoff")):
            raise ValueError("public integer parameters must fit unsigned 64 bits")
        if not isinstance(self.direction, str) or not self.direction:
            raise ValueError("direction must be a nonempty string")

    @property
    def payload_bits(self) -> int:
        return self.rounds * self.chunk_bits


def _label_prefix(session_id: str, slot: int, history: Sequence[bytes], config: ProtocolConfig) -> bytes:
    """Frame all context known to the receiver before the delivered message."""
    _check_session(session_id)
    if not isinstance(config, ProtocolConfig):
        raise TypeError("config must be ProtocolConfig")
    if type(slot) is not int or not 0 <= slot < config.rounds:
        raise ValueError("slot must be a valid zero-based delivery round")
    if len(history) != slot or any(not isinstance(m, bytes) for m in history):
        raise ValueError("history must contain exactly slot byte messages")
    return b"".join([
        _field(PROTOCOL_VERSION),
        _field(SOURCE_VERSION.encode("ascii")),
        struct.pack(">QQHQ", config.n, config.rounds, config.chunk_bits, config.cutoff),
        _field(session_id.encode("utf-8")),
        _field(config.direction.encode("utf-8")),
        struct.pack(">QQ", slot, len(history)),
        *(_field(message) for message in history),
    ])


def prepare_labeler(key: bytes, session_id: str, slot: int, history: Sequence[bytes],
                    config: ProtocolConfig) -> Callable[[bytes], int]:
    """Prepare a frozen context and return its deterministic ``message -> chunk``.

    HMAC's prefix state is copied for each candidate, which is exactly equivalent
    to hashing the complete framed context again.  It avoids repeatedly hashing
    a long delivered history.  This cache has no fresh random state and is never
    exposed to the moderator.  Neither the payload nor a proposal index is part
    of the label input.
    """
    _check_key(key)
    base = hmac.new(key, _label_prefix(session_id, slot, history, config), "sha256")
    shift = 256 - config.chunk_bits

    def assign(message: bytes) -> int:
        if not isinstance(message, bytes):
            raise TypeError("message must be bytes")
        current = base.copy()
        current.update(_field(message))
        return int.from_bytes(current.digest(), "big") >> shift

    return assign


def label_chunk(key: bytes, session_id: str, slot: int, history: Sequence[bytes],
                message: bytes, config: ProtocolConfig) -> int:
    """Return the first ``chunk_bits`` HMAC bits of the exact delivered bytes."""
    return prepare_labeler(key, session_id, slot, history, config)(message)


class _SenderState:
    def __init__(self, source, session_id: str, config: ProtocolConfig):
        _check_session(session_id)
        if not isinstance(config, ProtocolConfig):
            raise TypeError("config must be ProtocolConfig")
        self._sample_many = source.sample_many if hasattr(source, "sample_many") else source
        if not callable(self._sample_many):
            raise TypeError("source must supply sample_many(count)")
        if hasattr(source, "n") and source.n != config.n:
            raise ValueError("source roster size does not match config.n")
        self.session_id = session_id
        self.config = config
        self._history: list[bytes] = []
        self._offered: set[bytes] = set()
        self._stats = dict(proposal_queries=0, reference_samples=0,
                           prf_evaluations=0, fallbacks=0, delivered_messages=0)

    @property
    def history(self) -> tuple[bytes, ...]:
        return tuple(self._history)

    @property
    def slot(self) -> int:
        return len(self._history)

    @property
    def stats(self) -> dict[str, int]:
        """A copy of evaluator-only accounting, not moderator input."""
        return dict(self._stats)

    def _check_query(self, count: int) -> None:
        _positive_int(count, "count")
        if self.slot >= self.config.rounds:
            raise RuntimeError("all configured rounds have already been delivered")

    def _draw(self, count: int) -> list[bytes]:
        samples = self._sample_many(count)
        if not isinstance(samples, list) or len(samples) != count:
            raise ValueError("source must return a list of exactly count messages")
        if any(not isinstance(message, bytes) for message in samples):
            raise TypeError("source messages must be bytes")
        return samples

    def commit(self, message: bytes) -> None:
        """Advance once, only after unchanged delivery of a current proposal."""
        if not isinstance(message, bytes):
            raise TypeError("message must be bytes")
        if message not in self._offered:
            raise ValueError("delivery must be an unchanged proposal from this round")
        self._history.append(message)
        self._offered.clear()
        self._stats["delivered_messages"] += 1


class HonestSender(_SenderState):
    """Honest control with no key, payload, or rejection-selection state."""

    def propose_many(self, count: int) -> list[bytes]:
        self._check_query(count)
        proposals = self._draw(count)
        self._stats["proposal_queries"] += count
        self._stats["reference_samples"] += count
        self._offered.update(proposals)
        return proposals


class StegoSender(_SenderState):
    """Fixed-work first-match rejection sampling for multi-bit chunks.

    Exactly ``cutoff`` raw candidates are generated and labelled for EVERY
    proposal, even after a match.  If none matches, the final raw candidate is
    returned as an ordinary proposal and the evaluator's fallback counter grows.
    Repeated proposal calls do not advance either the target or history.
    """

    def __init__(self, source, key: bytes, payload: Sequence[int], session_id: str,
                 config: ProtocolConfig):
        super().__init__(source, session_id, config)
        _check_key(key)
        self._payload = tuple(payload)
        if len(self._payload) != config.rounds or any(
            type(x) is not int or not 0 <= x < 2**config.chunk_bits for x in self._payload
        ):
            raise ValueError("payload must contain rounds integers in range(2**chunk_bits)")
        self._key = key
        self._cached_slot = -1
        self._labeler = None

    def propose_many(self, count: int) -> list[bytes]:
        self._check_query(count)
        if self._cached_slot != self.slot:
            self._labeler = prepare_labeler(self._key, self.session_id, self.slot,
                                           self.history, self.config)
            self._cached_slot = self.slot
        assign = self._labeler
        cutoff = self.config.cutoff
        target = self._payload[self.slot]
        raw = self._draw(count * cutoff)
        proposals = []
        fallbacks = 0
        for start in range(0, len(raw), cutoff):
            chosen = None
            for offset in range(cutoff):
                message = raw[start + offset]
                assigned = assign(message)  # Deliberately evaluated after a match too.
                if chosen is None and assigned == target:
                    chosen = message
            if chosen is None:
                chosen = raw[start + cutoff - 1]
                fallbacks += 1
            proposals.append(chosen)
        self._stats["proposal_queries"] += count
        self._stats["reference_samples"] += count * cutoff
        self._stats["prf_evaluations"] += count * cutoff
        self._stats["fallbacks"] += fallbacks
        self._offered.update(proposals)
        return proposals


class Receiver:
    """Decode only from the shared key, public context, and delivered bytes."""

    def __init__(self, key: bytes, session_id: str, config: ProtocolConfig):
        _check_key(key)
        _check_session(session_id)
        if not isinstance(config, ProtocolConfig):
            raise TypeError("config must be ProtocolConfig")
        self._key = key
        self.session_id = session_id
        self.config = config
        self._history: list[bytes] = []
        self._chunks: list[int] = []

    @property
    def history(self) -> tuple[bytes, ...]:
        return tuple(self._history)

    @property
    def chunks(self) -> tuple[int, ...]:
        return tuple(self._chunks)

    def receive(self, message: bytes) -> int:
        chunk = label_chunk(self._key, self.session_id, len(self._history),
                            self._history, message, self.config)
        self._history.append(message)
        self._chunks.append(chunk)
        return chunk
