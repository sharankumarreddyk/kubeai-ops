"""JSON output formatting for KubeAI CLI."""

from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel
from rich.console import Console
from rich.syntax import Syntax

console = Console()


class JSONEncoder(json.JSONEncoder):
    """Custom JSON encoder for KubeAI objects."""

    def default(self, obj: Any) -> Any:
        """Convert objects to JSON-serializable types."""
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, Enum):
            return obj.value
        if isinstance(obj, set):
            return list(obj)
        if isinstance(obj, BaseModel):
            return obj.model_dump()
        return super().default(obj)


class JSONOutput:
    """JSON output formatter."""

    @staticmethod
    def format(data: Any, pretty: bool = True) -> str:
        """Format data as JSON string."""
        indent = 2 if pretty else None
        return json.dumps(data, cls=JSONEncoder, indent=indent, sort_keys=True)

    @staticmethod
    def print(data: Any, pretty: bool = True, syntax_highlight: bool = True) -> None:
        """Print data as JSON to console."""
        json_str = JSONOutput.format(data, pretty=pretty)

        if syntax_highlight and pretty:
            syntax = Syntax(json_str, "json", theme="monokai", line_numbers=False)
            console.print(syntax)
        else:
            console.print(json_str)

    @staticmethod
    def print_model(model: BaseModel, pretty: bool = True, syntax_highlight: bool = True) -> None:
        """Print a Pydantic model as JSON."""
        data = model.model_dump()
        JSONOutput.print(data, pretty=pretty, syntax_highlight=syntax_highlight)

    @staticmethod
    def print_models(models: list[BaseModel], pretty: bool = True, syntax_highlight: bool = True) -> None:
        """Print a list of Pydantic models as JSON array."""
        data = [model.model_dump() for model in models]
        JSONOutput.print(data, pretty=pretty, syntax_highlight=syntax_highlight)


def to_json(obj: Any, pretty: bool = True) -> str:
    """Convert object to JSON string."""
    return JSONOutput.format(obj, pretty=pretty)


def print_json(obj: Any, pretty: bool = True) -> None:
    """Print object as JSON."""
    JSONOutput.print(obj, pretty=pretty)
