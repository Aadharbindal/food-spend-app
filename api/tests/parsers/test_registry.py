"""Tests for parser selection in the registry."""

from app.parsers.base import Detection, InvoiceParser
from app.parsers.models import DocKind, Platform
from app.parsers.registry import DETECTION_THRESHOLD, ParserRegistry, default_registry


class FakeParser:
    platform = Platform.ZOMATO
    parser_version = "fake-1"
    known_fingerprints: frozenset[str] = frozenset()

    def __init__(self, score: float) -> None:
        self._score = score

    def detect(self, doc: object) -> Detection:
        return Detection(score=self._score, doc_kind=DocKind.UNKNOWN)

    def parse(self, doc: object) -> object:
        raise NotImplementedError

    def redaction_labels(self) -> object:
        raise NotImplementedError


def registry_of(*scores: float) -> tuple[ParserRegistry, list[FakeParser]]:
    registry = ParserRegistry()
    parsers = [FakeParser(score) for score in scores]
    for parser in parsers:
        registry.register(parser)  # pyright: ignore[reportArgumentType]
    return registry, parsers


def select_parser(registry: ParserRegistry) -> InvoiceParser | None:
    selected = registry.select(object())  # pyright: ignore[reportArgumentType]
    return None if selected is None else selected[0]


def test_registry_picks_highest_score() -> None:
    registry, parsers = registry_of(0.7, 0.9)
    assert select_parser(registry) is parsers[1]


def test_registry_returns_detection_with_parser() -> None:
    registry, _ = registry_of(0.9)
    selected = registry.select(object())  # pyright: ignore[reportArgumentType]
    assert selected is not None
    assert selected[1].score == 0.9


def test_registry_returns_none_below_threshold() -> None:
    registry, _ = registry_of(0.59, 0.1)
    assert select_parser(registry) is None


def test_registry_accepts_score_at_threshold() -> None:
    registry, parsers = registry_of(DETECTION_THRESHOLD)
    assert select_parser(registry) is parsers[0]


def test_registry_tie_uses_registration_order() -> None:
    registry, parsers = registry_of(0.8, 0.8)
    assert select_parser(registry) is parsers[0]


def test_empty_registry_selects_nothing() -> None:
    assert select_parser(ParserRegistry()) is None


def test_default_registry_is_a_fresh_registry() -> None:
    assert default_registry() is not default_registry()
