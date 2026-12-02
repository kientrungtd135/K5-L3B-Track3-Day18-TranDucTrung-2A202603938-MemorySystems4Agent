from __future__ import annotations

import json
import tempfile
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def recall_points(answer: str, expected: list[str]) -> float:
    if not expected:
        return 0.0
    norm = lambda text: unicodedata.normalize("NFC", text).casefold()
    found = sum(norm(item) in norm(answer) for item in expected)
    return 1.0 if found == len(expected) else 0.5 if found else 0.0


def heuristic_quality(answer: str, expected: list[str]) -> float:
    # A simple lexical heuristic: recall earns four points; a concise nonempty answer earns one.
    return min(5.0, 4 * recall_points(answer, expected) + (1 if answer.strip() and len(answer) <= 500 else 0))


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {conversation["user_id"] for conversation in conversations}
    before = sum(agent.memory_file_size(user) for user in users)
    threads: set[str] = set()
    recall: list[float] = []
    quality: list[float] = []
    for ci, conversation in enumerate(conversations):
        user = conversation["user_id"]
        training = f"training-{ci}-{conversation['id']}"
        threads.add(training)
        for turn in conversation["turns"]:
            agent.reply(user, training, turn)
        for qi, question in enumerate(conversation["recall_questions"]):
            thread = f"recall-{ci}-{qi}-{conversation['id']}"
            threads.add(thread)
            answer = agent.reply(user, thread, question["question"])["response"]
            expected = question["expected_contains"]
            recall.append(recall_points(answer, expected))
            quality.append(heuristic_quality(answer, expected))
    return BenchmarkRow(agent_name, sum(agent.token_usage(t) for t in threads),
                        sum(agent.prompt_token_usage(t) for t in threads),
                        sum(recall) / len(recall) if recall else 0,
                        sum(quality) / len(quality) if quality else 0,
                        sum(agent.memory_file_size(user) for user in users) - before,
                        sum(agent.compaction_count(t) for t in threads))


def format_rows(rows: list[BenchmarkRow]) -> str:
    headers = ["Agent", "Agent tokens only", "Prompt tokens processed", "Cross-session recall", "Response quality", "Memory growth (bytes)", "Compactions"]
    body = [[r.agent_name, r.agent_tokens_only, r.prompt_tokens_processed, f"{r.recall_score:.3f}", f"{r.response_quality:.3f}", r.memory_growth_bytes, r.compactions] for r in rows]
    from tabulate import tabulate
    return tabulate(body, headers=headers, tablefmt="github")


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    config = load_config(root)
    for index, (title, filename) in enumerate((("Standard", "conversations.json"), ("Long-context stress", "advanced_long_context.json"))):
        conversations = load_conversations(config.data_dir / filename)
        rows = []
        for name, cls in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
            with tempfile.TemporaryDirectory() as temporary:
                isolated = replace(config, state_dir=Path(temporary))
                rows.append(run_agent_benchmark(name, cls(isolated, force_offline=True), conversations, isolated))
        if index:
            print()
        print(f"## {title}\n{format_rows(rows)}")


if __name__ == "__main__":
    main()
