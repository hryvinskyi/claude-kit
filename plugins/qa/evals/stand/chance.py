"""How two arms are compared: a share of yes and no, an interval for a difference of means, an exact test."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple


@dataclass
class Share:
    """How many of a number of things."""

    yes: int = 0
    of: int = 0

    def count(self, hit: bool) -> None:
        self.yes += 1 if hit else 0
        self.of += 1


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def interval(first: Dict[str, List[float]], second: Dict[str, List[float]], draws: int = 10000, seed: int = 1) -> Tuple[float, float]:
    """A 95% interval for the second arm's mean score for a run less the first's: runs are drawn again within each case."""
    chooser = random.Random(seed)
    differences = []
    for _ in range(draws):
        again = [mean([chooser.choice(runs) for runs in arm.values() for _ in runs]) for arm in (first, second)]
        differences.append(again[1] - again[0])
    differences.sort()
    return differences[int(0.025 * draws)], differences[int(0.975 * draws) - 1]


def exact_p(first: Share, second: Share) -> float:
    """Fisher's exact test, two-sided: how likely a split at least this uneven is when the two arms do not differ."""
    total_yes, total = first.yes + second.yes, first.of + second.of

    def chance(k: int) -> float:
        return math.comb(first.of, k) * math.comb(second.of, total_yes - k) / math.comb(total, total_yes)

    seen = chance(first.yes)
    possible = range(max(0, total_yes - second.of), min(first.of, total_yes) + 1)
    return min(1.0, sum(chance(k) for k in possible if chance(k) <= seen * (1 + 1e-9)))
