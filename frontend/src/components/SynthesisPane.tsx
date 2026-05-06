/**
 * Synthesis pane — stats bar + LLM summary with clickable entity spans.
 *
 * Clicking a highlighted entity name in the text sets the selection bus,
 * which propagates to the graph and map panes.  Incoming selections from
 * graph/map scroll to and highlight the corresponding span in the text.
 */
import { useRef, useEffect } from "react";
import type { ReactNode } from "react";
import { useSubgraph, useStore } from "../store";
import type { EntitySpan } from "../store";

const SELECTED_BG = "#4e79a733";
const ENTITY_COLOR = "#7bc8f5";

export function SynthesisPane() {
  const { synthesis, stats } = useSubgraph();
  const selectedIds = useStore((s) => s.selectedNodeIds);
  const setSelection = useStore((s) => s.setSelection);
  const containerRef = useRef<HTMLDivElement>(null);
  const queryStatus = useStore((s) => s.queryStatus);
  const queryError = useStore((s) => s.queryError);
  const generatedCypher = useStore((s) => s.generatedCypher);
  const retryCount = useStore((s) => s.retryCount);

  // Highlight spans when selection changes from graph or map
  useEffect(() => {
    if (!synthesis || !containerRef.current) return;
    containerRef.current
      .querySelectorAll<HTMLSpanElement>("[data-entity-id]")
      .forEach((el) => {
        const eid = el.dataset.entityId!;
        el.style.backgroundColor = selectedIds.has(eid) ? SELECTED_BG : "transparent";
      });
  }, [selectedIds, synthesis]);

  if (queryStatus === "loading") {
    return <Placeholder>Thinking…</Placeholder>;
  }

  if (queryStatus === "error") {
    return (
      <div style={{ padding: "1rem" }}>
        <p style={{ color: "#e15759", marginBottom: "0.5rem" }}>Query failed</p>
        <p style={{ color: "#888", fontSize: "0.8rem" }}>{queryError}</p>
        {retryCount > 0 && (
          <p style={{ color: "#888", fontSize: "0.75rem", marginTop: "0.25rem" }}>
            Retried {retryCount}×
          </p>
        )}
        {generatedCypher && (
          <pre
            style={{
              marginTop: "0.75rem",
              fontSize: "0.72rem",
              color: "#666",
              whiteSpace: "pre-wrap",
              wordBreak: "break-all",
            }}
          >
            {generatedCypher}
          </pre>
        )}
      </div>
    );
  }

  if (!synthesis) {
    return <Placeholder>Run a query to see a synthesis</Placeholder>;
  }

  return (
    <div
      ref={containerRef}
      style={{
        padding: "1rem",
        overflowY: "auto",
        height: "100%",
        fontSize: "0.88rem",
        lineHeight: 1.65,
      }}
    >
      <StatsBar stats={stats} />
      <p style={{ marginTop: "0.75rem" }}>
        {renderSpans(synthesis.summary, synthesis.entity_spans, setSelection)}
      </p>
      {!synthesis.grounded && (
        <p style={{ color: "#e15759", fontSize: "0.72rem", marginTop: "0.5rem" }}>
          Grounding check failed — some entities or numbers may not match the data.
        </p>
      )}
      {retryCount > 0 && (
        <p style={{ color: "#888", fontSize: "0.72rem", marginTop: "0.25rem" }}>
          Cypher corrected after {retryCount} retry
        </p>
      )}
    </div>
  );
}

function Placeholder({ children }: { children: ReactNode }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        height: "100%",
        color: "#555",
        fontSize: "0.85rem",
      }}
    >
      {children}
    </div>
  );
}

function StatsBar({ stats }: { stats: Record<string, unknown> }) {
  const items = [
    stats.node_count != null && `${stats.node_count} nodes`,
    stats.edge_count != null && `${stats.edge_count} edges`,
    stats.community_count != null && `${stats.community_count} communities`,
    stats.component_count != null && `${stats.component_count} components`,
  ].filter(Boolean) as string[];

  if (!items.length) return null;
  return (
    <div
      style={{
        display: "flex",
        gap: "1rem",
        flexWrap: "wrap",
        color: "#666",
        fontSize: "0.75rem",
        borderBottom: "1px solid #2a2a3a",
        paddingBottom: "0.5rem",
      }}
    >
      {items.map((item) => (
        <span key={item}>{item}</span>
      ))}
    </div>
  );
}

function renderSpans(
  text: string,
  spans: EntitySpan[],
  setSelection: (ids: string[], eids: string[], src: "text") => void
): ReactNode {
  if (!spans.length) return text;

  const sorted = [...spans].sort((a, b) => a.start - b.start);
  const parts: ReactNode[] = [];
  let cursor = 0;

  for (const span of sorted) {
    if (span.start > cursor) parts.push(text.slice(cursor, span.start));
    parts.push(
      <span
        key={`${span.entity_id}-${span.start}`}
        data-entity-id={span.entity_id}
        onClick={() => setSelection([span.entity_id], [], "text")}
        style={{
          color: ENTITY_COLOR,
          cursor: "pointer",
          borderRadius: 3,
          padding: "0 1px",
          transition: "background-color 0.15s",
        }}
        title={span.entity_id}
      >
        {text.slice(span.start, span.end)}
      </span>
    );
    cursor = span.end;
  }
  if (cursor < text.length) parts.push(text.slice(cursor));
  return <>{parts}</>;
}
