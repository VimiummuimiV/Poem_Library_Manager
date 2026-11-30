"""User settings: defaults come from config.json, changes are saved to the state folder."""
import json
from pathlib import Path

from core.state.json_state import JsonState

config = JsonState(
    "config.json", json.loads(Path(__file__).with_name("config.json").read_text(encoding="utf-8"))
)
