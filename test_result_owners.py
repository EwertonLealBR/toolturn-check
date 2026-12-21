"""Offline check for a summarizer grouping stored results by a reused call ID.

Every result in these synthetic histories belongs to one earlier call.
A missing name is allowed. No calls are interrupted and no result is a
duplicate. This is a storage example, not a provider message format.
"""

import unittest

from toolturn_contracts import (
    _assignments as assignments, _unique_cases as unique_cases, verify_owners,
)


class ResultOwners(unittest.TestCase):
    def test_completed_prefix_does_not_change_the_remaining_owners(self):
        calls = [(0, "read"), (2, "search"), (3, "read"), (5, "read")]
        results = [(1, None), (4, "read"), (6, None), (7, "read")]
        self.assertEqual(list(assignments(calls, results)), [[0, 3, 2, 5]])
        self.assertEqual(list(assignments(calls[1:], results[1:])), [[3, 2, 5]])

    def test_checks_only_unambiguous_histories(self):
        def first_match(calls, results):
            choices = list(assignments(calls, results))
            self.assertEqual(len(choices), 1)
            return choices[0]

        self.assertEqual(verify_owners(first_match), 1664)
        same = [(0, "read"), (1, "read")]
        self.assertEqual(list(assignments(same, [(2, None), (3, None)])), [[0, 1], [1, 0]])
        self.assertEqual(list(assignments([(0, "read")], [(1, "search")])), [])
        self.assertEqual(list(assignments(same, [(2, None)])), [])

    def test_catches_wrong_owners_even_when_all_counts_match(self):
        def in_order(calls, results):
            return [pos for pos, _ in calls]

        with self.assertRaisesRegex(AssertionError, r"expected owners \[1, 0\]"):
            verify_owners(in_order)

    def test_catches_mutation_and_missing_results(self):
        with self.assertRaisesRegex(AssertionError, "mutated input"):
            verify_owners(lambda calls, results: [calls.pop()[0]])
        with self.assertRaisesRegex(AssertionError, "expected owners"):
            verify_owners(lambda calls, results: [None])


if __name__ == "__main__":
    unittest.main()
