"""Offline check for a summarizer grouping stored results by a reused call ID.

Every result in these synthetic histories belongs to one earlier call.
A missing name is allowed. No calls are interrupted and no result is a
duplicate. This is a storage example, not a provider message format.
"""

import unittest
from itertools import combinations, permutations, product

NAMES = ("read", "search")


def assignments(calls, results):
    """Enumerate complete matches only for these tiny fixtures (at most 4!)."""
    if len(calls) != len(results):
        return
    for order in permutations(calls):
        if all(start < end and (name is None or name == tool)
               for (start, tool), (end, name) in zip(order, results)):
            yield [start for start, _ in order]


def unique_cases():
    for n in range(1, 5):
        for positions in combinations(range(2 * n), n):
            # A prefix with more results than calls cannot have a full match.
            if any(pos > 2 * i for i, pos in enumerate(positions)):
                continue
            ends = [p for p in range(2 * n) if p not in positions]
            for tools in product(NAMES, repeat=n):
                calls = list(zip(positions, tools))
                for names in product((*NAMES, None), repeat=n):
                    results = list(zip(ends, names))
                    matches = assignments(calls, results)
                    first = next(matches, None)
                    if first is not None and next(matches, None) is None:
                        yield calls, results, first


def verify_owners(assign):
    """Pass two lists of (position, name). Expect call positions in result order."""
    checked = 0
    for calls, results, expected in unique_cases():
        left, right = calls.copy(), results.copy()
        actual = assign(left, right)
        label = f"calls={calls} results={results}"
        if left != calls or right != results:
            raise AssertionError(f"{label}: mutated input")
        if (not isinstance(actual, list) or any(type(i) is not int for i in actual)
                or actual != expected):
            raise AssertionError(f"{label}: expected owners {expected}")
        checked += 1
    return checked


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
