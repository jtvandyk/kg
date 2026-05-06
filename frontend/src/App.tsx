/**
 * Root shell — query bar + three-pane layout.
 *
 * URL state (§6.4): query text and selected node IDs are serialized into the
 * URL so links are shareable.  Viewport state is intentionally omitted to
 * keep URLs short; add it if analysts frequently share specific map views.
 */
import { useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { GraphPane } from "./components/GraphPane";
import { MapPane } from "./components/MapPane";
import { SynthesisPane } from "./components/SynthesisPane";
import { useStore } from "./store";
import { useAgentQuery } from "./hooks/useQuery";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 60_000 } },
});

const TENANT_ID = import.meta.env.VITE_TENANT_ID ?? "default";

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Shell />
    </QueryClientProvider>
  );
}

function Shell() {
  const queryText = useStore((s) => s.queryText);
  const setQueryText = useStore((s) => s.setQueryText);
  const queryStatus = useStore((s) => s.queryStatus);
  const disambiguationOptions = useStore((s) => s.disambiguationOptions);
  const navigateHistory = useStore((s) => s.navigateHistory);
  const mutation = useAgentQuery(TENANT_ID);

  // Sync query text to URL
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const urlQuery = params.get("q");
    if (urlQuery && urlQuery !== queryText) {
      setQueryText(urlQuery);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const submit = () => {
    const text = queryText.trim();
    if (!text || queryStatus === "loading") return;
    const url = new URL(window.location.href);
    url.searchParams.set("q", text);
    window.history.pushState({}, "", url.toString());
    mutation.mutate(text);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100vh" }}>
      {/* ── Query bar ───────────────────────────────────────────────────────── */}
      <div
        style={{
          display: "flex",
          gap: "0.5rem",
          padding: "0.65rem 1rem",
          borderBottom: "1px solid #2a2a3a",
          background: "#0f0f1a",
        }}
      >
        <input
          style={{
            flex: 1,
            background: "#1a1a2e",
            border: "1px solid #3a3a5a",
            borderRadius: 6,
            padding: "0.5rem 0.75rem",
            color: "#e0e0f0",
            fontSize: "0.9rem",
            outline: "none",
          }}
          value={queryText}
          onChange={(e) => setQueryText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") submit();
            if (e.key === "ArrowUp") { e.preventDefault(); navigateHistory(-1); }
            if (e.key === "ArrowDown") { e.preventDefault(); navigateHistory(1); }
          }}
          placeholder="Ask a question about the graph…"
          aria-label="Query input"
        />
        <button
          onClick={submit}
          disabled={queryStatus === "loading"}
          style={{
            background: "#4e79a7",
            border: "none",
            borderRadius: 6,
            padding: "0.5rem 1.25rem",
            color: "#fff",
            cursor: queryStatus === "loading" ? "not-allowed" : "pointer",
            opacity: queryStatus === "loading" ? 0.6 : 1,
            fontWeight: 500,
          }}
        >
          {queryStatus === "loading" ? "Thinking…" : "Ask"}
        </button>
      </div>

      {/* ── Disambiguation UI ────────────────────────────────────────────────── */}
      {queryStatus === "disambiguation_needed" && disambiguationOptions.length > 0 && (
        <DisambiguationBanner options={disambiguationOptions} />
      )}

      {/* ── Three panes ─────────────────────────────────────────────────────── */}
      <div style={{ flex: 1, display: "flex", overflow: "hidden" }}>
        <PaneWrapper label="Graph" border>
          <GraphPane />
        </PaneWrapper>
        <PaneWrapper label="Map" border>
          <MapPane />
        </PaneWrapper>
        <PaneWrapper label="Synthesis">
          <SynthesisPane />
        </PaneWrapper>
      </div>
    </div>
  );
}

function PaneWrapper({
  label,
  border,
  children,
}: {
  label: string;
  border?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      style={{
        flex: 1,
        display: "flex",
        flexDirection: "column",
        borderRight: border ? "1px solid #2a2a3a" : "none",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          fontSize: "0.7rem",
          color: "#444",
          padding: "0.2rem 0.5rem",
          borderBottom: "1px solid #1a1a2a",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {label}
      </div>
      <div style={{ flex: 1, position: "relative", overflow: "hidden" }}>{children}</div>
    </div>
  );
}

function DisambiguationBanner({
  options,
}: {
  options: Array<{
    mention: string;
    candidates: Array<{ id: string; name: string; type: string; context: string }>;
  }>;
}) {
  const setSelection = useStore((s) => s.setSelection);
  return (
    <div
      style={{
        background: "#1a1a2e",
        borderBottom: "1px solid #3a3a5a",
        padding: "0.5rem 1rem",
        fontSize: "0.82rem",
        color: "#ccc",
      }}
    >
      <strong style={{ color: "#f28e2b" }}>Disambiguation needed</strong> — which did you mean?
      {options.map((opt) => (
        <div key={opt.mention} style={{ marginTop: "0.4rem" }}>
          <span style={{ color: "#888" }}>{opt.mention}: </span>
          {opt.candidates.map((c) => (
            <button
              key={c.id}
              onClick={() => setSelection([c.id], [], "text")}
              style={{
                marginLeft: "0.4rem",
                background: "#2a2a3a",
                border: "1px solid #4a4a5a",
                borderRadius: 4,
                color: "#e0e0f0",
                padding: "0.15rem 0.5rem",
                cursor: "pointer",
                fontSize: "0.8rem",
              }}
              title={c.context}
            >
              {c.name} <span style={{ color: "#666" }}>({c.type})</span>
            </button>
          ))}
        </div>
      ))}
    </div>
  );
}
