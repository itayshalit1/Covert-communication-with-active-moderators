"""Executable checks of the wire format, exact source, and access model.

No statistical test is used as proof of uniformity: exhaustive small instances
check the rank/permutation bijection and canonical serialization directly.
"""

import hashlib
import hmac
import itertools
import math
import random
import struct
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from scheduling_channel.moderators import (
    ForwardModerator, OrderingModerator, RandomModerator, inversion_count,
    validate_selection,
)
from scheduling_channel.protocol import (
    PROTOCOL_VERSION, HonestSender, ProtocolConfig, Receiver, StegoSender,
    label_chunk, prepare_labeler,
)
from scheduling_channel.source import (
    SOURCE_VERSION, UniformPermutationSource, parse_permutation,
    rank_permutation, serialize_permutation, unrank_permutation,
)

KEY = bytes(range(32))


class CounterSource:
    """Controlled byte stream; cryptographic tests do not need real schedules."""

    def __init__(self):
        self.count = 0
        self.calls = []

    def sample_many(self, count):
        self.calls.append(count)
        result = [f"candidate-{i}".encode() for i in range(self.count, self.count + count)]
        self.count += count
        return result


class SourceTests(unittest.TestCase):
    def test_exhaustive_rank_bijection_and_serialization(self):
        for n in range(1, 7):
            messages = set()
            for rank, permutation in enumerate(itertools.permutations(range(n))):
                self.assertEqual(unrank_permutation(rank, n), permutation)
                self.assertEqual(rank_permutation(permutation), rank)
                message = serialize_permutation(permutation)
                self.assertEqual(parse_permutation(message, n), permutation)
                messages.add(message)
            self.assertEqual(len(messages), math.factorial(n))

    def test_every_small_rank_has_equal_source_multiplicity(self):
        # Supplying each rank twice demonstrates exact cache correspondence and
        # replacement sampling, independent of a random empirical histogram.
        ranks = iter(list(range(24)) * 2)
        bounds = []

        def randbelow(bound):
            bounds.append(bound)
            return next(ranks)

        source = UniformPermutationSource(4, randbelow)
        samples = source.sample_many(48)
        self.assertEqual(bounds, [24] * 48)
        self.assertEqual(samples[:24], samples[24:])
        self.assertEqual(len(set(samples)), 24)
        self.assertEqual(source.diagnostics()["reference_samples"], 48)
        self.assertAlmostEqual(source.entropy_bits, math.log2(24))

    def test_large_source_unranking_matches_public_reference(self):
        n = 20
        ranks = [0, math.factorial(n)-1, 1234567890, 17899812345678901]
        draw = iter(ranks)
        source = UniformPermutationSource(n, lambda bound: next(draw))
        self.assertEqual(source.sample_many(len(ranks)), [
            serialize_permutation(unrank_permutation(rank, n)) for rank in ranks
        ])
        self.assertFalse(source.diagnostics()["cached_support"])

    def test_canonical_format_rejects_alternative_or_invalid_encodings(self):
        for message in (b"[0, 1]", b"[1,0]\n", b"[0,0]", b"[0,true]",
                        b"[0,2]", b"{}", b"null", b"[0]", b"[0,1.0]",
                        b"[0,1,2]", b"\xff", b"[00,1]"):
            with self.subTest(message=message), self.assertRaises(ValueError):
                parse_permutation(message, 2)
        self.assertEqual(parse_permutation(b"[1,0]", 2), (1, 0))

    def test_invalid_parameters_and_random_values(self):
        for n in (0, -1, True, 1.2):
            with self.assertRaises(ValueError):
                UniformPermutationSource(n)
        for rank in (-1, 24, True, 1.2):
            with self.assertRaises(ValueError):
                unrank_permutation(rank, 4)
        for returned in (-1, 24, True, 1.2):
            with self.assertRaises(ValueError):
                UniformPermutationSource(4, lambda bound: returned).sample_many(1)
        for count in (0, -1, True):
            with self.assertRaises(ValueError):
                UniformPermutationSource(2).sample_many(count)


