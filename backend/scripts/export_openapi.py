"""Export the FastAPI OpenAPI schema for frontend client generation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.main import app


def main() -> None:
    """Write the generated OpenAPI document to stdout or a file."""
    document = json.dumps(app.openapi(), indent=2) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(document, encoding="utf-8")
    else:
        sys.stdout.write(document)


if __name__ == "__main__":
    main()
