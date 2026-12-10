"""Standalone demo: run the Application Insights ticket pipeline directly.

Run with: python examples/log_agent.py  (or `make example`)
"""

import sys
from pathlib import Path

# Make the repository root importable when this file is run directly.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langpoem import Ollama
from langpoem.agents import AppinsightAgent

if __name__ == "__main__":
    pipeline = (
        AppinsightAgent()
        .llm(Ollama())
        .text(
            "Hi, could you please check the issue reported under operation ID "
            "b7e4c1a0-3f5d-4e2b-9a6c-7d8e9f0a1b2c?"
        )
        .build()
        .run()
    )
    print("Filters:", pipeline.filters)
    print("Ticket:", pipeline.ticket)
