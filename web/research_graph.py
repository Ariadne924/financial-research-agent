# -*- coding: utf-8 -*-
"""Validated, evidence-backed investment transmission graph."""
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, Mapping, Tuple

from web.evidence import Claim, EvidenceRef


class GraphContractError(RuntimeError):
    """The graph payload cannot support a trustworthy presentation."""


@dataclass(frozen=True)
class GraphNode:
    id: str
    label: str
    kind: str
    x: float
    y: float
    description: str = ""


@dataclass(frozen=True)
class GraphEdge:
    id: str
    source: str
    target: str
    label: str
    direction: str
    thesis: str
    monitoring: str
    evidence_ids: Tuple[str, ...]


@dataclass(frozen=True)
class GraphView:
    nodes: Tuple[GraphNode, ...]
    edges: Tuple[GraphEdge, ...]
    evidence: Mapping[str, EvidenceRef]


@dataclass(frozen=True)
class ResearchGraph:
    nodes: Tuple[GraphNode, ...]
    edges: Tuple[GraphEdge, ...]
    evidence: Mapping[str, EvidenceRef]

    def claims(self) -> Tuple[Claim, ...]:
        """Expose graph theses through the shared, evidence-addressable claim seam."""
        return tuple(
            Claim(
                id=edge.id,
                text=edge.thesis,
                kind="inference",
                evidence_ids=edge.evidence_ids,
                monitoring=edge.monitoring,
                direction=edge.direction,
            )
            for edge in self.edges
        )

    def focus(self, node_id: str | None = None) -> GraphView:
        if not node_id:
            return GraphView(self.nodes, self.edges, self.evidence)
        if node_id not in {node.id for node in self.nodes}:
            raise GraphContractError(f"未知图谱节点：{node_id}")
        edges = tuple(
            edge for edge in self.edges if edge.source == node_id or edge.target == node_id
        )
        node_ids = {node_id}
        for edge in edges:
            node_ids.update((edge.source, edge.target))
        nodes = tuple(node for node in self.nodes if node.id in node_ids)
        evidence_ids = {item for edge in edges for item in edge.evidence_ids}
        evidence = {key: value for key, value in self.evidence.items() if key in evidence_ids}
        return GraphView(nodes, edges, evidence)


def _unique(items, kind: str) -> Dict[str, dict]:
    mapped = {}
    for item in items:
        item_id = item.get("id")
        if not item_id or item_id in mapped:
            raise GraphContractError(f"{kind} ID 缺失或重复：{item_id}")
        mapped[item_id] = item
    return mapped


def load_research_graph(path: Path) -> ResearchGraph:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GraphContractError("产业链数据无法读取，请检查 research_graph.v1.json。") from exc
    if payload.get("schema_version") != 1:
        raise GraphContractError(f"不支持产业链 schema_version={payload.get('schema_version')}")

    raw_evidence = _unique(payload.get("evidence", []), "证据")
    raw_nodes = _unique(payload.get("nodes", []), "节点")
    raw_edges = _unique(payload.get("edges", []), "传导边")
    evidence = {
        key: EvidenceRef(
            id=key,
            path=value["path"],
            page=value.get("page"),
            locator=value.get("locator"),
            title=value.get("title"),
            reliability=value.get("reliability", "primary"),
        )
        for key, value in raw_evidence.items()
    }
    nodes = tuple(
        GraphNode(
            id=key,
            label=value["label"],
            kind=value["kind"],
            x=float(value["x"]),
            y=float(value["y"]),
            description=value.get("description", ""),
        )
        for key, value in raw_nodes.items()
    )
    valid_directions = {"positive", "negative", "mixed"}
    edges = []
    for key, value in raw_edges.items():
        source, target = value.get("source"), value.get("target")
        if source not in raw_nodes or target not in raw_nodes:
            raise GraphContractError(f"传导边 {key} 引用了不存在的节点。")
        direction = value.get("direction")
        if direction not in valid_directions:
            raise GraphContractError(f"传导边 {key} 的方向无效：{direction}")
        evidence_ids = tuple(value.get("evidence_ids", ()))
        if not evidence_ids:
            raise GraphContractError(f"传导边 {key} 缺少证据。")
        missing = [item for item in evidence_ids if item not in evidence]
        if missing:
            raise GraphContractError(f"传导边 {key} 引用了不存在的证据：{', '.join(missing)}")
        if not value.get("monitoring"):
            raise GraphContractError(f"传导边 {key} 缺少监测指标。")
        edges.append(
            GraphEdge(
                id=key,
                source=source,
                target=target,
                label=value["label"],
                direction=direction,
                thesis=value["thesis"],
                monitoring=value["monitoring"],
                evidence_ids=evidence_ids,
            )
        )
    return ResearchGraph(nodes, tuple(edges), evidence)
