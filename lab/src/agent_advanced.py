from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from typing import Any

from config import LabConfig, load_config
from memory_store import CompactMemoryManager, UserProfileStore, answer_from_facts, estimate_tokens, extract_profile_updates, profile_confidence
from model_provider import build_chat_model, message_text


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(self.config.compact_threshold_tokens, self.config.compact_keep_messages)
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self.decay_days = int(os.getenv("MEMORY_DECAY_DAYS", "0"))
        self.clock = lambda: datetime.now(timezone.utc)
        self.langchain_agent = self._maybe_build_langchain_agent() if self.config.live_mode and not force_offline else None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        if self.langchain_agent is not None:
            return self._reply_live(user_id, thread_id, message)
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self.compact_memory.state if key.endswith("\0" + thread_id))

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        key = self._prepare_memory(user_id, thread_id, message)
        prompt = self._estimate_prompt_context_tokens(user_id, key)
        response = self._offline_response(user_id, key, message)
        self._finish_turn(thread_id, key, message, response, prompt)
        return {"response": response, "prompt_tokens": prompt, "mode": "offline"}

    def _prepare_memory(self, user_id: str, thread_id: str, message: str) -> str:
        if self.decay_days > 0:
            self.profile_store.decay(user_id, self.clock(), self.decay_days)
        updates = extract_profile_updates(message)
        if profile_confidence(message) < self.config.confidence_threshold:
            updates = {}
        if updates:
            self.profile_store.upsert(user_id, updates, self.clock() if self.decay_days > 0 else None)
        key = f"{user_id}\0{thread_id}"
        self.compact_memory.append(key, "user", message)
        return key

    def _finish_turn(self, thread_id: str, key: str, message: str, response: str, prompt: int) -> None:
        self.compact_memory.append(key, "assistant", response)
        self.thread_tokens[thread_id] = self.thread_tokens.get(thread_id, 0) + estimate_tokens(message) + estimate_tokens(response)
        self.thread_prompt_tokens[thread_id] = self.thread_prompt_tokens.get(thread_id, 0) + prompt

    def _reply_live(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        key = self._prepare_memory(user_id, thread_id, message)
        context = self.compact_memory.context(key)
        profile = self.profile_store.read_text(user_id)
        system = "Use the current user profile and compressed history when answering. Prefer corrected facts.\n" + profile + "\nSummary: " + context["summary"]
        prompt_messages = [("system", system)] + [(item["role"], item["content"]) for item in context["messages"]]
        output = self.langchain_agent.invoke(prompt_messages)
        response = message_text(output)
        prompt = sum(estimate_tokens(content) for _, content in prompt_messages)
        self._finish_turn(thread_id, key, message, response, prompt)
        return {"response": response, "prompt_tokens": prompt, "provider_input_tokens": (getattr(output, "usage_metadata", None) or {}).get("input_tokens"), "mode": "live"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        ctx = self.compact_memory.context(thread_id)
        return estimate_tokens(self.profile_store.read_text(user_id)) + estimate_tokens(ctx["summary"]) + sum(estimate_tokens(item["content"]) for item in ctx["messages"])

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        facts = self.profile_store.facts(user_id)
        return answer_from_facts(message, facts)

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
