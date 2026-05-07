/**
 * Single Zustand store — one source of truth for graph, map, and synthesis panes.
 *
 * Key design decisions:
 *  - The `selection` slice is owned here; every view reads it and writes via
 *    setSelection(ids, source).  The source field prevents feedback loops:
 *    when the map updates selection the graph sees it but doesn't re-broadcast.
 *  - Server data (saved subgraphs, schema metadata) lives in TanStack Query,
 *    not here.  Only ephemeral UI state belongs in this store.
 *  - Node/edge arrays are plain objects; for graphs >500 nodes consider
 *    Float32Array position buffers outside React's render path.
 */
import { create } from "zustand";
import { useShallow } from "zustand/shallow";

// ── Domain types ──────────────────────────────────────────────────────────────

export interface GraphNode {
  id: string;
  labels: string[];
  properties: Record<string, unknown>;
  // Optional geo coords extracted from properties at load time
  lat?: number;
  lng?: number;
}

export interface GraphEdge {
  id: string;
  type: string;
  startNodeId: string;
  endNodeId: string;
  properties: Record<string, unknown>;
}

export interface EntitySpan {
  entity_id: string;
  start: number;
  end: number;
}

export interface Synthesis {
  summary: string;
  entity_spans: EntitySpan[];
  grounded: boolean;
}

export interface Subgraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  stats: Record<string, unknown>;
  synthesis: Synthesis | null;
}

export type SelectionSource = "graph" | "map" | "text";

// ── Store shape (§6.1 of the architecture doc) ────────────────────────────────

export interface AppState {
  // Query
  queryText: string;
  queryStatus: "idle" | "loading" | "success" | "error" | "disambiguation_needed";
  queryError: string;
  generatedCypher: string;
  retryCount: number;
  disambiguationOptions: Array<{
    mention: string;
    candidates: Array<{ id: string; name: string; type: string; context: string }>;
  }>;

  // Subgraph (the single shared data model)
  subgraph: Subgraph;

  // Selection bus (§6.2) — shared across all three panes
  selectedNodeIds: Set<string>;
  selectedEdgeIds: Set<string>;
  selectionSource: SelectionSource | null;
  hoveredNodeId: string | null;
  hoverSource: SelectionSource | null;

  // Filters
  nodeTypeFilter: Set<string>;
  edgeTypeFilter: Set<string>;

  // View
  syncMapToGraph: boolean;
  panelSizes: [number, number, number]; // percentages

  // History (§6.5) — query undo/redo only
  queryHistory: string[];
  historyIndex: number;

  // Actions
  setQueryText: (text: string) => void;
  setQueryLoading: () => void;
  setQueryResult: (payload: {
    nodes: GraphNode[];
    edges: GraphEdge[];
    synthesis: Synthesis | null;
    stats: Record<string, unknown>;
    cypher: string;
    retryCount: number;
  }) => void;
  setQueryError: (error: string, cypher?: string, retryCount?: number) => void;
  setDisambiguationNeeded: (options: AppState["disambiguationOptions"]) => void;
  setSelection: (nodeIds: string[], edgeIds: string[], source: SelectionSource) => void;
  clearSelection: () => void;
  setHover: (nodeId: string | null, source: SelectionSource | null) => void;
  setNodeTypeFilter: (types: Set<string>) => void;
  setEdgeTypeFilter: (types: Set<string>) => void;
  setSyncMapToGraph: (v: boolean) => void;
  navigateHistory: (delta: number) => void;
}

const EMPTY_SUBGRAPH: Subgraph = {
  nodes: [],
  edges: [],
  stats: {},
  synthesis: null,
};

export const useStore = create<AppState>((set, get) => ({
  queryText: "",
  queryStatus: "idle",
  queryError: "",
  generatedCypher: "",
  retryCount: 0,
  disambiguationOptions: [],

  subgraph: EMPTY_SUBGRAPH,

  selectedNodeIds: new Set(),
  selectedEdgeIds: new Set(),
  selectionSource: null,
  hoveredNodeId: null,
  hoverSource: null,

  nodeTypeFilter: new Set(),
  edgeTypeFilter: new Set(),

  syncMapToGraph: true,
  panelSizes: [33, 34, 33],

  queryHistory: [],
  historyIndex: -1,

  setQueryText: (text) => set({ queryText: text }),

  setQueryLoading: () => set({ queryStatus: "loading", queryError: "" }),

  setQueryResult: ({ nodes, edges, synthesis, stats, cypher, retryCount }) => {
    const qt = get().queryText;
    const history = get().queryHistory.filter((q) => q !== qt);
    history.unshift(qt);
    set({
      queryStatus: "success",
      generatedCypher: cypher,
      retryCount,
      subgraph: { nodes, edges, stats, synthesis },
      selectedNodeIds: new Set(),
      selectedEdgeIds: new Set(),
      selectionSource: null,
      queryHistory: history.slice(0, 50),
      historyIndex: 0,
    });
  },

  setQueryError: (error, cypher = "", retryCount = 0) =>
    set({ queryStatus: "error", queryError: error, generatedCypher: cypher, retryCount }),

  setDisambiguationNeeded: (options) =>
    set({ queryStatus: "disambiguation_needed", disambiguationOptions: options }),

  setSelection: (nodeIds, edgeIds, source) => {
    // The source guard prevents feedback loops between panes (§6.2)
    if (get().selectionSource === source && nodeIds.length === 0) return;
    set({
      selectedNodeIds: new Set(nodeIds),
      selectedEdgeIds: new Set(edgeIds),
      selectionSource: source,
    });
  },

  clearSelection: () =>
    set({ selectedNodeIds: new Set(), selectedEdgeIds: new Set(), selectionSource: null }),

  setHover: (nodeId, source) => set({ hoveredNodeId: nodeId, hoverSource: source }),

  setNodeTypeFilter: (types) => set({ nodeTypeFilter: types }),
  setEdgeTypeFilter: (types) => set({ edgeTypeFilter: types }),
  setSyncMapToGraph: (v) => set({ syncMapToGraph: v }),

  navigateHistory: (delta) => {
    const { queryHistory, historyIndex } = get();
    const next = Math.max(0, Math.min(queryHistory.length - 1, historyIndex + delta));
    if (next !== historyIndex) {
      set({ historyIndex: next, queryText: queryHistory[next] });
    }
  },
}));

// ── Memoised selectors — prevent unnecessary re-renders ───────────────────────

export const useSubgraph = () => useStore(useShallow((s) => s.subgraph));

export const useSelection = () =>
  useStore(
    useShallow((s) => ({
      nodeIds: s.selectedNodeIds,
      edgeIds: s.selectedEdgeIds,
      source: s.selectionSource,
    }))
  );

export const useQueryState = () =>
  useStore(
    useShallow((s) => ({
      text: s.queryText,
      status: s.queryStatus,
      error: s.queryError,
      cypher: s.generatedCypher,
      retryCount: s.retryCount,
    }))
  );
