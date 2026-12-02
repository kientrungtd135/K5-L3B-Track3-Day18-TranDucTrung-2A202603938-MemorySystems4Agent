from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import UserProfileStore


def make_config(tmp_path: Path):
    return replace(load_config(), state_dir=tmp_path / "state", compact_threshold_tokens=80, compact_keep_messages=2)


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    assert store.read_text("alice") == ""
    store.write_text("alice", "Huế và Huế")
    store.write_text("bob", "Hà Nội")
    assert store.edit_text("alice", "Huế", "Đà Nẵng")
    assert store.read_text("alice") == "Đà Nẵng và Huế"
    assert store.read_text("bob") == "Hà Nội"
    assert not store.edit_text("alice", "không có", "x")
    assert UserProfileStore(tmp_path / "profiles").read_text("alice") == "Đà Nẵng và Huế"


def test_compact_trigger(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    agent.reply("one", "long", "Mình tên là Ngọc An.")
    for index in range(12):
        agent.reply("one", "long", "Một bối cảnh dài để thử compact. " * 12 + str(index))
    ctx = agent.compact_memory.context("one\0long")
    assert ctx["compactions"] >= 2
    assert "Ngọc An" in ctx["summary"]
    assert len(ctx["messages"]) <= 2
    assert agent.compaction_count("empty") == 0


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    advanced = AdvancedAgent(config, force_offline=True)
    baseline = BaselineAgent(config, force_offline=True)
    for agent in (advanced, baseline):
        agent.reply("one", "learn", "Mình tên là Lan Anh. Mình đang sống ở Huế.")
    fresh = AdvancedAgent(config, force_offline=True)
    answer = fresh.reply("one", "new", "Mình tên gì và đang sống ở đâu?")["response"]
    assert "Lan Anh" in answer and "Huế" in answer
    assert "Lan Anh" not in baseline.reply("one", "new", "Mình tên gì?")["response"]
    assert "Lan Anh" not in fresh.reply("other", "new", "Mình tên gì?")["response"]


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline, advanced = BaselineAgent(config, True), AdvancedAgent(config, True)
    for index in range(25):
        message = "Thông tin kỹ thuật dài không phải hồ sơ cá nhân. " * 10 + str(index)
        baseline.reply("one", "long", message)
        advanced.reply("one", "long", message)
    assert advanced.compaction_count("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")


def test_correction_and_noise_outside_dataset(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), True)
    for text in ("Mình ở Nha Trang. Mình làm backend engineer.",
                 "Mình không còn ở Nha Trang, giờ mình chuyển sang sống ở Huế.",
                 "Hà Nội chỉ là nơi đi họp, mình không sống ở đó.",
                 "Product manager chỉ là câu đùa, nghề của mình vẫn là backend engineer."):
        agent.reply("one", "learn", text)
    answer = agent.reply("one", "fresh", "Hiện tại mình ở đâu và làm nghề gì?")["response"]
    assert "Huế" in answer and "backend engineer" in answer
    assert "Nha Trang" not in answer and "Hà Nội" not in answer and "product manager" not in answer


def test_confidence_threshold_changes_persistence(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    cautious = AdvancedAgent(config, True)
    cautious.reply("one", "low", "Có lẽ mình ở Huế.")
    assert cautious.profile_store.facts("one") == {}
    permissive = AdvancedAgent(replace(config, confidence_threshold=0.5), True)
    permissive.reply("two", "low", "Có lẽ mình ở Huế.")
    assert permissive.profile_store.facts("two")["location"] == "Huế"
    cautious.reply("one", "high", "Mình ở Đà Nẵng.")
    assert cautious.profile_store.facts("one")["location"] == "Đà Nẵng"


def test_memory_decay_expires_preferences_but_keeps_identity(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MEMORY_DECAY_DAYS", "30")
    config = make_config(tmp_path)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    agent = AdvancedAgent(config, True)
    agent.clock = lambda: start
    agent.reply("one", "learn", "Mình tên là Lan Anh. Mình ở Huế. Mình thích Python.")
    assert "interests" in agent.profile_store.facts("one")
    restarted = AdvancedAgent(config, True)
    restarted.clock = lambda: start + timedelta(days=31)
    answer = restarted.reply("one", "fresh", "Mình tên gì và ở đâu?")["response"]
    assert "Lan Anh" in answer and "Huế" in answer
    assert "interests" not in restarted.profile_store.facts("one")
    assert restarted.profile_store.decay("one", start + timedelta(days=31), 30) == []


def test_live_path_uses_provider_model_without_network(tmp_path: Path, monkeypatch) -> None:
    class FakeOutput:
        content = "Đã hiểu."
        usage_metadata = {"input_tokens": 12}
    class FakeModel:
        def __init__(self):
            self.prompts = []
        def invoke(self, prompt):
            self.prompts.append(prompt)
            return FakeOutput()
    baseline_model, advanced_model = FakeModel(), FakeModel()
    monkeypatch.setattr("agent_baseline.build_chat_model", lambda model: baseline_model)
    monkeypatch.setattr("agent_advanced.build_chat_model", lambda model: advanced_model)
    config = replace(make_config(tmp_path), live_mode=True)
    baseline = BaselineAgent(config)
    advanced = AdvancedAgent(config)
    assert baseline.reply("one", "thread", "Mình tên là Lan Anh.")["mode"] == "live"
    assert advanced.reply("one", "thread", "Mình tên là Lan Anh.")["provider_input_tokens"] == 12
    assert len(baseline_model.prompts[0]) == 1
    assert any("Lan Anh" in text for role, text in advanced_model.prompts[0] if role == "system")
    baseline.reply("one", "thread", "Mình tên gì?")
    assert len(baseline_model.prompts[1]) == 3
    offline = AdvancedAgent(config, force_offline=True)
    assert offline.reply("one", "other", "Mình tên gì?")["mode"] == "offline"
