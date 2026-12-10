"""
AI Drum Coach - Rudiment Library (Phase 2 starter).

This module creates expected musical events for rudiments. It is a reference
library only: it does not yet detect notes played by a drummer.
"""

from dataclasses import dataclass
from typing import List
import argparse
import json


@dataclass(frozen=True)
class PatternStep:
    hand: str
    stroke_type: str = "tap"
    label: str = "Tap"
    accent_level: int = 1


@dataclass(frozen=True)
class Rudiment:
    key: str
    name: str
    description: str
    sticking: str
    subdivision_beats: float
    steps: tuple
    notes: str = ""
    pattern_length_beats: float = 0.0


@dataclass(frozen=True)
class ExpectedEvent:
    rudiment: str
    repetition: int
    step_index: int
    hand: str
    stroke_type: str
    label: str
    beat_position: float
    time_seconds: float
    accent_level: int


def _make_steps(sticking, accent_indices=()):
    return tuple(
        PatternStep(
            hand=hand,
            stroke_type="accent" if index in accent_indices else "tap",
            label="Accent" if index in accent_indices else "Tap",
            accent_level=2 if index in accent_indices else 1,
        )
        for index, hand in enumerate(sticking)
    )


RUDIMENTS = {
    "single_stroke_roll": Rudiment(
        key="single_stroke_roll",
        name="Single Stroke Roll",
        description="Alternating single strokes.",
        sticking="R L R L",
        subdivision_beats=0.5,
        steps=_make_steps("RLRL"),
        notes="Starter phrase: repeat R L evenly.",
        pattern_length_beats=2.0,
    ),
    "double_stroke_roll": Rudiment(
        key="double_stroke_roll",
        name="Double Stroke Roll",
        description="Two strokes with each hand before changing hands.",
        sticking="R R L L",
        subdivision_beats=0.5,
        steps=_make_steps("RRLL"),
        notes="Starter phrase: repeat R R L L evenly.",
        pattern_length_beats=2.0,
    ),
    "single_paradiddle": Rudiment(
        key="single_paradiddle",
        name="Single Paradiddle",
        description="Four-note sticking with an accent on the first note of each group.",
        sticking="R L R R | L R L L",
        subdivision_beats=0.25,
        steps=_make_steps("RLRRLRLL", accent_indices=(0, 4)),
        notes="The first note of each four-note group is accented.",
        pattern_length_beats=2.0,
    ),
    "flam": Rudiment(
        key="flam",
        name="Flam",
        description="A quiet grace note followed closely by a louder primary note.",
        sticking="lR / rL",
        subdivision_beats=1.0,
        steps=(
            PatternStep("L", "flam_grace", "Left grace note", 1),
            PatternStep("R", "flam_primary", "Right primary note", 2),
            PatternStep("R", "flam_grace", "Right grace note", 1),
            PatternStep("L", "flam_primary", "Left primary note", 2),
        ),
        notes="Grace notes are scheduled 0.08 beats before the primary notes.",
        pattern_length_beats=2.0,
    ),
}

# Flam-specific offsets within one two-beat phrase.
_FLAM_BEAT_OFFSETS = (-0.08, 0.0, 0.92, 1.0)


def list_rudiments():
    return [
        {
            "key": item.key,
            "name": item.name,
            "sticking": item.sticking,
            "description": item.description,
        }
        for item in RUDIMENTS.values()
    ]


def get_rudiment(key: str) -> Rudiment:
    try:
        return RUDIMENTS[key]
    except KeyError as exc:
        raise ValueError(
            f"Unknown rudiment '{key}'. Available: {', '.join(RUDIMENTS)}"
        ) from exc


def generate_expected_events(
    rudiment_key: str,
    bpm: float = 80.0,
    repetitions: int = 2,
    start_time: float = 0.0,
) -> List[ExpectedEvent]:
    """Expand a rudiment into expected strokes with beat and time positions."""
    if bpm <= 0:
        raise ValueError("BPM must be greater than zero.")
    if repetitions < 1:
        raise ValueError("Repetitions must be at least 1.")

    rudiment = get_rudiment(rudiment_key)
    seconds_per_beat = 60.0 / bpm
    events = []

    for repetition in range(repetitions):
        phrase_start = repetition * rudiment.pattern_length_beats

        for index, step in enumerate(rudiment.steps):
            if rudiment.key == "flam":
                local_beat = _FLAM_BEAT_OFFSETS[index]
            else:
                local_beat = index * rudiment.subdivision_beats

            beat_position = phrase_start + local_beat
            # A first flam grace note is a lead-in. Keep its event before beat zero.
            event_time = start_time + beat_position * seconds_per_beat

            events.append(
                ExpectedEvent(
                    rudiment=rudiment.name,
                    repetition=repetition + 1,
                    step_index=index + 1,
                    hand=step.hand,
                    stroke_type=step.stroke_type,
                    label=step.label,
                    beat_position=beat_position,
                    time_seconds=event_time,
                    accent_level=step.accent_level,
                )
            )

    return sorted(events, key=lambda event: event.time_seconds)


def events_as_dicts(events: List[ExpectedEvent]):
    return [
        {
            "rudiment": event.rudiment,
            "repetition": event.repetition,
            "step": event.step_index,
            "hand": event.hand,
            "stroke_type": event.stroke_type,
            "label": event.label,
            "beat_position": round(event.beat_position, 4),
            "time_seconds": round(event.time_seconds, 4),
            "accent_level": event.accent_level,
        }
        for event in events
    ]


def print_library():
    print("\nAI DRUM COACH - RUDIMENT LIBRARY")
    print("=" * 58)
    for item in list_rudiments():
        print(f"\n{item['name']} [{item['key']}]")
        print(f"Sticking: {item['sticking']}")
        print(item["description"])


def main():
    parser = argparse.ArgumentParser(
        description="Inspect and preview the AI Drum Coach rudiment library."
    )
    parser.add_argument("--rudiment", choices=list(RUDIMENTS), help="Preview one pattern.")
    parser.add_argument("--bpm", type=float, default=80.0)
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    print_library()

    if args.rudiment:
        events = generate_expected_events(args.rudiment, args.bpm, args.reps)
        print(f"\nEXPECTED EVENTS: {args.rudiment} at {args.bpm:g} BPM")
        if args.json:
            print(json.dumps(events_as_dicts(events), indent=2))
        else:
            print("Rep | Step | Hand | Type          | Time (sec) | Beat")
            print("-" * 66)
            for event in events:
                print(
                    f"{event.repetition:>3} | {event.step_index:>4} | "
                    f"{event.hand:>4} | {event.stroke_type:<13} | "
                    f"{event.time_seconds:>10.3f} | {event.beat_position:>5.2f}"
                )


if __name__ == "__main__":
    main()
