"""OSINT entity-intelligence schema — single source of truth.

Consumed by:
  - scripts/generate_synthetic.py     (data shape + edge constraints)
  - scripts/load_to_gremlin.py        (vertex/edge labels for Cosmos writes)
  - scripts/seed_search_indexes.py    (schema-descriptions docs)
  - agent/query_gen.py                (few-shot Gremlin exemplars; consumed in WS-C)

Cosmos Gremlin constraints baked in here:
  - One label per vertex (no multi-labelling)
  - Every vertex carries id + tenantId; tenantId is the partition key
  - All read traversals are tenant-pinned via .has('tenantId', ...)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PartitionKey = Literal["tenantId"]

TENANTS: tuple[str, ...] = ("tenant-alpha", "tenant-bravo", "tenant-charlie")
TENANT_WEIGHTS: tuple[int, ...] = (70, 20, 10)


@dataclass(frozen=True)
class VertexSpec:
    label: str
    description: str
    properties: dict[str, str]
    examples: tuple[str, ...] = ()


@dataclass(frozen=True)
class EdgeSpec:
    label: str
    description: str
    valid_pairs: tuple[tuple[str, str], ...]
    properties: dict[str, str] = field(default_factory=dict)
    examples: tuple[str, ...] = ()


VertexLabel = Literal["Person", "Organization", "Event", "Location", "Document"]
EdgeType = Literal[
    "MEMBER_OF",
    "AFFILIATED_WITH",
    "LOCATED_IN",
    "ATTENDED",
    "OCCURRED_AT",
    "MENTIONS",
    "AUTHORED",
    "COMMUNICATED_WITH",
]


VERTEX_LABELS: dict[str, VertexSpec] = {
    "Person": VertexSpec(
        label="Person",
        description=(
            "An individual human in the OSINT entity graph. "
            "Persons may belong to organizations, attend events, author documents, "
            "communicate with other persons, and be located in places."
        ),
        properties={
            "id": "Stable string identifier — 'person-<slug>-<4digit>'",
            "tenantId": "Tenant partition key",
            "name": "Display name",
            "aliases": "List of alternative spellings or pseudonyms",
            "country": "ISO-3166-1 alpha-2 country code",
            "role": "Free-text role/title (e.g. 'journalist', 'analyst')",
            "dob": "Date of birth (YYYY-MM-DD) or null",
            "riskScore": "Float in [0.0, 1.0] — heuristic risk weighting",
            "lat": "Latitude (decimal) of last known location",
            "lng": "Longitude (decimal) of last known location",
        },
    ),
    "Organization": VertexSpec(
        label="Organization",
        description=(
            "A formal or informal collective entity — government body, corporation, "
            "NGO, criminal group. Organizations have members, affiliate with each "
            "other, and operate from locations."
        ),
        properties={
            "id": "Stable string identifier — 'organization-<slug>-<4digit>'",
            "tenantId": "Tenant partition key",
            "name": "Display name",
            "aliases": "List of alternative names",
            "orgType": "One of: gov | corp | ngo | criminal",
            "country": "Country of registration / primary operations (ISO-3166-1)",
            "founded": "Founding year or null",
            "riskScore": "Float in [0.0, 1.0]",
        },
    ),
    "Event": VertexSpec(
        label="Event",
        description=(
            "A discrete occurrence at a point or short window in time — meeting, "
            "incident, transaction, or publication. Events have attendees, occur at "
            "locations, and are mentioned in documents."
        ),
        properties={
            "id": "Stable string identifier — 'event-<slug>-<4digit>'",
            "tenantId": "Tenant partition key",
            "name": "Short event title",
            "eventType": "One of: meeting | incident | transaction | publication",
            "date": "Event date (YYYY-MM-DD)",
            "country": "Country code where the event occurred",
            "lat": "Latitude (decimal)",
            "lng": "Longitude (decimal)",
            "severity": "Integer 1-5 (1 routine, 5 catastrophic)",
        },
    ),
    "Location": VertexSpec(
        label="Location",
        description=(
            "A geographic place: city, facility, or region. Locations anchor "
            "persons, organizations, and events in space."
        ),
        properties={
            "id": "Stable string identifier — 'location-<slug>-<4digit>'",
            "tenantId": "Tenant partition key",
            "name": "Place name",
            "country": "ISO-3166-1 country code",
            "region": "Sub-national region or admin area",
            "lat": "Latitude (decimal)",
            "lng": "Longitude (decimal)",
            "locationType": "One of: city | facility | region",
        },
    ),
    "Document": VertexSpec(
        label="Document",
        description=(
            "A textual artefact — news article, intelligence report, leaked memo, "
            "diplomatic cable. Documents are authored by persons or organizations "
            "and mention other entities."
        ),
        properties={
            "id": "Stable string identifier — 'document-<slug>-<4digit>'",
            "tenantId": "Tenant partition key",
            "title": "Document title",
            "docType": "One of: article | report | leak | cable",
            "publishedAt": "Publication date (YYYY-MM-DD)",
            "sourceUrl": "Canonical URL or internal reference",
            "sentiment": "Float in [-1.0, 1.0]",
        },
    ),
}


EDGE_TYPES: dict[str, EdgeSpec] = {
    "MEMBER_OF": EdgeSpec(
        label="MEMBER_OF",
        description="Person is or was a member of an Organization.",
        valid_pairs=(("Person", "Organization"),),
        properties={
            "since": "Membership start date (YYYY-MM-DD) or null",
            "role": "Member role within the org",
        },
    ),
    "AFFILIATED_WITH": EdgeSpec(
        label="AFFILIATED_WITH",
        description=(
            "Two organizations are affiliated — partnership, ownership, alliance, "
            "or shared funding."
        ),
        valid_pairs=(("Organization", "Organization"),),
        properties={
            "nature": "One of: partnership | ownership | alliance | funding",
            "since": "Affiliation start date (YYYY-MM-DD) or null",
        },
    ),
    "LOCATED_IN": EdgeSpec(
        label="LOCATED_IN",
        description="Entity is located at / operates from a Location.",
        valid_pairs=(
            ("Person", "Location"),
            ("Organization", "Location"),
            ("Event", "Location"),
        ),
        properties={"since": "Effective date (YYYY-MM-DD) or null"},
    ),
    "ATTENDED": EdgeSpec(
        label="ATTENDED",
        description="Person attended an Event.",
        valid_pairs=(("Person", "Event"),),
        properties={"role": "Attendee role (speaker, observer, organizer, ...)"},
    ),
    "OCCURRED_AT": EdgeSpec(
        label="OCCURRED_AT",
        description="Event occurred at a specific Location.",
        valid_pairs=(("Event", "Location"),),
        properties={"confirmed": "Boolean — geolocation confirmation flag"},
    ),
    "MENTIONS": EdgeSpec(
        label="MENTIONS",
        description="Document mentions an entity (Person, Organization, Event, or Location).",
        valid_pairs=(
            ("Document", "Person"),
            ("Document", "Organization"),
            ("Document", "Event"),
            ("Document", "Location"),
        ),
        properties={"salience": "Float in [0.0, 1.0] — prominence in the document"},
    ),
    "AUTHORED": EdgeSpec(
        label="AUTHORED",
        description="Person or Organization authored a Document.",
        valid_pairs=(("Person", "Document"), ("Organization", "Document")),
        properties={"date": "Authorship date (YYYY-MM-DD)"},
    ),
    "COMMUNICATED_WITH": EdgeSpec(
        label="COMMUNICATED_WITH",
        description="Person communicated with Person — email, phone, in-person, etc.",
        valid_pairs=(("Person", "Person"),),
        properties={
            "firstSeen": "First observed comms date (YYYY-MM-DD)",
            "channel": "Channel: email | phone | meeting | message",
            "count": "Observed comms count",
        },
    ),
}


# Six intent classes mirror agent/cypher_gen.py:INTENT_CLASSES so query_gen.py
# in WS-C can swap in these few-shots without changing the orchestrator.
FEW_SHOTS: dict[str, list[dict]] = {
    "count": [
        {
            "question": "How many people are members of Acme Corp?",
            "query": (
                "g.V().has('Person','tenantId',tenantId)"
                ".where(__.out('MEMBER_OF').has('Organization','id',orgId))"
                ".count()"
            ),
            "bindings": {"tenantId": "<tenantId>", "orgId": "<resolved>"},
        },
    ],
    "neighborhood": [
        {
            "question": "Show everyone Sarah Chen has communicated with",
            "query": (
                "g.V(personId).has('tenantId',tenantId)"
                ".bothE('COMMUNICATED_WITH').otherV().has('tenantId',tenantId)"
                ".path().limit(50)"
            ),
            "bindings": {"tenantId": "<tenantId>", "personId": "<resolved>"},
        },
    ],
    "path": [
        {
            "question": "How is Alice Doe connected to Beta NGO?",
            "query": (
                "g.V(aId).has('tenantId',tenantId)"
                ".repeat(__.both().simplePath().has('tenantId',tenantId))"
                ".until(__.hasId(bId)).path().limit(1)"
            ),
            "bindings": {
                "tenantId": "<tenantId>",
                "aId": "<resolved>",
                "bId": "<resolved>",
            },
        },
    ],
    "aggregation": [
        {
            "question": "Which organizations have the most members?",
            "query": (
                "g.V().has('Organization','tenantId',tenantId)"
                ".project('org','headcount')"
                ".by('name').by(__.in_('MEMBER_OF').count())"
                ".order().by(__.select('headcount'),decr)"
                ".limit(10)"
            ),
            "bindings": {"tenantId": "<tenantId>"},
        },
    ],
    "filter": [
        {
            "question": "List incident events in 2025 with severity at least 4",
            "query": (
                "g.V().has('Event','tenantId',tenantId)"
                ".has('eventType','incident')"
                ".has('date',gte(cutoff))"
                ".has('severity',gte(minSev))"
                ".limit(100)"
            ),
            "bindings": {
                "tenantId": "<tenantId>",
                "cutoff": "2025-01-01",
                "minSev": 4,
            },
        },
    ],
    "comparison": [
        {
            "question": "Compare person counts across countries",
            "query": (
                "g.V().has('Person','tenantId',tenantId)"
                ".group().by('country').by(__.count())"
                ".order(local).by(values,decr)"
                ".limit(20)"
            ),
            "bindings": {"tenantId": "<tenantId>"},
        },
    ],
}


def label_description(label: str) -> dict:
    """Render a vertex-label spec as a schema-descriptions index document."""
    spec = VERTEX_LABELS[label]
    props_summary = "; ".join(f"{k}: {v}" for k, v in spec.properties.items())
    examples = [shot["query"] for shots in FEW_SHOTS.values() for shot in shots if label.lower() in shot["query"].lower()]
    example_query = examples[0] if examples else next(iter(FEW_SHOTS.values()))[0]["query"]
    return {
        "id": f"label-{label.lower()}",
        "kind": "vertex",
        "label": label,
        "description": spec.description,
        "properties_summary": props_summary,
        "example_query": example_query,
        "example_cypher": example_query,
    }


def edge_description(edge_label: str) -> dict:
    """Render an edge-type spec as a schema-descriptions index document."""
    spec = EDGE_TYPES[edge_label]
    pairs = ", ".join(f"({s})-[:{edge_label}]->({t})" for s, t in spec.valid_pairs)
    props_summary = (
        "; ".join(f"{k}: {v}" for k, v in spec.properties.items())
        if spec.properties
        else "(no edge properties)"
    )
    example_query = (
        f"g.V().has('{spec.valid_pairs[0][0]}','tenantId',tenantId)"
        f".outE('{edge_label}').inV().has('{spec.valid_pairs[0][1]}','tenantId',tenantId)"
        f".path().limit(50)"
    )
    return {
        "id": f"edge-{edge_label.lower()}",
        "kind": "edge",
        "label": edge_label,
        "description": f"{spec.description} Valid endpoints: {pairs}.",
        "properties_summary": props_summary,
        "example_query": example_query,
        "example_cypher": example_query,
    }
