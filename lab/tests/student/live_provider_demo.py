"""Small, real-provider smoke run with synthetic data only.

Run from repository root after configuring .env:
    python lab/tests/student/live_provider_demo.py
"""

from __future__ import annotations

import sys
import tempfile
from dataclasses import replace
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


def main() -> None:
    config = load_config()
    if not config.live_mode:
        raise SystemExit("Live mode is disabled. Set LLM_PROVIDER and credentials; set LAB_FORCE_OFFLINE=0.")
    if config.model.provider == "custom" and config.model.base_url == "https://api.xah.io/v1" and not config.model.api_key:
        raise SystemExit("CKEY API key is missing. Fill CUSTOM_API_KEY in the local .env file.")

    print(f"Provider: {config.model.provider}; model: {config.model.model_name}")
    for name, agent_class in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
        for mode, force_offline in (("offline", True), ("live", False)):
            with tempfile.TemporaryDirectory() as folder:
                isolated = replace(config, state_dir=Path(folder))
                agent = agent_class(isolated, force_offline=force_offline)
                agent.reply("demo_user", "learn", "Mình tên là Lan Anh. Mình đang sống ở Huế.")
                result = agent.reply("demo_user", "fresh", "Mình tên gì và đang sống ở đâu?")
                print(f"{name} {mode}: response={result['response']!r}; mode={result['mode']}; "
                      f"prompt_estimate={result['prompt_tokens']}; "
                      f"provider_input_tokens={result.get('provider_input_tokens')}")


if __name__ == "__main__":
    main()
