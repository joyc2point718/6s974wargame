"""Small, reproducible Exp3 implementation for episode-level policy selection."""
from dataclasses import dataclass, field
from math import exp
import random


@dataclass
class Exp3:
    """Adversarial bandit over a fixed set of whole-game policies.

    Rewards must be normalized to [0, 1].  The learner samples once before a
    game starts, observes only its final reward, and updates that sampled arm.
    """
    arms: tuple
    gamma: float = .07
    seed: int = 0
    weights: dict = field(init=False)
    _rng: random.Random = field(init=False, repr=False)

    def __post_init__(self):
        self.arms = tuple(self.arms)
        if not self.arms or len(set(self.arms)) != len(self.arms):
            raise ValueError('arms must be nonempty and distinct')
        if not 0 < self.gamma <= 1:
            raise ValueError('gamma must be in (0, 1]')
        self.weights = {arm: 1.0 for arm in self.arms}
        self._rng = random.Random(self.seed)

    def probabilities(self):
        total = sum(self.weights.values())
        count = len(self.arms)
        return {arm: (1-self.gamma)*self.weights[arm]/total + self.gamma/count
                for arm in self.arms}

    def choose(self):
        probabilities = self.probabilities()
        threshold = self._rng.random()
        cumulative = 0.0
        for arm in self.arms:
            cumulative += probabilities[arm]
            if threshold < cumulative:
                return arm, probabilities[arm]
        return self.arms[-1], probabilities[self.arms[-1]]

    def update(self, arm, probability, reward):
        if arm not in self.weights:
            raise ValueError('unknown arm')
        if not 0 < probability <= 1:
            raise ValueError('probability must be in (0, 1]')
        if not 0 <= reward <= 1:
            raise ValueError('reward must be in [0, 1]')
        estimate = reward / probability
        self.weights[arm] *= exp(self.gamma * estimate / len(self.arms))

    def snapshot(self):
        return dict(weights=dict(self.weights), probabilities=self.probabilities(),
                    gamma=self.gamma, arms=list(self.arms))


def normalize_reward(payoff, minimum, maximum):
    """Map a payoff range to Exp3's required [0, 1] reward range."""
    if maximum <= minimum:
        raise ValueError('reward maximum must exceed reward minimum')
    return max(0.0, min(1.0, (payoff-minimum)/(maximum-minimum)))
