"""巡检模板（指标/命令/日志/接口）与 AI 联判语义。"""

from __future__ import annotations

from typing import Any

TEMPLATE = {
    "id": "integrations-daily",
    "name": "外部系统日常巡检",
    "items": ("metric:cpu", "command:df", "log:error", "api:health"),
    "cron": "0 2 * * *",
    "ai_judge": True,
}


def judge(intent: str) -> dict[str, Any]:
    lowered = (intent or "").lower()
    abnormal = "abnormal" in lowered or "告警" in intent
    return {
        "text": "巡检联判：发现异常项" if abnormal else "巡检联判：全部正常",
        "severity": "high" if abnormal else "info",
        "category": "inspection",
        "reasoning": [TEMPLATE["id"], f"异常标记={abnormal}"],
        "confidence": 0.82 if abnormal else 0.91,
        "citations": ["okf:/inspection-runbook.md"],
        "result": {"cpu": "abnormal" if abnormal else "ok", "healthy": not abnormal},
    }
