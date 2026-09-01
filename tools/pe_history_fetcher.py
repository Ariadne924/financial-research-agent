"""Fetch and cache historical PE(TTM) facts from Eastmoney's valuation endpoint."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import requests

from config import settings

ENDPOINT = "https://datacenter-web.eastmoney.com/api/data/v1/get"
OUTPUT = settings.DATA_DIR / "market_pe_history.v1.json"


def fetch_pe_history(
    code: str = "002428",
    output: Path = OUTPUT,
    verify_tls: bool = True,
) -> dict:
    """Fetch all pages with bounded retries and replace the cache only after validation."""
    rows = []
    page = 1
    pages = 1
    session = requests.Session()
    while page <= pages:
        params = {
            "reportName": "RPT_VALUEANALYSIS_DET",
            "columns": "SECURITY_CODE,TRADE_DATE,CLOSE_PRICE,PE_TTM",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": page,
            "pageSize": 500,
            "sortTypes": -1,
            "sortColumns": "TRADE_DATE",
            "source": "WEB",
            "client": "WEB",
        }
        last_error = None
        for attempt in range(3):
            try:
                response = session.get(
                    ENDPOINT,
                    params=params,
                    timeout=15,
                    headers={"User-Agent": "FinancialResearchAgent/0.2 public-market-data"},
                    verify=verify_tls,
                )
                response.raise_for_status()
                body = response.json()
                result = body.get("result") or {}
                pages = int(result.get("pages") or 0)
                if pages < 1:
                    raise ValueError("估值接口返回空结果。")
                for item in result.get("data", []):
                    rows.append(
                        {
                            "date": item["TRADE_DATE"][:10],
                            "pe_ttm": item.get("PE_TTM"),
                            "close": item.get("CLOSE_PRICE"),
                        }
                    )
                break
            except (requests.RequestException, ValueError, KeyError) as exc:
                last_error = exc
                if attempt == 2:
                    raise RuntimeError(f"PE 历史第 {page} 页更新失败。") from last_error
                time.sleep(0.3 * (attempt + 1))
        page += 1
        if page <= pages:
            time.sleep(0.15)
    unique = {row["date"]: row for row in rows}
    ordered = sorted(unique.values(), key=lambda row: row["date"])
    if len(ordered) < 250:
        raise RuntimeError(f"历史 PE 仅返回 {len(ordered)} 条，拒绝覆盖现有缓存。")
    payload = {
        "schema_version": 1,
        "symbol": code,
        "source": "东方财富数据中心 RPT_VALUEANALYSIS_DET",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "transport_verified": verify_tls,
        "rows": ordered,
    }
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(output)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="更新历史 PE(TTM) 缓存")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="仅在本机证书链无法验证且接受公开行情传输风险时使用",
    )
    args = parser.parse_args()
    payload = fetch_pe_history(verify_tls=not args.insecure)
    print(f"历史 PE 更新完成：{len(payload['rows'])} 条。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
