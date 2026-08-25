"""Python client to the SDMX xcore API."""

from importlib.metadata import PackageNotFoundError, version

from py_xcore.example import greet, parse_names, summarise_lengths

try:
    __version__ = version("py-xcore")
except PackageNotFoundError:  # pragma: no cover - only hit in a non-installed tree
    __version__ = "0.0.0.dev0"

__all__ = [
    "__version__",
    "greet",
    "parse_names",
    "summarise_lengths",
]
