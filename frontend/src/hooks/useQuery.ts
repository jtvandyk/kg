import { useMutation } from "@tanstack/react-query";
import { useStore } from "../store";
import type { GraphNode, GraphEdge, Synthesis } from "../store";

interface ApiNode {
  id: string;
  labels: string[];
  properties: Record<string, unknown>;
}

interface ApiEdge {
  id: string;
  type: string;
  start_node_id: string;
  end_node_id: string;
  properties: Record<string, unknown>;
}

interface ApiResponse {
  status: string;
  subgraph?: { nodes: ApiNode[]; edges: ApiEdge[] };
  synthesis?: Synthesis | null;
  stats?: Record<string, unknown>;
  generated_cypher?: string;
  retry_count?: number;
  error_detail?: string;
  disambiguation_options?: Array<{
    mention: string;
    candidates: Array<{ id: string; name: string; type: string; context: string }>;
  }>;
}

function withGeo(node: ApiNode): GraphNode {
  const p = node.properties;
  return {
    ...node,
    lat: typeof p.lat === "number" ? p.lat : typeof p.latitude === "number" ? (p.latitude as number) : undefined,
    lng: typeof p.lng === "number" ? p.lng : typeof p.longitude === "number" ? (p.longitude as number) : undefined,
  };
}

export function useAgentQuery(tenantId: string) {
  const { setQueryLoading, setQueryResult, setQueryError, setDisambiguationNeeded } = useStore();

  return useMutation({
    mutationFn: async (question: string): Promise<ApiResponse> => {
      const resp = await fetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, tenant_id: tenantId }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}: ${await resp.text()}`);
      return resp.json();
    },

    onMutate: () => setQueryLoading(),

    onSuccess: (data) => {
      if (data.status === "disambiguation_needed") {
        setDisambiguationNeeded(data.disambiguation_options ?? []);
        return;
      }
      if (data.status === "ok" && data.subgraph) {
        const nodes: GraphNode[] = data.subgraph.nodes.map(withGeo);
        const edges: GraphEdge[] = data.subgraph.edges.map((e) => ({
          id: e.id,
          type: e.type,
          startNodeId: e.start_node_id,
          endNodeId: e.end_node_id,
          properties: e.properties,
        }));
        setQueryResult({
          nodes,
          edges,
          synthesis: data.synthesis ?? null,
          stats: data.stats ?? {},
          cypher: data.generated_cypher ?? "",
          retryCount: data.retry_count ?? 0,
        });
      } else {
        setQueryError(
          data.error_detail ?? "Query failed",
          data.generated_cypher,
          data.retry_count
        );
      }
    },

    onError: (err: Error) => setQueryError(err.message),
  });
}