class LabelTests(unittest.TestCase):
    def test_complete_wire_fixture_and_prefix_copy_equivalence(self):
        config = ProtocolConfig(n=4, rounds=3, chunk_bits=9, cutoff=17)
        history = (b"[0,1,2,3]",)
        message = b"[3,2,1,0]"
        # This independently assembled fixture describes the public wire format,
        # not an invocation of the encoder's internal serialization helper.
        def field(value):
            return len(value).to_bytes(4, "big") + value
        framed = (
            field(PROTOCOL_VERSION) + field(SOURCE_VERSION.encode("ascii"))
            + (4).to_bytes(8, "big") + (3).to_bytes(8, "big")
            + (9).to_bytes(2, "big") + (17).to_bytes(8, "big")
            + field(b"session") + field(b"alice-to-bob")
            + (1).to_bytes(8, "big") + (1).to_bytes(8, "big")
            + field(history[0]) + field(message)
        )
        expected = int.from_bytes(hmac.new(KEY, framed, hashlib.sha256).digest(), "big") >> 247
        self.assertEqual(label_chunk(KEY, "session", 1, history, message, config), expected)
        assign = prepare_labeler(KEY, "session", 1, history, config)
        self.assertEqual(assign(message), expected)
        assign(b"another candidate")
        self.assertEqual(assign(message), expected)  # Prefix remains frozen.

    def test_contexts_are_domain_separated_before_truncation(self):
        seen = []
        real_new = hmac.new

        def capture(key, message, digestmod):
            seen.append(message)
            return real_new(key, message, digestmod)

        config = ProtocolConfig(n=4, rounds=4, chunk_bits=4, cutoff=10)
        variants = [config, replace(config, direction="bob-to-alice"),
                    replace(config, chunk_bits=5), replace(config, n=5),
                    replace(config, rounds=5), replace(config, cutoff=11)]
        with patch("scheduling_channel.protocol.hmac.new", side_effect=capture):
            for value in variants:
                prepare_labeler(KEY, "s", 2, (b"a", b"bc"), value)
            prepare_labeler(KEY, "other", 2, (b"a", b"bc"), config)
            prepare_labeler(KEY, "s", 2, (b"ab", b"c"), config)
            prepare_labeler(KEY, "s", 1, (b"abc",), config)
        self.assertEqual(len(seen), len(set(seen)))

    def test_configuration_and_history_validation(self):
        for kwargs in ({"chunk_bits": 0}, {"chunk_bits": 257}, {"rounds": True},
                       {"cutoff": -1}, {"n": 0}, {"direction": ""}):
            with self.assertRaises(ValueError):
                ProtocolConfig(**kwargs)
        config = ProtocolConfig(rounds=2)
        for key, slot, history in ((b"short", 0, ()), (KEY, -1, ()),
                                   (KEY, 2, (b"a", b"b")), (KEY, 1, ())):
            with self.assertRaises(ValueError):
                prepare_labeler(key, "s", slot, history, config)
        with self.assertRaises(TypeError):
            prepare_labeler(KEY, "s", 0, (), config)("not bytes")


