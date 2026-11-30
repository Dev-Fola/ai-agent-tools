"""Ask the agent one question and watch every tool call.

    python src/ask.py "What is the total difference on CLM-007?"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent import GeminiChat, ScriptedChat, ask, load_env  # noqa: E402
from tools import ToolLog, Tools  # noqa: E402


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--mock"]
    if not args:
        print(__doc__)
        return
    load_env()
    chat = ScriptedChat() if "--mock" in sys.argv else GeminiChat()
    print(f"Q: {args[0]}\n  model: {chat.model}")
    result = ask(args[0], chat, Tools(), ToolLog(echo=True), "cli")
    print(f"A: {result['answer']}")


if __name__ == "__main__":
    main()
