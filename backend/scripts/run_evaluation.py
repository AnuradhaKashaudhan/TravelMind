"""Run versioned TravelMind planning evaluations."""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path


def main() -> None:
    """Parse evaluation options and print the machine-readable summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="use configured live providers"
    )
    parser.add_argument(
        "--scenario", action="append", help="scenario ID; repeat to select multiple"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(
            os.environ.get("EVALUATION_OUTPUT_DIR", "/workspace/docs/evaluation")
        ),
    )
    arguments = parser.parse_args()

    if arguments.live:
        if os.environ.get("USE_FAKE_PROVIDERS", "").casefold() == "true":
            parser.error("--live refuses USE_FAKE_PROVIDERS=true")
        provider = os.environ.get("LLM_PROVIDER", "gemini").casefold()
        key_name = (
            "OPENAI_API_KEY"
            if provider in {"openai", "openai_compatible"}
            else "GEMINI_API_KEY"
        )
        if not os.environ.get(key_name):
            parser.error(f"--live requires {key_name} for the configured provider")
    else:
        os.environ["USE_FAKE_PROVIDERS"] = "true"
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["FALLBACK_LLM_PROVIDER"] = ""

    from app.evaluation.runner import run_evaluation

    asyncio.run(
        run_evaluation(
            scenario_ids=set(arguments.scenario) if arguments.scenario else None,
            live=arguments.live,
            output_dir=arguments.output_dir,
        )
    )
    print((arguments.output_dir / "latest.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
