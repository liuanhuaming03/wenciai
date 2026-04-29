from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "tianzhi"
    / "scripts"
    / "fetch_tianzhi_daily_top.py"
)

spec = importlib.util.spec_from_file_location("fetch_tianzhi_daily_top", SCRIPT_PATH)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules["fetch_tianzhi_daily_top"] = module
spec.loader.exec_module(module)


class DummyResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"code": 0, "rows": []}


class DummySession:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(
            {
                "url": url,
                "params": params or {},
                "headers": headers or {},
                "timeout": timeout,
            }
        )
        return DummyResponse()


def test_list_one_day_requests_top20_page_size():
    session = DummySession()

    module.list_one_day(session, day_text="2026-04-28", distributor="changdu")

    assert len(session.calls) == 1
    params = session.calls[0]["params"]
    assert params["startDate"] == "2026-04-28"
    assert params["distributor"] == "changdu"
    assert params["pageNum"] == 1
    assert params["pageSize"] == 20
