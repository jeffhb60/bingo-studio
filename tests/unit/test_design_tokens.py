"""Design-token contrast checks without a browser dependency."""

import re
from pathlib import Path

import pytest

from bingo_studio.domain.accounts import ACCENTS

CSS = Path(__file__).resolve().parents[2] / "src/bingo_studio/web/static/design.css"


def luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    weights = (0.2126, 0.7152, 0.0722)
    return sum(weight * value for weight, value in zip(weights, linear, strict=True))


def contrast(first: str, second: str) -> float:
    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def tokens():
    source = CSS.read_text(encoding="utf-8")
    root = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-f]{6})", source.split("}", 1)[0]))
    accents = dict(re.findall(r'\[data-accent="(\w+)"\] \{ --accent: (#[0-9a-f]{6});', source))
    return root, accents


def test_accent_choices_match_domain():
    root, accents = tokens()
    assert set(accents) == ACCENTS
    assert root["accent"] == accents["lime"]


@pytest.mark.parametrize("accent", sorted(ACCENTS))
def test_accent_contrast(accent):
    root, accents = tokens()
    color = accents[accent]
    assert contrast(color, root["on-accent"]) >= 4.5
    for surface in ("bg", "surface", "surface-raised"):
        assert contrast(color, root[surface]) >= 4.5


def test_semantic_text_and_boundary_contrast():
    root, _ = tokens()
    for surface in ("bg", "surface", "surface-raised"):
        for token in ("text", "muted", "danger", "warning"):
            assert contrast(root[token], root[surface]) >= 4.5
        for token in ("border", "focus"):
            assert contrast(root[token], root[surface]) >= 3
    assert contrast(root["danger"], root["on-danger"]) >= 4.5
