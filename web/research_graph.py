"""Validated, evidence-backed investment transmission graph."""

import json
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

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
    keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphEdge:
    id: str
    source: str
    target: str
    label: str
    direction: str
    thesis: str
    mechanism: str
    monitoring: str
    affected_metrics: tuple[str, ...]
    confidence: str
    falsifier: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class GraphView:
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    evidence: Mapping[str, EvidenceRef]
    question: str | None = None
    matched_node_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResearchGraph:
    schema_version: int
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    evidence: Mapping[str, EvidenceRef]

    def claims(self) -> tuple[Claim, ...]:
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

    def query(self, question: str, *, max_nodes: int = 20) -> GraphView:
        """Return the bounded evidence subgraph connecting question terms.

        Node labels and declared keywords are matched deterministically. Shortest
        directed paths connect matched nodes; a single match returns its immediate
        relationships. The method never synthesizes a relationship.
        """
        if max_nodes < 2:
            raise ValueError("max_nodes must be at least 2")
        normalized = question.strip().casefold()
        matched = tuple(
            node.id
            for node in self.nodes
            if any(term and term.casefold() in normalized for term in (node.label, *node.keywords))
        )
        if not matched:
            company = next((node.id for node in self.nodes if node.kind == "company"), None)
            return self.focus(company)

        selected_edges: set[str] = set()
        selected_nodes: set[str] = set(matched)
        for start in matched:
            for end in matched:
                if start == end:
                    continue
                for edge in self._connecting_edges(start, end):
                    selected_edges.add(edge.id)
                    selected_nodes.update((edge.source, edge.target))

        if not selected_edges:
            for edge in self.edges:
                if edge.source in selected_nodes or edge.target in selected_nodes:
                    selected_edges.add(edge.id)
                    selected_nodes.update((edge.source, edge.target))

        ordered_nodes = tuple(node for node in self.nodes if node.id in selected_nodes)[:max_nodes]
        retained = {node.id for node in ordered_nodes}
        ordered_edges = tuple(
            edge
            for edge in self.edges
            if edge.id in selected_edges and edge.source in retained and edge.target in retained
        )
        evidence_ids = {item for edge in ordered_edges for item in edge.evidence_ids}
        evidence = {key: value for key, value in self.evidence.items() if key in evidence_ids}
        return GraphView(
            ordered_nodes,
            ordered_edges,
            evidence,
            question=question,
            matched_node_ids=matched,
        )

    def _connecting_edges(self, start: str, end: str) -> tuple[GraphEdge, ...]:
        """Return every edge that lies on a directed path from start to end."""
        outgoing: dict[str, list[GraphEdge]] = {}
        incoming: dict[str, list[GraphEdge]] = {}
        for edge in self.edges:
            outgoing.setdefault(edge.source, []).append(edge)
            incoming.setdefault(edge.target, []).append(edge)

        forward = {start}
        queue = deque([start])
        while queue:
            node_id = queue.popleft()
            for edge in outgoing.get(node_id, []):
                if edge.target not in forward:
                    forward.add(edge.target)
                    queue.append(edge.target)
        if end not in forward:
            return ()

        backward = {end}
        queue = deque([end])
        while queue:
            node_id = queue.popleft()
            for edge in incoming.get(node_id, []):
                if edge.source not in backward:
                    backward.add(edge.source)
                    queue.append(edge.source)
        return tuple(
            edge for edge in self.edges if edge.source in forward and edge.target in backward
        )


def _unique(items, kind: str) -> dict[str, dict]:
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
    schema_version = payload.get("schema_version")
    if schema_version not in {1, 2}:
        raise GraphContractError(f"不支持产业链 schema_version={schema_version}")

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
            publisher=value.get("publisher"),
            published_at=value.get("published_at"),
            evidence_label=value.get("evidence_label", "fact_source_reported"),
            confidence=value.get("confidence", "high"),
            interest_status=value.get("interest_status", "not_applicable"),
            interest_disclosure=value.get("interest_disclosure"),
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
            keywords=tuple(value.get("keywords", ())),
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
        if schema_version == 2:
            required = ("mechanism", "affected_metrics", "confidence", "falsifier")
            missing_fields = [field for field in required if not value.get(field)]
            if missing_fields:
                raise GraphContractError(f"传导边 {key} 缺少 v2 字段：{', '.join(missing_fields)}")
        edges.append(
            GraphEdge(
                id=key,
                source=source,
                target=target,
                label=value["label"],
                direction=direction,
                thesis=value["thesis"],
                mechanism=value.get("mechanism", value["thesis"]),
                monitoring=value["monitoring"],
                affected_metrics=tuple(value.get("affected_metrics", ())),
                confidence=value.get("confidence", "medium"),
                falsifier=value.get(
                    "falsifier",
                    "若监测指标未按预期变化，则该传导关系需要重新评估。",
                ),
                evidence_ids=evidence_ids,
            )
        )
    return ResearchGraph(
        schema_version=schema_version,
        nodes=nodes,
        edges=tuple(edges),
        evidence=evidence,
    )
