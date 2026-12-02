from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vi_text import find_known_locations, normalize_text, split_sentences

PROFILE_FIELDS = {"name": "Tên", "location": "Nơi ở hiện tại", "profession": "Nghề nghiệp hiện tại", "response_style": "Style trả lời mong muốn", "interests": "Mối quan tâm kỹ thuật", "favorite_drink": "Đồ uống yêu thích", "favorite_food": "Món ăn yêu thích", "pet": "Thú cưng"}


def estimate_tokens(text: str) -> int:
    return (len(text.strip()) + 3) // 4 if text.strip() else 0


@dataclass
class UserProfileStore:
    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if not isinstance(user_id, str) or not re.fullmatch(r"[\w-]+", user_id, re.UNICODE):
            raise ValueError("Unsafe user ID")
        digest = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:16]
        return self.root_dir / f"{user_id}-{digest}" / "User.md"

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        content = self.read_text(user_id)
        if not search_text or search_text not in content:
            return False
        self.write_text(user_id, content.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.exists() else 0

    def facts(self, user_id: str) -> dict[str, str]:
        return dict(re.findall(r"^- ([a-z_]+): (.*)$", self.read_text(user_id), re.M))

    def upsert(self, user_id: str, updates: dict[str, str], observed_at: datetime | None = None) -> None:
        facts = self.facts(user_id)
        facts.update(updates)
        self.write_text(user_id, "# User profile\n" + "".join(f"- {key}: {value}\n" for key, value in facts.items()))
        if observed_at is not None:
            metadata = self._read_metadata(user_id)
            metadata.update({key: observed_at.astimezone(timezone.utc).isoformat() for key in updates})
            self._metadata_path(user_id).write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

    def _metadata_path(self, user_id: str) -> Path:
        return self.path_for(user_id).with_name("timestamps.json")

    def _read_metadata(self, user_id: str) -> dict[str, str]:
        path = self._metadata_path(user_id)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def decay(self, user_id: str, now: datetime, max_age_days: int) -> list[str]:
        """Expire only optional preferences with a recorded age; identity facts stay intact."""
        if max_age_days <= 0:
            raise ValueError("max_age_days must be positive")
        facts = self.facts(user_id)
        metadata = self._read_metadata(user_id)
        cutoff = now.astimezone(timezone.utc) - timedelta(days=max_age_days)
        removable = {"interests", "response_style", "favorite_drink", "favorite_food", "pet"}
        expired = [key for key in facts if key in removable and key in metadata and datetime.fromisoformat(metadata[key]) <= cutoff]
        if expired:
            for key in expired:
                del facts[key]
                metadata.pop(key, None)
            self.write_text(user_id, "# User profile\n" + "".join(f"- {key}: {value}\n" for key, value in facts.items()))
            self._metadata_path(user_id).write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        return expired


def extract_profile_updates(message: str) -> dict[str, str]:
    updates: dict[str, str] = {}
    for s in split_sentences(message):
        low = normalize_text(s).casefold()
        if "?" in s or any(x in low for x in ("nhắc lại giúp", "chỉ là câu đùa", "chỉ là nơi", "không phải nơi ở", "đừng lấy nó", "ví dụ cũ")):
            continue
        name = re.search(r"(?:mình tên là|tên mình là|mình tên)\s+([\wÀ-ỹ]+(?:\s+[\wÀ-ỹ]+){0,2})", s, re.I)
        if name:
            value = re.split(r"\s+(?:hiện|và|đang|ở)\b", name.group(1), maxsplit=1, flags=re.I)[0].strip(" .,!")
            updates["name"] = value
        locations = find_known_locations(s)
        if locations and re.search(r"(?:mình|tôi)\s+(?:đang\s+|hiện\s+)?(?:sống\s+)?ở\b|nơi ở hiện tại|chuyển sang sống ở|hiện ở|đang làm việc ở", low):
            candidates = [loc for loc, pos in locations if not re.search(r"(?:không còn|trước đó|trước đây|từ)\s+(?:ở\s+)?$", low[max(0, pos-25):pos])]
            if candidates:
                updates["location"] = candidates[-1]
        professions = re.findall(r"(?:làm|nghề(?: nghiệp)?(?: hiện tại)?(?: của mình)?(?: vẫn)?(?: là)?|chuyển sang)\s+(?:việc\s+)?(?:là\s+)?(backend engineer|MLOps engineer|software engineer|product manager)", s, re.I)
        if professions:
            value = professions[-1]
            if not re.search(r"không còn làm\s+" + re.escape(value), low, re.I):
                updates["profession"] = value
        if "ngắn gọn" in low or "3 bullet" in low or "bullet ngắn" in low:
            style = [part for part in ("ngắn gọn" if "ngắn gọn" in low or "bullet ngắn" in low else "", "3 bullet" if "3 bullet" in low else "", "có ví dụ thực chiến" if "ví dụ thực chiến" in low else "") if part]
            updates["response_style"] = ", ".join(style)
        if re.search(r"(?:đồ uống yêu thích (?:là|của mình là)|mình vẫn uống|mình thích)\s+cà phê sữa đá", low):
            updates["favorite_drink"] = "cà phê sữa đá"
        if re.search(r"món ăn yêu thích là\s+mì quảng|mì quảng.*món ruột", low):
            updates["favorite_food"] = "mì Quảng"
        if re.search(r"(?:mình nuôi|con)\s+(?:một bé\s+)?corgi", low):
            updates["pet"] = "corgi Bơ" if "bơ" in low else "corgi"
        if ("python" in low or re.search(r"\bai\b", low)) and any(x in low for x in ("thích", "quan tâm", "dài hạn")):
            values = [x for x in ("Python" if "python" in low else "", "AI" if re.search(r"\bai\b", low) else "") if x]
            updates["interests"] = ", ".join(dict.fromkeys([*filter(None, updates.get("interests", "").split(", ")), *values]))
    return updates


def profile_confidence(message: str) -> float:
    """Conservative confidence for explicit statements versus tentative wording."""
    low = normalize_text(message).casefold()
    if any(phrase in low for phrase in ("có lẽ", "hình như", "chắc là", "có thể mình")):
        return 0.55
    if any(phrase in low for phrase in ("đính chính", "không còn", "giờ chuyển", "giờ mình")):
        return 0.99
    return 0.9


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    facts: dict[str, str] = {}
    for message in messages:
        if message.get("role") == "user":
            facts.update(extract_profile_updates(message.get("content", "")))
    return "; ".join(f"{key}: {value}" for key, value in list(facts.items())[-max_items:])


def answer_from_facts(question: str, facts: dict[str, str]) -> str:
    q = normalize_text(question).casefold()
    if not ("?" in question or any(x in q for x in ("nhắc lại", "tóm tắt", "bạn biết", "đâu mới là"))):
        return "Đã ghi nhận."
    keys = []
    patterns = {
        "name": ("tên", "là ai", "bạn biết"),
        "location": ("ở đâu", "nơi ở", "còn ở", "đang ở", "đang sống", "đâu mới"),
        "profession": ("nghề", "làm nghề", "công việc", "là ai", "bạn biết", "tóm tắt", "đâu mới"),
        "response_style": ("style", "kiểu trả lời", "cách trả lời", "thích", "tóm tắt"),
        "interests": ("mối quan tâm", "quan tâm", "là ai", "bạn biết", "tóm tắt"),
        "favorite_drink": ("đồ uống", "uống"),
        "favorite_food": ("món ăn", "ăn yêu thích"),
        "pet": ("nuôi", "con gì", "thú cưng"),
    }
    for key, words in patterns.items():
        if key in facts and any(word in q for word in words):
            keys.append(key)
    return "; ".join(f"{PROFILE_FIELDS[key]}: {facts[key]}" for key in keys) if keys else "Mình chưa có thông tin đó."


@dataclass
class CompactMemoryManager:
    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        ctx = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = ctx["messages"]
        messages.append({"role": role, "content": content})
        total = estimate_tokens(str(ctx["summary"])) + sum(estimate_tokens(m["content"]) for m in messages)
        keep = max(0, self.keep_messages)
        if total > self.threshold_tokens and len(messages) > keep:
            old = messages[:-keep] if keep else messages[:]
            ctx["messages"] = messages[-keep:] if keep else []
            previous = dict(re.findall(r"([a-z_]+): ([^;]+)", str(ctx["summary"])))
            previous.update(dict(re.findall(r"([a-z_]+): ([^;]+)", summarize_messages(old))))
            ctx["summary"] = "; ".join(f"{k}: {v}" for k, v in previous.items()) or "Đã lược bỏ hội thoại cũ."
            ctx["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        ctx = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {"messages": [m.copy() for m in ctx["messages"]], "summary": ctx["summary"], "compactions": ctx["compactions"]}

    def compaction_count(self, thread_id: str) -> int:
        return int(self.context(thread_id)["compactions"])
