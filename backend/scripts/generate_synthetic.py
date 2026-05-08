"""Deterministic OSINT synthetic-graph generator.

Emits two JSONL fixtures used downstream by:
  - scripts/load_to_gremlin.py        (writes to Cosmos)
  - scripts/seed_search_indexes.py    (populates AI Search node-index)
  - eval/run.py                       (golden Q&A grounded in the fixture)

The generator is intentionally infra-free: it only writes local files. Run it
before any Azure resources exist to validate the schema design end-to-end.

CLI:
    python -m scripts.generate_synthetic                   # default: 500/2000
    python -m scripts.generate_synthetic --seed 7
    python -m scripts.generate_synthetic --out backend/scripts/fixtures
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

from schema.osint import (
    EDGE_TYPES,
    TENANT_WEIGHTS,
    TENANTS,
    VERTEX_LABELS,
)

DEFAULT_OUT = Path(__file__).parent / "fixtures"

VERTEX_DISTRIBUTION: dict[str, int] = {
    "Person": 200,
    "Organization": 80,
    "Event": 60,
    "Location": 80,
    "Document": 80,
}

EDGE_DISTRIBUTION: dict[str, int] = {
    "MEMBER_OF": 250,
    "COMMUNICATED_WITH": 350,
    "LOCATED_IN": 300,
    "MENTIONS": 500,
    "ATTENDED": 200,
    "AFFILIATED_WITH": 80,
    "OCCURRED_AT": 60,
    "AUTHORED": 260,
}


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    s = _SLUG_RE.sub("-", text.lower()).strip("-")
    return s or "x"


def pick_tenant(rng: random.Random) -> str:
    return rng.choices(TENANTS, weights=TENANT_WEIGHTS, k=1)[0]


def make_id(label: str, name: str, idx: int) -> str:
    return f"{label.lower()}-{slugify(name)[:32]}-{idx:04d}"


def gen_person(faker: Faker, rng: random.Random, idx: int) -> dict:
    name = faker.name()
    aliases = [faker.name()] if rng.random() < 0.25 else []
    return {
        "label": "Person",
        "id": make_id("Person", name, idx),
        "tenantId": pick_tenant(rng),
        "name": name,
        "aliases": aliases,
        "country": faker.country_code(),
        "role": rng.choice(
            [
                "journalist",
                "analyst",
                "executive",
                "researcher",
                "diplomat",
                "engineer",
                "operator",
                "lobbyist",
                "consultant",
            ]
        ),
        "dob": faker.date_of_birth(minimum_age=22, maximum_age=78).isoformat(),
        "riskScore": round(rng.random(), 3),
        "lat": float(faker.latitude()),
        "lng": float(faker.longitude()),
    }


def gen_organization(faker: Faker, rng: random.Random, idx: int) -> dict:
    name = faker.company()
    aliases = [faker.company()] if rng.random() < 0.2 else []
    return {
        "label": "Organization",
        "id": make_id("Organization", name, idx),
        "tenantId": pick_tenant(rng),
        "name": name,
        "aliases": aliases,
        "orgType": rng.choices(
            ["gov", "corp", "ngo", "criminal"], weights=[15, 55, 25, 5], k=1
        )[0],
        "country": faker.country_code(),
        "founded": rng.randint(1900, 2024),
        "riskScore": round(rng.random(), 3),
    }


def gen_event(faker: Faker, rng: random.Random, idx: int) -> dict:
    etype = rng.choices(
        ["meeting", "incident", "transaction", "publication"],
        weights=[40, 25, 20, 15],
        k=1,
    )[0]
    name_seed = {
        "meeting": ("summit", "roundtable", "conference", "session"),
        "incident": ("breach", "raid", "outage", "leak"),
        "transaction": ("transfer", "acquisition", "settlement", "grant"),
        "publication": ("release", "broadcast", "exposé", "report"),
    }[etype]
    name = f"{rng.choice(name_seed).capitalize()} {faker.city()}"
    return {
        "label": "Event",
        "id": make_id("Event", name, idx),
        "tenantId": pick_tenant(rng),
        "name": name,
        "eventType": etype,
        "date": faker.date_between(start_date="-3y", end_date="today").isoformat(),
        "country": faker.country_code(),
        "lat": float(faker.latitude()),
        "lng": float(faker.longitude()),
        "severity": rng.randint(1, 5),
    }


def gen_location(faker: Faker, rng: random.Random, idx: int) -> dict:
    ltype = rng.choices(["city", "facility", "region"], weights=[60, 25, 15], k=1)[0]
    name = {
        "city": faker.city(),
        "facility": f"{faker.last_name()} Facility",
        "region": f"{faker.country()} Region",
    }[ltype]
    return {
        "label": "Location",
        "id": make_id("Location", name, idx),
        "tenantId": pick_tenant(rng),
        "name": name,
        "country": faker.country_code(),
        "region": faker.state(),
        "lat": float(faker.latitude()),
        "lng": float(faker.longitude()),
        "locationType": ltype,
    }


def gen_document(faker: Faker, rng: random.Random, idx: int) -> dict:
    dtype = rng.choices(
        ["article", "report", "leak", "cable"], weights=[45, 30, 15, 10], k=1
    )[0]
    title = faker.sentence(nb_words=6).rstrip(".")
    return {
        "label": "Document",
        "id": make_id("Document", title, idx),
        "tenantId": pick_tenant(rng),
        "title": title,
        "docType": dtype,
        "publishedAt": faker.date_between(
            start_date="-3y", end_date="today"
        ).isoformat(),
        "sourceUrl": faker.url(),
        "sentiment": round(rng.uniform(-1.0, 1.0), 3),
    }


GENERATORS = {
    "Person": gen_person,
    "Organization": gen_organization,
    "Event": gen_event,
    "Location": gen_location,
    "Document": gen_document,
}


def generate_vertices(faker: Faker, rng: random.Random) -> list[dict]:
    vertices: list[dict] = []
    for label, count in VERTEX_DISTRIBUTION.items():
        gen = GENERATORS[label]
        for i in range(count):
            vertices.append(gen(faker, rng, i))
    return vertices


def index_by_tenant_label(vertices: list[dict]) -> dict[tuple[str, str], list[dict]]:
    idx: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for v in vertices:
        idx[(v["tenantId"], v["label"])].append(v)
    return idx


def gen_edge_props(edge_label: str, faker: Faker, rng: random.Random) -> dict:
    spec = EDGE_TYPES[edge_label]
    if not spec.properties:
        return {}
    props: dict = {}
    if "since" in spec.properties:
        props["since"] = faker.date_between(
            start_date="-10y", end_date="today"
        ).isoformat()
    if "role" in spec.properties:
        props["role"] = rng.choice(
            ["chair", "member", "advisor", "observer", "lead", "contributor"]
        )
    if "nature" in spec.properties:
        props["nature"] = rng.choice(
            ["partnership", "ownership", "alliance", "funding"]
        )
    if "confirmed" in spec.properties:
        props["confirmed"] = rng.random() < 0.7
    if "salience" in spec.properties:
        props["salience"] = round(rng.random(), 3)
    if "date" in spec.properties:
        props["date"] = faker.date_between(
            start_date="-3y", end_date="today"
        ).isoformat()
    if "firstSeen" in spec.properties:
        props["firstSeen"] = faker.date_between(
            start_date="-2y", end_date="-1d"
        ).isoformat()
    if "channel" in spec.properties:
        props["channel"] = rng.choice(["email", "phone", "meeting", "message"])
    if "count" in spec.properties:
        props["count"] = rng.randint(1, 50)
    return props


def generate_edges(
    vertices: list[dict],
    faker: Faker,
    rng: random.Random,
) -> list[dict]:
    """Generate edges respecting valid_pairs and tenant scope.

    Tenant scope: edges must connect two vertices in the same tenant — this is
    what makes tenant-pinned Gremlin traversals meaningful and matches the
    partition-key isolation we'll enforce in Cosmos.
    """
    by_tl = index_by_tenant_label(vertices)
    edges: list[dict] = []
    seen: set[tuple[str, str, str]] = set()  # (label, fromId, toId)
    for edge_label, target_count in EDGE_DISTRIBUTION.items():
        spec = EDGE_TYPES[edge_label]
        produced = 0
        attempts = 0
        max_attempts = target_count * 12
        while produced < target_count and attempts < max_attempts:
            attempts += 1
            tenant = rng.choices(TENANTS, weights=TENANT_WEIGHTS, k=1)[0]
            src_label, tgt_label = rng.choice(spec.valid_pairs)
            src_pool = by_tl.get((tenant, src_label), [])
            tgt_pool = by_tl.get((tenant, tgt_label), [])
            if not src_pool or not tgt_pool:
                continue
            src = rng.choice(src_pool)
            tgt = rng.choice(tgt_pool)
            if src["id"] == tgt["id"]:
                continue
            key = (edge_label, src["id"], tgt["id"])
            if key in seen:
                continue
            seen.add(key)
            edges.append(
                {
                    "label": edge_label,
                    "fromId": src["id"],
                    "toId": tgt["id"],
                    "tenantId": tenant,
                    "properties": gen_edge_props(edge_label, faker, rng),
                }
            )
            produced += 1
    return edges


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def summarize(vertices: list[dict], edges: list[dict]) -> dict:
    label_counts = Counter(v["label"] for v in vertices)
    tenant_counts = Counter(v["tenantId"] for v in vertices)
    edge_counts = Counter(e["label"] for e in edges)
    edge_tenant_counts = Counter(e["tenantId"] for e in edges)
    return {
        "vertices": {
            "total": len(vertices),
            "by_label": dict(label_counts),
            "by_tenant": dict(tenant_counts),
        },
        "edges": {
            "total": len(edges),
            "by_label": dict(edge_counts),
            "by_tenant": dict(edge_tenant_counts),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="Output directory for vertices.jsonl / edges.jsonl / summary.json",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing fixture files before regenerating.",
    )
    args = parser.parse_args(argv)

    rng = random.Random(args.seed)
    faker = Faker()
    faker.seed_instance(args.seed)
    Faker.seed(args.seed)

    if args.reset and args.out.exists():
        for f in args.out.glob("*.jsonl"):
            f.unlink()
        summary_path = args.out / "summary.json"
        if summary_path.exists():
            summary_path.unlink()

    vertices = generate_vertices(faker, rng)
    edges = generate_edges(vertices, faker, rng)

    write_jsonl(args.out / "vertices.jsonl", vertices)
    write_jsonl(args.out / "edges.jsonl", edges)

    summary = summarize(vertices, edges)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True)
    )

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
