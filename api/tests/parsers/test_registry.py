"""Tests for parser selection in the registry."""

from app.parsers.base import Detection, InvoiceParser, ParserResult
from app.parsers.document import ExtractedDocument
from app.parsers.models import DocKind, Platform
from app.parsers.redaction import RedactionLabels
from app.parsers.registry import (
    DETECTION_THRESHOLD,
    ParserRegistry,
    current_parser_versions,
    default_registry,
)
from app.parsers.swiggy.email import PARSER_VERSION as SWIGGY_EMAIL_VERSION
from app.parsers.swiggy.invoice import PARSER_VERSION as SWIGGY_VERSION
from app.parsers.zomato.invoice import PARSER_VERSION as ZOMATO_VERSION
from app.parsers.zomato.summary import PARSER_VERSION as SUMMARY_VERSION

EMPTY_DOCUMENT = ExtractedDocument(pages=(), producer=None)


class FakeParser:
    platform = Platform.ZOMATO
    parser_version = "fake-1"
    known_fingerprints: frozenset[str] = frozenset()

    def __init__(self, score: float) -> None:
        self._score = score

    def detect(self, doc: ExtractedDocument) -> Detection:
        return Detection(score=self._score, doc_kind=DocKind.UNKNOWN)

    def parse(self, doc: ExtractedDocument) -> ParserResult:
        raise NotImplementedError

    def redaction_labels(self) -> RedactionLabels:
        raise NotImplementedError


def registry_of(*scores: float) -> tuple[ParserRegistry, list[FakeParser]]:
    registry = ParserRegistry()
    parsers = [FakeParser(score) for score in scores]
    for parser in parsers:
        registry.register(parser)
    return registry, parsers


def select_parser(registry: ParserRegistry) -> InvoiceParser | None:
    selected = registry.select(EMPTY_DOCUMENT)
    return None if selected is None else selected[0]


def test_registry_picks_highest_score() -> None:
    registry, parsers = registry_of(0.7, 0.9)
    assert select_parser(registry) is parsers[1]


def test_registry_returns_detection_with_parser() -> None:
    registry, _ = registry_of(0.9)
    selected = registry.select(EMPTY_DOCUMENT)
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


def test_current_parser_versions_are_the_built_in_parsers_versions() -> None:
    assert current_parser_versions() == frozenset(
        {ZOMATO_VERSION, SUMMARY_VERSION, SWIGGY_VERSION, SWIGGY_EMAIL_VERSION}
    )
