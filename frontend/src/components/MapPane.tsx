/**
 * Map pane — deck.gl ScatterplotLayer over react-map-gl.
 *
 * Only renders nodes that have lat/lng properties.  Selection is
 * bidirectional: clicking a point writes to the shared selection bus,
 * and incoming selections from graph/synthesis are reflected via color.
 */
import { useMemo } from "react";
import Map from "react-map-gl";
import { DeckGL } from "@deck.gl/react";
import { ScatterplotLayer } from "deck.gl";
import { useSubgraph, useSelection, useStore } from "../store";
import type { GraphNode } from "../store";

const MAPBOX_TOKEN = import.meta.env.VITE_MAPBOX_TOKEN as string;

interface GeoNode extends GraphNode {
  lat: number;
  lng: number;
}

function hasGeo(n: GraphNode): n is GeoNode {
  return typeof n.lat === "number" && typeof n.lng === "number";
}

const INITIAL_VIEW = { longitude: 0, latitude: 30, zoom: 2, pitch: 0, bearing: 0 };

export function MapPane() {
  const { nodes } = useSubgraph();
  const { nodeIds: selectedIds } = useSelection();
  const setSelection = useStore((s) => s.setSelection);
  const setHover = useStore((s) => s.setHover);

  const geoNodes = useMemo(() => nodes.filter(hasGeo), [nodes]);

  const layers = useMemo(
    () => [
      new ScatterplotLayer<GeoNode>({
        id: "nodes",
        data: geoNodes,
        getPosition: (d) => [d.lng, d.lat],
        getRadius: (d) => (selectedIds.has(d.id) ? 14 : 7),
        getFillColor: (d) =>
          selectedIds.has(d.id) ? [255, 200, 0, 230] : [78, 121, 167, 190],
        pickable: true,
        radiusMinPixels: 4,
        radiusUnits: "pixels",
        onClick: ({ object }) => {
          if (object) setSelection([object.id], [], "map");
        },
        onHover: ({ object }) => {
          setHover(object?.id ?? null, object ? "map" : null);
        },
        updateTriggers: {
          getRadius: [selectedIds],
          getFillColor: [selectedIds],
        },
      }),
    ],
    [geoNodes, selectedIds, setSelection, setHover]
  );

  if (geoNodes.length === 0) {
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
        No geographic data in this subgraph
      </div>
    );
  }

  return (
    <DeckGL layers={layers} initialViewState={INITIAL_VIEW} controller>
      <Map
        mapboxAccessToken={MAPBOX_TOKEN}
        mapStyle="mapbox://styles/mapbox/dark-v11"
      />
    </DeckGL>
  );
}
