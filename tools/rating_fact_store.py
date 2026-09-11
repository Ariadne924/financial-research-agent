"""DuckDB adapter for classified, evidence-backed rating facts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import duckdb

from agent.agent_protocol import EvidenceRef
from agent.rating_credibility import (
    AssumptionSourceRecord,
    BusinessInvolvementRecord,
    CoverageRecord,
    EntityRelationKind,
    EvidenceStatus,
    ForecastRecord,
    HoldingRecord,
    InstitutionEntity,
    RatingCredibilityQuery,
    RatingEvidenceBundle,
    RatingFactDataset,
    RatingRecord,
)

_PAYLOAD_INSERT = {
    "ratings": "INSERT INTO ratings VALUES (?, ?, ?, ?)",
    "business_involvements": "INSERT INTO business_involvements VALUES (?, ?, ?, ?)",
    "forecasts": "INSERT INTO forecasts VALUES (?, ?, ?, ?)",
    "assumptions": "INSERT INTO assumptions VALUES (?, ?, ?, ?)",
    "coverage": "INSERT INTO coverage VALUES (?, ?, ?, ?)",
}
_PAYLOAD_SELECT = {
    "ratings": (
        "SELECT payload_json FROM ratings WHERE list_contains(?, institution_id) "
        "AND ticker = ? ORDER BY sort_key DESC"
    ),
    "business_involvements": (
        "SELECT payload_json FROM business_involvements "
        "WHERE list_contains(?, institution_id) AND ticker = ? ORDER BY sort_key DESC"
    ),
    "forecasts": (
        "SELECT payload_json FROM forecasts WHERE list_contains(?, institution_id) "
        "AND ticker = ? ORDER BY sort_key DESC"
    ),
    "assumptions": (
        "SELECT payload_json FROM assumptions WHERE list_contains(?, institution_id) "
        "AND ticker = ? ORDER BY sort_key DESC"
    ),
    "coverage": (
        "SELECT payload_json FROM coverage WHERE list_contains(?, institution_id) "
        "AND ticker = ? ORDER BY sort_key DESC"
    ),
}


class RatingFactStore:
    """Persist and retrieve one versioned rating-fact dataset through a small interface."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(f"评级事实库不存在：{self.path}")

    @classmethod
    def build(cls, path: Path, dataset: RatingFactDataset) -> RatingFactStore:
        """Create or replace the classified tables in ``path`` transactionally."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = duckdb.connect(str(path))
        try:
            connection.execute("BEGIN TRANSACTION")
            connection.execute("DROP TABLE IF EXISTS metadata")
            connection.execute("DROP TABLE IF EXISTS entities")
            connection.execute("DROP TABLE IF EXISTS holdings")
            connection.execute("DROP TABLE IF EXISTS ratings")
            connection.execute("DROP TABLE IF EXISTS business_involvements")
            connection.execute("DROP TABLE IF EXISTS forecasts")
            connection.execute("DROP TABLE IF EXISTS assumptions")
            connection.execute("DROP TABLE IF EXISTS coverage")
            connection.execute("CREATE TABLE metadata (schema_version INTEGER NOT NULL)")
            connection.execute(
                """
                CREATE TABLE entities (
                    entity_id VARCHAR PRIMARY KEY,
                    canonical_name VARCHAR NOT NULL,
                    aliases_json VARCHAR NOT NULL,
                    parent_entity_id VARCHAR,
                    relation_to_parent VARCHAR
                )
                """
            )
            for table in (
                "ratings",
                "business_involvements",
                "forecasts",
                "assumptions",
                "coverage",
            ):
                connection.execute(
                    f"""
                    CREATE TABLE {table} (
                        institution_id VARCHAR NOT NULL,
                        ticker VARCHAR NOT NULL,
                        sort_key VARCHAR,
                        payload_json VARCHAR NOT NULL
                    )
                    """
                )
            connection.execute(
                """
                CREATE TABLE holdings (
                    holder_entity_id VARCHAR NOT NULL,
                    ticker VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    holding_ratio DECIMAL(38, 12),
                    as_of_date DATE NOT NULL,
                    evidence_json VARCHAR NOT NULL
                )
                """
            )
            connection.execute("INSERT INTO metadata VALUES (?)", [dataset.schema_version])
            entity_rows = [
                [
                    item.entity_id,
                    item.canonical_name,
                    json.dumps(item.aliases, ensure_ascii=False),
                    item.parent_entity_id,
                    item.relation_to_parent.value if item.relation_to_parent else None,
                ]
                for item in dataset.entities
            ]
            if entity_rows:
                connection.executemany(
                    "INSERT INTO entities VALUES (?, ?, ?, ?, ?)",
                    entity_rows,
                )
            typed_rows = {
                "ratings": [
                    [
                        item.institution_id,
                        item.ticker,
                        item.report_date.isoformat(),
                        item.model_dump_json(),
                    ]
                    for item in dataset.ratings
                ],
                "business_involvements": [
                    [
                        item.institution_entity_id,
                        item.ticker,
                        item.project_date.isoformat() if item.project_date else "",
                        item.model_dump_json(),
                    ]
                    for item in dataset.business_involvements
                ],
                "forecasts": [
                    [item.institution_id, item.ticker, item.fiscal_period, item.model_dump_json()]
                    for item in dataset.forecasts
                ],
                "assumptions": [
                    [item.institution_id, item.ticker, item.assumption_name, item.model_dump_json()]
                    for item in dataset.assumptions
                ],
                "coverage": [
                    [item.institution_id, item.ticker, item.dimension.value, item.model_dump_json()]
                    for item in dataset.coverage
                ],
            }
            for table, rows in typed_rows.items():
                if rows:
                    connection.executemany(
                        _PAYLOAD_INSERT[table],
                        rows,
                    )
            holding_rows = [
                [
                    item.holder_entity_id,
                    item.ticker,
                    item.status.value,
                    item.holding_ratio,
                    item.as_of_date,
                    item.evidence.model_dump_json(),
                ]
                for item in dataset.holdings
            ]
            if holding_rows:
                connection.executemany(
                    "INSERT INTO holdings VALUES (?, ?, ?, ?, ?, ?)",
                    holding_rows,
                )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()
        return cls(path)

    def collect(self, query: RatingCredibilityQuery) -> RatingEvidenceBundle:
        """Resolve one institution alias and return its own and affiliates' holdings."""
        connection = duckdb.connect(str(self.path), read_only=True)
        try:
            rows = connection.execute(
                "SELECT entity_id, canonical_name, aliases_json, parent_entity_id, "
                "relation_to_parent FROM entities ORDER BY entity_id"
            ).fetchall()
            entities = [
                InstitutionEntity(
                    entity_id=row[0],
                    canonical_name=row[1],
                    aliases=json.loads(row[2]),
                    parent_entity_id=row[3],
                    relation_to_parent=(EntityRelationKind(row[4]) if row[4] else None),
                )
                for row in rows
            ]
            institution = next(
                (
                    item
                    for item in entities
                    if query.institution_name
                    in {item.canonical_name, item.entity_id, *item.aliases}
                ),
                None,
            )
            if institution is None:
                unresolved_id = (
                    "unresolved-"
                    + hashlib.sha256(query.institution_name.encode("utf-8")).hexdigest()[:12]
                )
                return RatingEvidenceBundle(
                    institution=InstitutionEntity(
                        entity_id=unresolved_id,
                        canonical_name=query.institution_name,
                    ),
                    entity_resolution_status=EvidenceStatus.UNKNOWN,
                    related_entity_ids=[],
                )

            by_id = {item.entity_id: item for item in entities}
            root_entity = institution
            visited_parents = {root_entity.entity_id}
            while root_entity.parent_entity_id:
                if root_entity.parent_entity_id in visited_parents:
                    break
                parent = by_id.get(root_entity.parent_entity_id)
                if parent is None:
                    break
                root_entity = parent
                visited_parents.add(parent.entity_id)

            related = {root_entity.entity_id}
            changed = True
            while changed:
                changed = False
                for item in entities:
                    if item.parent_entity_id in related and item.entity_id not in related:
                        related.add(item.entity_id)
                        changed = True
            ordered_related = [item.entity_id for item in entities if item.entity_id in related]
            holding_rows = connection.execute(
                "SELECT holder_entity_id, ticker, status, holding_ratio, as_of_date, "
                "evidence_json FROM holdings WHERE list_contains(?, holder_entity_id) "
                "AND ticker = ? ORDER BY as_of_date DESC, holder_entity_id",
                [ordered_related, query.ticker],
            ).fetchall()
            holdings = [
                HoldingRecord(
                    holder_entity_id=row[0],
                    ticker=row[1],
                    status=EvidenceStatus(row[2]),
                    holding_ratio=row[3],
                    as_of_date=row[4],
                    evidence=EvidenceRef.model_validate_json(row[5]),
                )
                for row in holding_rows
                if query.as_of_date is None or row[4] <= query.as_of_date
            ]
            ratings = self._load_payloads(
                connection,
                "ratings",
                RatingRecord,
                ordered_related,
                query.ticker,
            )
            business = self._load_payloads(
                connection,
                "business_involvements",
                BusinessInvolvementRecord,
                ordered_related,
                query.ticker,
            )
            forecasts = self._load_payloads(
                connection,
                "forecasts",
                ForecastRecord,
                ordered_related,
                query.ticker,
            )
            assumptions = self._load_payloads(
                connection,
                "assumptions",
                AssumptionSourceRecord,
                ordered_related,
                query.ticker,
            )
            coverage = self._load_payloads(
                connection,
                "coverage",
                CoverageRecord,
                ordered_related,
                query.ticker,
            )
            return RatingEvidenceBundle(
                institution=institution,
                entity_resolution_status=EvidenceStatus.PRESENT,
                related_entity_ids=ordered_related,
                ratings=ratings,
                holdings=holdings,
                business_involvements=business,
                forecasts=forecasts,
                assumptions=assumptions,
                coverage=coverage,
            )
        finally:
            connection.close()

    def infer_query(
        self,
        question: str,
        *,
        institution_name: str | None = None,
        ticker: str | None = None,
    ) -> RatingCredibilityQuery:
        """Resolve explicit fields or infer known aliases and ticker from a question."""
        if institution_name is None:
            connection = duckdb.connect(str(self.path), read_only=True)
            try:
                rows = connection.execute(
                    "SELECT canonical_name, aliases_json FROM entities"
                ).fetchall()
            finally:
                connection.close()
            candidates = [
                name
                for canonical, aliases_json in rows
                for name in [canonical, *json.loads(aliases_json)]
                if name
            ]
            institution_name = next(
                (name for name in sorted(candidates, key=len, reverse=True) if name in question),
                question,
            )
        if ticker is None:
            match = re.search(r"(?<!\d)(\d{6})(?:\.SZ)?(?!\d)", question, re.I)
            if match:
                ticker = f"{match.group(1)}.SZ"
            elif "云南锗业" in question:
                ticker = "002428.SZ"
            else:
                ticker = "unknown"
        return RatingCredibilityQuery(
            institution_name=institution_name,
            ticker=ticker,
        )

    @staticmethod
    def _load_payloads(connection, table, model, institution_ids, ticker):
        rows = connection.execute(
            _PAYLOAD_SELECT[table],
            [institution_ids, ticker],
        ).fetchall()
        return [model.model_validate_json(row[0]) for row in rows]


__all__ = ["RatingFactStore"]


def main() -> None:
    """Build a DuckDB fact store from one versioned classified JSON dataset."""
    parser = argparse.ArgumentParser(description="Build the rating-credibility fact store")
    parser.add_argument("--source", type=Path, default=Path("data/rating_facts.v1.json"))
    parser.add_argument("--output", type=Path, default=Path("data/rating_facts.v1.duckdb"))
    arguments = parser.parse_args()
    dataset = RatingFactDataset.model_validate_json(arguments.source.read_text(encoding="utf-8"))
    RatingFactStore.build(arguments.output, dataset)
    print(
        f"[评级事实库] entities={len(dataset.entities)} ratings={len(dataset.ratings)} "
        f"holdings={len(dataset.holdings)} coverage={len(dataset.coverage)}"
    )
    print(f"[输出] {arguments.output.resolve()}")


if __name__ == "__main__":
    main()
