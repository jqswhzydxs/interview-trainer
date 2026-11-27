"""Reuse the verified parser without invoking its HTML/report-writing build entrypoint."""

import importlib.util
import sys

from backend.config import ROOT
from backend.sync.config import SyncSettings

DEMO = ROOT.parent
spec = importlib.util.spec_from_file_location(
    "frequency_rules", DEMO / "frequency_rules.py"
)
frequency = importlib.util.module_from_spec(spec)
sys.modules["frequency_rules"] = frequency
spec.loader.exec_module(frequency)
spec = importlib.util.spec_from_file_location(
    "legacy_bank_parser", DEMO / "build_bank.py"
)
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)

# Bootstrap and subsequent sync use the same explicit source configuration.
# The legacy parser's original resume name may have been renamed or removed.
settings = SyncSettings.default()
parser.BASE = settings.notes_root
for entry in settings.entries():
    if entry["role"] == "resume":
        parser.RESUME = settings.safe_path(entry["path"])
        for alias in entry.get("aliases", []):
            parser.SOURCE_ALIASES[alias] = entry["path"]
    elif entry["role"] == "resume_index":
        parser.INDEX = settings.safe_path(entry["path"])
