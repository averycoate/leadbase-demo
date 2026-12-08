"""AI features: prompt, JSON answer schema and a test-mode fallback for each."""

from .common import PLAIN
from .deals import explain_deal
from .repairs import repair_estimate
from .search import filters, filters_to_params, summarize_filters
