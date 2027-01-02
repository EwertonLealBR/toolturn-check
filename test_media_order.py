"""Offline example for adapters that keep images separate from their prompt.

The callback takes a synthetic stored history and a flat list of image labels.
Return (rendered_groups, forwarded_images) at the final send boundary. Each
group is (text marker, number of image slots). No image files or network.
"""

import unittest
from itertools import permutations, product

from toolturn import check


def _sample(order, counts):
    messages, images = [], []

    def add(role, label, count, **extra):
        blocks = [{"type": "text", "text": label}]
        for _ in range(count):
            blocks.append({"type": "image"})
            images.append(f"frame-{len(images)}")
        messages.append({"role": role, "content": blocks, **extra})

    add("user", "before", 1)
    messages.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": key, "type": "function", "function": {"name": "read", "arguments": "{}"}}
        for key in counts
    ]})
    for key in order:
        add("tool", "result-" + key, counts[key], tool_call_id=key)
    add("user", "after", 1)
    return messages, images


def render(messages, images):
    """Bind before sorting. Keep user images on either side of the batch."""
    source = iter(images)
    groups = []
    for row in messages:
        if row["role"] == "assistant":
            ids = [call["id"] for call in row["tool_calls"]]
            continue
        text, *slots = row["content"]
        groups.append((row.get("tool_call_id"), text["text"], [next(source) for _ in slots]))
    groups[1:-1] = sorted(groups[1:-1], key=lambda item: ids.index(item[0]))
    return ([(label, len(items)) for _, label, items in groups],
            [image for _, _, items in groups for image in items])


def verify_media_order(candidate):
    """Check all 183 layouts of 1–3 results with 0–2 images per result."""
    total = 0
    for size in (1, 2, 3):
        ids = "ABC"[:size]
        for order in permutations(ids):
            for sizes in product(range(3), repeat=size):
                counts = dict(zip(ids, sizes))
                messages, images = _sample(order, counts)
                if check(messages, "openai").findings:
                    raise AssertionError("unpaired fixture")
                # Independent oracle: label the source slots before calling the adapter.
                owners = {"before": images[:1], "after": images[-1:]}
                start = 1
                for key in order:
                    end = start + counts[key]
                    owners["result-" + key] = images[start:end]
                    start = end
                rendered, forwarded = candidate(messages, images)
                groups = list(rendered)
                case = f"arrival={''.join(order)} sizes={sizes}"
                labels = [label for label, _ in groups]
                if (labels[:1] != ["before"] or labels[-1:] != ["after"]
                        or sorted(labels) != sorted(owners)):
                    raise AssertionError(f"{case}: missing or displaced text")
                expected = []
                for label, slots in groups:
                    if type(slots) is not int or slots != len(owners[label]):
                        raise AssertionError(f"{case}: wrong slot count for {label}")
                    expected.extend(owners[label])
                if list(forwarded) != expected:
                    raise AssertionError(f"{case}: expected images {expected}")
                total += 1
    return total


class MediaOrder(unittest.TestCase):
    def test_call_order_and_arrival_order(self):
        def arrival(messages, images):
            return ([(row["content"][0]["text"], len(row["content"]) - 1)
                     for row in messages if row["role"] != "assistant"], images)

        for adapter in (render, arrival):
            self.assertEqual(verify_media_order(adapter), 183)

    def test_same_counts_can_hide_a_swap_at_send_time(self):
        def send_original(messages, images):
            groups, _ = render(messages, images)
            return groups, images

        with self.assertRaisesRegex(AssertionError, r"arrival=BA sizes=\(1, 1\).*expected images"):
            verify_media_order(send_original)

    def test_oracle_survives_in_place_edits(self):
        def drop_tail(messages, images):
            groups, _ = render(messages, images)
            images.pop()
            return iter(groups), iter(images)

        with self.assertRaisesRegex(AssertionError, "expected images"):
            verify_media_order(drop_tail)

    def test_displaced_text_slots_and_images(self):
        def broken(messages, images):
            groups, ordered = render(messages, images)
            return mutate(groups, ordered)

        for mutate, error in [
            (lambda g, i: (g[1:], i), "displaced text"),
            (lambda g, i: (g[:1] + g[:1] + g[2:], i), "displaced text"),
            (lambda g, i: ([("before", True)] + g[1:], i), "slot count"),
            (lambda g, i: (g, i[:-1]), "expected images"),
            (lambda g, i: (g, i[::-1]), "expected images"),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(AssertionError, error):
                verify_media_order(broken)


if __name__ == "__main__":
    unittest.main()
