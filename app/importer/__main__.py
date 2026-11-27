import json
from datetime import datetime, timezone

from backend.catalog.models import BankVersion
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.learning.models import AppSetting
from importer.build import publish

try:
    with writing(make_engine()) as session:
        current = session.get(AppSetting, "bank")
        # Subsequent content changes must go through staged sync, never the legacy
        # HTML snapshot. Restarting the app cannot replace a manually synced bank.
        report = (
            dict(session.get(BankVersion, current.value["version"]).report, reused=True)
            if current
            else publish(session)
        )
except Exception as error:
    failure = dict(
        status="failed",
        created_at=datetime.now(timezone.utc).isoformat(),
        error=str(error),
        message="题库未发布；上次成功版本和学习记录保留",
    )
    path = ROOT / "data/import-failure.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(failure, ensure_ascii=False, indent=2), encoding="utf-8")
    print("导入失败，详情见：", path)
    raise
path = ROOT / "data/import-report.json"
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(
    json.dumps(
        {k: v for k, v in report.items() if k not in ("anomalies", "diff")},
        ensure_ascii=False,
        indent=2,
    )
)
print("完整导入报告：", path)
