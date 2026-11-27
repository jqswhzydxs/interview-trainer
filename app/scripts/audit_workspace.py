"""Record and check the protected source baseline."""

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parents[1]
MANIFEST = ROOT / "docs/protected-inputs.json"
DEMO_FILES = [
    "面试随机刷题.html",
    "page.template.html",
    "app.js",
    "review_ui.js",
    "review_model.js",
    "build_bank.py",
    "frequency_rules.py",
    "test_bank.py",
    "test_review_model.cjs",
    "verify_browser.cjs",
    "verify_review_browser.cjs",
    "使用说明.txt",
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if "--protect" in sys.argv:
    if MANIFEST.exists():
        raise SystemExit(
            "Existing protected manifest is immutable; run --check instead"
        )
    paths = [ROOT.parent / name for name in DEMO_FILES]
    for folder, directories, names in os.walk(REPOSITORY):
        directories[:] = [
            d
            for d in directories
            if d not in (".git", ".venv", "node_modules", ".npm-cache")
            and Path(folder) / d != ROOT
        ]
        paths.extend(Path(folder) / name for name in names if name.endswith(".md"))
    hashes = {str(p.relative_to(REPOSITORY)): sha(p) for p in sorted(set(paths))}
    MANIFEST.write_text(
        json.dumps(hashes, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("PROTECTED_INPUTS", len(hashes))
if "--check" in sys.argv:
    expected = json.loads(MANIFEST.read_text(encoding="utf-8"))
    changed = [
        name
        for name, value in expected.items()
        if not (REPOSITORY / name).exists() or sha(REPOSITORY / name) != value
    ]
    if changed:
        raise SystemExit("Protected inputs changed: " + str(changed))
    print("PROTECTED_INPUTS_UNCHANGED", len(expected))
