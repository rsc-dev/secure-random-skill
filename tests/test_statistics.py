"""Distribution sanity checks.

These catch gross selection errors (a missing endpoint, a skewed choice, a non-uniform
permutation). They cannot demonstrate cryptographic strength, and they are too coarse to
see a small modulo bias: that guarantee rests on using ``secrets`` exclusively, which
``test_source_policy`` enforces.
"""

from __future__ import annotations

import itertools
import secrets
from collections import Counter
from collections.abc import Sequence

import secure_random as sr

# Chi-square critical values at significance 1e-6, keyed by degrees of freedom. A correct
# generator exceeds them about once in a million runs.
CRITICAL_AT_1E6 = {5: 35.888, 9: 44.811}


def chi_square(observed: Sequence[int]) -> float:
    """Goodness-of-fit statistic of ``observed`` counts against the uniform distribution."""
    expected = sum(observed) / len(observed)
    return sum((count - expected) ** 2 / expected for count in observed)


def looks_uniform(observed: Sequence[int]) -> bool:
    return chi_square(observed) < CRITICAL_AT_1E6[len(observed) - 1]


def test_chi_square_of_a_perfectly_even_sample_is_zero() -> None:
    assert chi_square([100, 100, 100, 100, 100, 100]) == 0.0


def test_helper_rejects_a_die_whose_last_face_is_twice_as_likely() -> None:
    rng = secrets.SystemRandom()
    faces = Counter(min(rng.randrange(7), 5) for _ in range(60_000))
    assert not looks_uniform([faces[face] for face in range(6)])


def test_helper_rejects_a_range_missing_its_endpoint() -> None:
    rng = secrets.SystemRandom()
    faces = Counter(rng.randrange(5) for _ in range(60_000))
    assert not looks_uniform([faces[face] for face in range(6)])


def test_integers_1_to_6_are_uniform() -> None:
    rng = secrets.SystemRandom()
    draws = Counter(sr.draw_integers(rng, 1, 6, 60_000, unique=False))
    assert set(draws) == {1, 2, 3, 4, 5, 6}
    assert looks_uniform([draws[value] for value in range(1, 7)])


def test_password_characters_are_uniform_over_a_10_character_alphabet() -> None:
    rng = secrets.SystemRandom()
    alphabet = "0123456789"
    characters: Counter[str] = Counter()
    for _ in range(2_000):
        characters.update(sr.generate_password(rng, (alphabet,), 100, require_each=True))
    assert sum(characters.values()) == 200_000
    assert looks_uniform([characters[character] for character in alphabet])


def test_three_element_permutations_are_uniform() -> None:
    rng = secrets.SystemRandom()
    orderings: Counter[tuple[int, ...]] = Counter(
        tuple(sr.draw_integers(rng, 1, 3, 3, unique=True)) for _ in range(60_000)
    )
    possible = list(itertools.permutations((1, 2, 3)))
    assert set(orderings) == set(possible)
    assert looks_uniform([orderings[ordering] for ordering in possible])
