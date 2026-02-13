"""サイト固有のスクレイパー."""

from .keibabook import DanwaEntry, KeibabookScraper, TrainingEntry
from .netkeiba import NetkeibaScraper, RaceNameEntry
from .nishida import NishidaScraper, SpeedFigureEntry

__all__ = [
    "DanwaEntry",
    "KeibabookScraper",
    "NetkeibaScraper",
    "NishidaScraper",
    "RaceNameEntry",
    "SpeedFigureEntry",
    "TrainingEntry",
]
