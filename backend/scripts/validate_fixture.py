"""Smoke-test the synthetic fixture: orphan refs, label/tenant integrity, ID uniqueness.

Run as: python -m scripts.validate_fixture [--fixtures DIR]
Exits non-zero if any invariant fails — suitable for CI.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from schema.osint import EDGE_TYPES, TENANTS, VERTEX_LABELS

DEFAULT_DIR = Path(__file__).parent / "fixtures"


def load_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)

    vertices = load_jsonl(args.fixtures / "vertices.jsonl")
    edges = load_jsonl(args.fixtures / "edges.jsonl")

    failures: list[str] = []
    by_id: dict[str, dict] = {}
    for v in vertices:
        if v["id"] in by_id:
            failures.append(f"duplicate vertex id: {v['id']}")
        by_id[v["id"]] = v
        if v["label"] not in VERTEX_LABELS:
            failures.append(f"unknown vertex label: {v['label']} (id={v['id']})")
        if v["tenantId"] not in TENANTS:
            failures.append(f"unknown tenant: {v['tenantId']} (id={v['id']})")

    edge_seen: set[tuple[str, str, str]] = set()
    for e in edges:
        spec = EDGE_TYPES.get(e["label"])
        if spec is None:
            failures.append(f"unknown edge label: {e['label']}")
            continue
        src = by_id.get(e["fromId"])
        tgt = by_id.get(e["toId"])
        if src is None:
            failures.append(f"orphan fromId: {e['fromId']} (edge {e['label']})")
            continue
        if tgt is None:
            failures.append(f"orphan toId: {e['toId']} (edge {e['label']})")
            continue
        if src["tenantId"] != e["tenantId"] or tgt["tenantId"] != e["tenantId"]:
            failures.append(
                f"tenant mismatch on {e['label']} {e['fromId']}->{e['toId']}: "
                f"edge={e['tenantId']} src={src['tenantId']} tgt={tgt['tenantId']}"
            )
        pair = (src["label"], tgt["label"])
        if pair not in spec.valid_pairs:
            failures.append(
                f"invalid endpoint pair for {e['label']}: {pair} "
                f"(allowed: {spec.valid_pairs})"
            )
        key = (e["label"], e["fromId"], e["toId"])
        if key in edge_seen:
            failures.append(f"duplicate edge: {key}")
        edge_seen.add(key)

    print(f"vertices: {len(vertices)} | edges: {len(edges)}")
    print("by_label:", dict(Counter(v["label"] for v in vertices)))
    print("by_tenant (vertices):", dict(Counter(v["tenantId"] for v in vertices)))
    print("by_tenant (edges):", dict(Counter(e["tenantId"] for e in edges)))
    if failures:
        print(f"\nFAIL: {len(failures)} invariant violation(s):", file=sys.stderr)
        for msg in failures[:20]:
            print(f"  - {msg}", file=sys.stderr)
        if len(failures) > 20:
            print(f"  ... and {len(failures) - 20} more", file=sys.stderr)
        return 1
    print("OK: all invariants satisfied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
