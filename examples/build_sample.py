"""Regenerate the fictional, public three-question snapshot."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("sample_parser", ROOT / "build_bank.py")
parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parser)
parser.BASE = ROOT / "examples/notes"
document = parser.Document("示例题库.md")
questions = []
for line, module in [(2, "db"), (6, "arch"), (10, "llm")]:
    title = parser.plain(document.lines[line])
    questions.append(dict(id=parser.qid(title), q=title, c=module, f="high", topics=["K01"], sources=[document.extract(line, [2, 6, 10])], resume=True, primary=0))
snapshot = dict(version=3, questions=questions, topics=[dict(id="K01", ids=[q["id"] for q in questions])], categories=["软件基础"], modules=parser.MODS, report=dict(allQuestions=3, synthetic=True))
(ROOT / "examples/bank.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("Generated fictional sample: 3 questions")