class ProtocolTests(unittest.TestCase):
    def test_first_match_is_returned_but_every_candidate_is_labelled(self):
        config = ProtocolConfig(rounds=1, chunk_bits=2, cutoff=4)
        source = CounterSource()
        assign = Mock(side_effect=[0, 3, 3, 1, 2, 0, 1, 2])
        with patch("scheduling_channel.protocol.prepare_labeler", return_value=assign):
            sender = StegoSender(source, KEY, [3], "s", config)
            self.assertEqual(sender.propose_many(2), [b"candidate-1", b"candidate-7"])
        self.assertEqual(assign.call_count, 8)
        self.assertEqual(source.calls, [8])
        self.assertEqual(sender.stats["fallbacks"], 1)
        self.assertEqual(sender.stats["prf_evaluations"], 8)
        self.assertEqual(sender.stats["reference_samples"], 8)

    def test_frozen_queries_and_current_proposal_only_delivery(self):
        config = ProtocolConfig(rounds=2, chunk_bits=2, cutoff=4)
        sender = StegoSender(CounterSource(), KEY, [1, 2], "s", config)
        first = sender.propose_many(2)
        sender.propose_many(3)
        self.assertEqual(sender.history, ())
        self.assertEqual(sender.slot, 0)
        self.assertEqual(sender.stats["reference_samples"], 20)
        with self.assertRaises(ValueError):
            sender.commit(b"replacement")
        sender.commit(first[0])  # An earlier query at this same round remains eligible.
        self.assertEqual(sender.history, (first[0],))
        with self.assertRaises(ValueError):
            sender.commit(first[0])  # No current-round proposals have been made.
        copied = sender.stats
        copied["fallbacks"] = 999
        self.assertNotEqual(sender.stats["fallbacks"], 999)

    def test_controlled_actual_hmac_fallback_decodes_as_an_error(self):
        config = ProtocolConfig(rounds=1, chunk_bits=3, cutoff=5)
        assign = prepare_labeler(KEY, "fallback", 0, (), config)
        wrong = [str(i).encode() for i in range(100) if assign(str(i).encode()) != 6][:5]
        sender = StegoSender(lambda count: wrong * (count // 5), KEY, [6], "fallback", config)
        proposals = sender.propose_many(3)
        self.assertEqual(proposals, [wrong[-1]] * 3)
        receiver = Receiver(KEY, "fallback", config)
        self.assertNotEqual(receiver.receive(proposals[1]), 6)
        sender.commit(proposals[1])
        self.assertEqual(sender.history, receiver.history)
        self.assertEqual(sender.stats["fallbacks"], 3)

    def test_multibit_delivery_and_arbitrary_selection(self):
        config = ProtocolConfig(n=8, rounds=3, chunk_bits=9, cutoff=4096)
        rng = random.Random(419)
        source = UniformPermutationSource(8, rng.randrange)
        payload = [0, 257, 511]
        sender = StegoSender(source, KEY, payload, "nine-bit", config)
        receiver = Receiver(KEY, "nine-bit", config)
        for target in payload:
            proposals = sender.propose_many(2)
            self.assertTrue(all(label_chunk(KEY, "nine-bit", sender.slot, sender.history,
                                            m, config) == target for m in proposals))
            selected = max(proposals)
            self.assertEqual(receiver.receive(selected), target)
            sender.commit(selected)
        self.assertEqual(receiver.chunks, tuple(payload))
        self.assertEqual(sender.history, receiver.history)
        self.assertEqual(sender.stats["reference_samples"], 3 * 2 * 4096)
        with self.assertRaises(RuntimeError):
            sender.propose_many(1)

    def test_honest_source_has_no_secret_inputs_or_hidden_rejection(self):
        config = ProtocolConfig(rounds=2)
        one = HonestSender(CounterSource(), "one", config)
        two = HonestSender(CounterSource(), "two", config)
        self.assertEqual(one.propose_many(3), two.propose_many(3))
        self.assertEqual(one.stats["reference_samples"], 3)
        self.assertEqual(one.stats["prf_evaluations"], 0)
        self.assertEqual(one.stats["fallbacks"], 0)

    def test_abort_does_not_advance_and_invalid_inputs_fail(self):
        config = ProtocolConfig(rounds=1, chunk_bits=2, cutoff=1)
        sender = HonestSender(CounterSource(), "s", config)
        sender.propose_many(2)
        validate_selection(None, 2)
        self.assertEqual(sender.history, ())
        for payload in ([], [4], [-1], [True], [1, 2]):
            with self.assertRaises(ValueError):
                StegoSender(CounterSource(), KEY, payload, "s", config)
        with self.assertRaises(ValueError):
            HonestSender(UniformPermutationSource(3), "s", config)
        with self.assertRaises(ValueError):
            HonestSender(lambda count: [], "s", config).propose_many(1)
        with self.assertRaises(TypeError):
            HonestSender(lambda count: ["text"] * count, "s", config).propose_many(1)
        for count in (0, -1, True):
            with self.assertRaises(ValueError):
                sender.propose_many(count)


class ModeratorTests(unittest.TestCase):
    def test_selection_validation(self):
        for choice in (-1, 2, True, 1.0, "0"):
            with self.assertRaises(ValueError):
                validate_selection(choice, 2)
        validate_selection(0, 2)
        validate_selection(1, 2)
        validate_selection(None, 2)

    def test_forward_and_random(self):
        proposals = [b"a", b"b", b"c"]
        self.assertEqual(ForwardModerator().select(proposals), 0)
        self.assertIsNone(ForwardModerator().select([]))
        one, two = RandomModerator(random.Random(9)), RandomModerator(random.Random(9))
        choices = [one.select(proposals) for _ in range(40)]
        self.assertEqual(choices, [two.select(proposals) for _ in range(40)])
        self.assertEqual(set(choices), {0, 1, 2})
        self.assertIsNone(one.select([]))

    def test_ordering_is_order_sensitive_and_ties_use_first_index(self):
        moderator = OrderingModerator(3)
        self.assertEqual(inversion_count((2, 1, 0)), 3)
        self.assertEqual(moderator.score(b"[0,1,2]"), 0)
        self.assertEqual(moderator.score(b"[1,0,2]"), 1)
        self.assertEqual(moderator.select([b"[2,1,0]", b"[1,0,2]", b"[0,2,1]"]), 1)
        self.assertEqual(moderator.select([b"[0, 1,2]", b"[0,1,2]"]), 1)
        self.assertIsNone(moderator.select([b"invalid"]))


if __name__ == "__main__":
    unittest.main()
