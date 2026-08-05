"""Entity resolution against the governed catalog (EATP-002's metric
registry, docs/catalogs/glossary.md and the conformed dimensions actually
built by EATP-001) -- never against raw table/column names.
"""

from .resolve import Candidate, ResolutionResult, resolve_dimension_filters, resolve_metric

__all__ = ["Candidate", "ResolutionResult", "resolve_dimension_filters", "resolve_metric"]
