"""サイト固有のスクレイパー."""

from .keibabook import KeibabookScraper
from .netkeiba import NetkeibaScraper

__all__ = [
    "KeibabookScraper",
    "NetkeibaScraper",
]
