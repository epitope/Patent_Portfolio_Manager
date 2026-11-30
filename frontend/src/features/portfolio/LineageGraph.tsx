import React, { useMemo } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Node,
  Edge,
  MarkerType,
  Position,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ApplicationRelationship, PatentApplication } from "../../types";

interface Props {
  applications: PatentApplication[];
  relationships: ApplicationRelationship[];
  onSelectApplication: (appId: number) => void;
}

export const LineageGraph: React.FC<Props> = ({
  applications,
  relationships,
  onSelectApplication,
}) => {
  const { nodes, edges } = useMemo(() => {
    const parentsByChild = new Map<number, number[]>();
    const appIds = new Set(applications.map((a) => a.id));
    for (const rel of relationships) {
      if (appIds.has(rel.parent_application_id) && appIds.has(rel.child_application_id)) {
        const list = parentsByChild.get(rel.child_application_id) || [];
        list.push(rel.parent_application_id);
        parentsByChild.set(rel.child_application_id, list);
      }
    }

    const depthCache = new Map<number, number>();
    const getDepth = (id: number, visiting = new Set<number>()): number => {
      if (depthCache.has(id)) return depthCache.get(id)!;
      if (visiting.has(id)) return 0;
      visiting.add(id);
      const parents = parentsByChild.get(id) || [];
      const depth = parents.length === 0 ? 0 : Math.max(...parents.map((p) => getDepth(p, visiting) + 1));
      depthCache.set(id, depth);
      return depth;
    };

    const columns = new Map<number, PatentApplication[]>();
    for (const app of applications) {
      const d = getDepth(app.id);
      const col = columns.get(d) || [];
      col.push(app);
      columns.set(d, col);
    }

    const builtNodes: Node[] = [];
    Array.from(columns.entries())
      .sort((a, b) => a[0] - b[0])
      .forEach(([depth, colApps]) => {
        colApps.forEach((app, idx) => {
          const isGranted = app.status === "granted";
          const isPct = app.application_type === "pct";
          builtNodes.push({
            id: String(app.id),
            position: { x: depth * 370, y: idx * 124 },
            sourcePosition: Position.Right,
            targetPosition: Position.Left,
            data: {
              label: (
                <div className="text-left">
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-bold text-white">
                      {app.jurisdiction_code}
                    </span>
                    <span className="text-[10px] font-medium uppercase tracking-wide text-slate-500">
                      {app.application_type.replace(/_/g, " ")}
                    </span>
                  </div>
                  <div className="mt-1 truncate font-mono text-xs font-semibold text-slate-900">
                    {app.application_number || `App #${app.id}`}
                  </div>
                  <div className="mt-0.5 flex items-center justify-between text-[10px] text-slate-500">
                    <span className="capitalize">{app.status.replace(/_/g, " ")}</span>
                    <span>{app.filing_date || "Unfiled"}</span>
                  </div>
                </div>
              ),
            },
            style: {
              width: 230,
              borderRadius: 10,
              padding: 10,
              border: isGranted
                ? "2px solid #059669"
                : isPct
                ? "2px solid #0f766e"
                : "1px solid #cbd5e1",
              background: isGranted ? "#ecfdf5" : isPct ? "#f0fdfa" : "#ffffff",
              boxShadow: "0 1px 3px rgba(15,23,42,0.08)",
              cursor: "pointer",
            },
          });
        });
      });

    const builtEdges: Edge[] = relationships
      .filter((r) => appIds.has(r.parent_application_id) && appIds.has(r.child_application_id))
      .map((r) => ({
        id: `rel-${r.id}`,
        source: String(r.parent_application_id),
        target: String(r.child_application_id),
        label: r.relationship_type.replace(/_/g, " "),
        type: "smoothstep",
        labelStyle: { fontSize: 10, fill: "#334155", fontWeight: 600 },
        labelBgStyle: { fill: "#f8fafc", fillOpacity: 0.95, stroke: "#e2e8f0", strokeWidth: 0.75 },
        labelBgPadding: [6, 3] as [number, number],
        labelBgBorderRadius: 4,
        style: {
          stroke: r.relationship_type === "priority_claim" ? "#0f766e" : "#64748b",
          strokeWidth: 1.75,
        },
        markerEnd: { type: MarkerType.ArrowClosed, color: "#475569" },
      }));

    return { nodes: builtNodes, edges: builtEdges };
  }, [applications, relationships]);

  return (
    <div className="h-[460px] w-full overflow-hidden rounded-xl border border-slate-200 bg-slate-50">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        onNodeClick={(_evt, node) => onSelectApplication(Number(node.id))}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={18} color="#e2e8f0" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
};
