/**
 * Graph pane — Cosmograph WebGL renderer.
 *
 * Reads from and writes to the selection bus so clicks here propagate to
 * the map and synthesis panes without a custom event system.
 */
import { useRef, useEffect, useMemo } from "react";
import { Cosmograph, CosmographRef } from "@cosmograph/cosmograph";
import { useSubgraph, useSelection, useStore } from "../store";
import type { GraphNode, GraphEdge } from "../store";

const LABEL_COLORS: Record<string, string> = {
  Person: "#4e79a7",
  Department: "#f28e2b",
  Project: "#59a14f",
  Location: "#e15759",
  Organization: "#76b7b2",
};

function nodeColor(node: GraphNode): string {
  return LABEL_COLORS[node.labels[0] ?? ""] ?? "#888888";
}

type CosmographNode = GraphNode & { source?: string; target?: string };
type CosmographLink = { source: string; target: string } & GraphEdge;

export function GraphPane() {
  const ref = useRef<CosmographRef<CosmographNode, CosmographLink>>(null);
  const { nodes, edges } = useSubgraph();
  const { nodeIds: selectedIds, source: selSource } = useSelection();
  const setSelection = useStore((s) => s.setSelection);
  const setHover = useStore((s) => s.setHover);

  const links = useMemo<CosmographLink[]>(
    () =>
      edges.map((e) => ({
        ...e,
        source: e.startNodeId,
        target: e.endNodeId,
      })),
    [edges]
  );

  // Sync external selection (from map or synthesis) into Cosmograph
  useEffect(() => {
    if (!ref.current || selSource === "graph") return;
    if (selectedIds.size > 0) {
      ref.current.selectNodes([...selectedIds]);
    } else {
      ref.current.unselectNodes();
    }
  }, [selectedIds, selSource]);

  return (
    <div style={{ width: "100%", height: "100%", position: "relative" }}>
      <Cosmograph
        ref={ref}
        nodes={nodes as CosmographNode[]}
        links={links}
        nodeColor={nodeColor}
        nodeSize={() => 5}
        backgroundColor="#0f0f1a"
        simulationDecay={0.95}
        onClick={(node) => {
          if (node) {
            setSelection([node.id], [], "graph");
          } else {
            useStore.getState().clearSelection();
          }
        }}
        onMouseMove={(node) => {
          setHover(node?.id ?? null, node ? "graph" : null);
        }}
      />
      {nodes.length === 0 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            color: "#555",
            fontSize: "0.85rem",
            pointerEvents: "none",
          }}
        >
          Ask a question to load a subgraph
        </div>
      )}
    </div>
  );
}
