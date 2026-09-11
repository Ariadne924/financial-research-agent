"""Validated shareholder time series and transparent pledge-risk semantics."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from web.evidence import Claim, EvidenceRef


class ShareholderContractError(RuntimeError):
    pass


@dataclass(frozen=True)
class Holder:
    name: str
    shares: int
    pct: float
    category: str
    basis: str
    pledged_shares: int = 0


@dataclass(frozen=True)
class ShareholderSnapshot:
    period: str
    as_of: str
    source_path: str
    source_pages: tuple[int, ...]
    holders: tuple[Holder, ...]
    share_capital: int


@dataclass(frozen=True)
class HolderChange:
    name: str
    status: str
    starting_shares: int | None
    ending_shares: int | None
    share_change: int | None
    pct_point_change: float | None


def normalize_holder_name(name: str) -> str:
    return re.sub(r"\s+", "", name).replace("（", "(").replace("）", ")").upper()


def classify_holder(holder: Holder) -> str:
    return holder.category


def load_shareholder_series(path: Path) -> tuple[ShareholderSnapshot, ...]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ShareholderContractError("不支持的股东数据版本。")
    capital = int(payload["share_capital"])
    snapshots = []
    for raw in payload["snapshots"]:
        holders = tuple(Holder(**item) for item in raw["holders"])
        if len({normalize_holder_name(item.name) for item in holders}) != len(holders):
            raise ShareholderContractError(f"{raw['period']} 存在重复股东。")
        snapshots.append(
            ShareholderSnapshot(
                raw["period"],
                raw["as_of"],
                raw["source"]["path"],
                tuple(raw["source"]["pages"]),
                holders,
                capital,
            )
        )
    return tuple(snapshots)


def diff_snapshots(
    previous: ShareholderSnapshot, current: ShareholderSnapshot
) -> tuple[HolderChange, ...]:
    before = {normalize_holder_name(item.name): item for item in previous.holders}
    after = {normalize_holder_name(item.name): item for item in current.holders}
    changes = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old and new:
            delta = new.shares - old.shares
            status = "unchanged" if delta == 0 else ("increased" if delta > 0 else "decreased")
            changes.append(
                HolderChange(
                    new.name, status, old.shares, new.shares, delta, round(new.pct - old.pct, 2)
                )
            )
        elif new:
            changes.append(HolderChange(new.name, "new_to_top_ten", None, new.shares, None, None))
        else:
            changes.append(
                HolderChange(old.name, "out_of_top_ten_unknown", old.shares, None, None, None)
            )
    return tuple(changes)


def snapshot_metrics(snapshot: ShareholderSnapshot) -> dict:
    state = [item for item in snapshot.holders if item.category == "state_owned"]
    northbound = [item for item in snapshot.holders if item.category == "northbound_proxy"]
    return {
        "state_owned_verified_lower_bound_pct": round(sum(item.pct for item in state), 2),
        "state_controlled": False,
        "northbound_proxy_pct": round(sum(item.pct for item in northbound), 2),
        "northbound_proxy_shares": sum(item.shares for item in northbound),
        "northbound_note": "香港中央结算有限公司是名义持有人/陆股通汇总代理，不等同于单一投资者。",
    }


def pledge_exposure(snapshot: ShareholderSnapshot) -> dict:
    controller = next(item for item in snapshot.holders if item.category == "controlling_private")
    group = [
        item
        for item in snapshot.holders
        if item.category in {"controlling_private", "concert_private"}
    ]
    group_pledged = sum(item.pledged_shares for item in group)
    controller_pct = controller.pledged_shares / controller.shares * 100
    total_pct = group_pledged / snapshot.share_capital * 100
    level = (
        "high"
        if controller_pct >= 50 or total_pct >= 10
        else ("medium" if controller_pct >= 30 or total_pct >= 5 else "low")
    )
    return {
        "controlling_holder_pledged_shares": controller.pledged_shares,
        "controlling_holder_pledged_pct": round(controller_pct, 1),
        "controlling_group_pledged_pct_total_capital": round(total_pct, 2),
        "risk_level": level,
        "probability": "not_estimated",
        "explanation": "仅评估质押压力暴露；报告未披露质押价格或平仓线，不能估算爆仓概率。",
    }


def snapshot_evidence(snapshot: ShareholderSnapshot) -> EvidenceRef:
    return EvidenceRef(
        f"shareholders_{snapshot.period}",
        snapshot.source_path,
        page=snapshot.source_pages[0],
        title=f"{snapshot.period} 股东与质押披露",
    )


def shareholder_claims(snapshot: ShareholderSnapshot) -> tuple[Claim, ...]:
    metrics, pledge = snapshot_metrics(snapshot), pledge_exposure(snapshot)
    evidence_id = f"shareholders_{snapshot.period}"
    return (
        Claim(
            f"state_lower_bound_{snapshot.period}",
            f"报告前十大股东中可验证国有持股下限为 {metrics['state_owned_verified_lower_bound_pct']:.2f}%，公司为自然人控制。",
            "fact",
            (evidence_id,),
        ),
        Claim(
            f"pledge_pressure_{snapshot.period}",
            f"控股股东质押率为 {pledge['controlling_holder_pledged_pct']:.1f}%，风险等级仅表示压力暴露，不表示爆仓概率。",
            "inference",
            (evidence_id,),
            monitoring="新增/解除质押、补充担保、质押权人公告",
        ),
    )
