"""
SM-2 Spaced Repetition Algorithm implementation.

Quality ratings:
    0 - Complete blackout / total failure
    1 - Incorrect response, but upon seeing answer it felt familiar
    2 - Incorrect response, but answer was easy to recall
    3 - Correct response with significant difficulty
    4 - Correct response after a hesitation
    5 - Perfect response with no hesitation

Reference: https://www.supermemo.com/en/archives1990-2015/english/ol/sm2
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass
class CardSchedule:
    """Result of computing the next schedule for a card."""

    interval: int          # Days until next review
    ease_factor: float     # Updated ease factor
    repetitions: int       # Updated repetition count
    next_review: date      # Date of next review
    recalled: bool         # Whether the response was considered correct (quality >= 3)


def compute_next_schedule(
    quality: int,
    ease_factor: float,
    interval: int,
    repetitions: int,
    today: date | None = None,
) -> CardSchedule:
    """
    Apply the SM-2 algorithm and return the next card schedule.

    Args:
        quality:      Response quality in [0, 5].
        ease_factor:  Current ease factor (EF), minimum 1.3.
        interval:     Current interval in days.
        repetitions:  Number of times the card has been answered correctly in a row.
        today:        Reference date; defaults to ``date.today()``.

    Returns:
        A :class:`CardSchedule` with updated scheduling fields.

    Raises:
        ValueError: If *quality* is not in the range [0, 5].
    """
    if not (0 <= quality <= 5):
        raise ValueError(f"Quality must be between 0 and 5, got {quality}")

    if today is None:
        today = date.today()

    recalled = quality >= 3

    if recalled:
        # Compute new interval based on repetition count
        if repetitions == 0:
            new_interval = 1
        elif repetitions == 1:
            new_interval = 6
        else:
            new_interval = round(interval * ease_factor)

        # Update ease factor using the SM-2 formula
        delta_ef = 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)
        new_ease_factor = ease_factor + delta_ef
        # Enforce minimum ease factor
        new_ease_factor = max(1.3, new_ease_factor)

        new_repetitions = repetitions + 1
    else:
        # Incorrect response: reset to beginning
        new_interval = 1
        new_ease_factor = ease_factor  # EF is unchanged on failure
        new_repetitions = 0

    # Clamp interval to at least 1
    new_interval = max(1, new_interval)

    next_review = today + timedelta(days=new_interval)

    return CardSchedule(
        interval=new_interval,
        ease_factor=round(new_ease_factor, 4),
        repetitions=new_repetitions,
        next_review=next_review,
        recalled=recalled,
    )


def quality_label(quality: int) -> str:
    """Return a human-readable label for a quality value."""
    labels = {
        0: "Complete Blackout",
        1: "Incorrect (familiar)",
        2: "Incorrect (easy to recall)",
        3: "Correct (difficult)",
        4: "Correct (hesitation)",
        5: "Perfect",
    }
    return labels.get(quality, f"Unknown ({quality})")


def ease_factor_description(ef: float) -> str:
    """Return a qualitative description of an ease factor."""
    if ef >= 2.5:
        return "Easy"
    if ef >= 2.0:
        return "Moderate"
    if ef >= 1.5:
        return "Hard"
    return "Very Hard"
