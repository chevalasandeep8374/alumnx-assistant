"""Show how much of this month's Gemini budget is left, in USD. It costs nothing and never shows the key.

Run from the project root: backend\\.venv\\Scripts\\python backend\\budget.py
"""

import os
import sys

import gemini


def lines(answer, key):
    """One line for each value that the server sent. A value that holds the key is left out."""
    for name, value in answer.items():
        if isinstance(value, dict):
            yield from lines(value, key)
        elif key not in str(value):
            yield f"{name}: {value}"


if __name__ == "__main__":
    try:
        print("\n".join(lines(gemini.budget(), os.environ[gemini.KEY].strip())))
    except gemini.GeminiError as error:
        sys.exit(f"The budget is not known: {error}")
