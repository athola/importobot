"""Lazy loading utilities for efficient data management."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


class LazyDataLoader:
    """Efficient loader for large data structures with caching."""

    @staticmethod
    @lru_cache(maxsize=32)
    def load_templates(template_type: str) -> dict[str, Any]:
        """Load templates from external files with caching."""
        data_dir = Path(__file__).parent.parent / "data" / "templates"
        template_file = data_dir / f"{template_type}.json"

        if template_file.exists():
            with open(template_file, encoding="utf-8") as f:
                raw_data = json.load(f)
                if isinstance(raw_data, dict):
                    return {key.lower(): value for key, value in raw_data.items()}
        return {}

    @staticmethod
    def create_summary_comment(
        data_structure: dict[str, Any], max_items: int = 3
    ) -> str:
        """Generate summary comments for large data structures."""
        if not data_structure:
            return "# Empty data structure"

        keys = list(data_structure.keys())[:max_items]
        key_summary = ", ".join(keys)
        total_count = len(data_structure)

        if total_count > max_items:
            key_summary += f"... ({total_count} total items)"

        return f"# Data structure with: {key_summary}"
