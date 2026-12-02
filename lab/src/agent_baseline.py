from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import answer_from_facts, estimate_tokens, extract_profile_updates
from model_provider import build_chat_model, message_text


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


class BaselineAgent:
    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self.langchain_agent = self._maybe_build_langchain_agent() if self.config.live_mode and not force_offline else None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        if self.langchain_agent is not None:
            return self._reply_live(f"{user_id}\0{thread_id}", message)
        return self._reply_offline(f"{user_id}\0{thread_id}", message)

    def _reply_live(self, key: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(key, SessionState())
        prompt = [(item["role"], item["content"]) for item in session.messages] + [("user", message)]
        output = self.langchain_agent.invoke(prompt)
        response = message_text(output)
        estimated_prompt = sum(estimate_tokens(content) for _, content in prompt)
        session.messages.extend(({"role": "user", "content": message}, {"role": "assistant", "content": response}))
        session.token_usage += estimate_tokens(message) + estimate_tokens(response)
        session.prompt_tokens_processed += estimated_prompt
        return {"response": response, "prompt_tokens": estimated_prompt, "provider_input_tokens": (getattr(output, "usage_metadata", None) or {}).get("input_tokens"), "mode": "live"}

    def token_usage(self, thread_id: str) -> int:
        return sum(s.token_usage for k, s in self.sessions.items() if k.endswith("\0" + thread_id))

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(s.prompt_tokens_processed for k, s in self.sessions.items() if k.endswith("\0" + thread_id))

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(thread_id, SessionState())
        facts: dict[str, str] = {}
        for old in session.messages:
            if old["role"] == "user":
                facts.update(extract_profile_updates(old["content"]))
        prompt = sum(estimate_tokens(item["content"]) for item in session.messages) + estimate_tokens(message)
        response = answer_from_facts(message, facts)
        session.messages.extend(({"role": "user", "content": message}, {"role": "assistant", "content": response}))
        session.token_usage += estimate_tokens(message) + estimate_tokens(response)
        session.prompt_tokens_processed += prompt
        return {"response": response, "prompt_tokens": prompt, "mode": "offline"}

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
