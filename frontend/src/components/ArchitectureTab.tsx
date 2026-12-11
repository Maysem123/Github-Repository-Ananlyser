import React from "react";
import { AnalysisResult } from "../types";
import { MermaidViewer } from "./MermaidViewer";
import { TreeView } from "./TreeView";
import { Network, FolderTree, Compass } from "lucide-react";

interface ArchitectureTabProps {
  data: AnalysisResult;
}

export const ArchitectureTab: React.FC<ArchitectureTabProps> = ({ data }) => {
  const { architecture, summary } = data;

  return (
    <div>
      {/* Import Graph */}
      <div className="card">
        <h3 className="card-title">
          <Network size={18} color="var(--accent-blue)" />
          Module Import Graph
        </h3>
        {architecture.mermaid ? (
          <MermaidViewer chart={architecture.mermaid} />
        ) : (
          <p style={{ color: "var(--text-secondary)" }}>No internal import dependencies detected.</p>
        )}
      </div>

      {/* Entry Points & Folder Explanations */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "1.5rem" }}>
        {/* Entry Points */}
        <div className="card">
          <h3 className="card-title">
            <Compass size={18} color="var(--accent-yellow)" />
            Detected Entry Points ({architecture.entry_points.length})
          </h3>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            {architecture.entry_points.length > 0 ? (
              architecture.entry_points.map((ep) => (
                <div
                  key={ep}
                  style={{
                    backgroundColor: "var(--bg-primary)",
                    padding: "0.6rem 0.8rem",
                    borderRadius: "4px",
                    fontFamily: "var(--font-mono)",
                    fontSize: "0.85rem",
                    border: "1px solid var(--border-color)",
                    color: "var(--text-white)",
                  }}
                >
                  ★ {ep}
                </div>
              ))
            ) : (
              <p style={{ color: "var(--text-secondary)", fontSize: "0.85rem" }}>No conventional entry points found.</p>
            )}
          </div>
        </div>

        {/* Folder Explanations */}
        <div className="card">
          <h3 className="card-title">
            <FolderTree size={18} color="var(--accent-green)" />
            Directory Roles
          </h3>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
            {summary.folder_explanations.map((fe) => (
              <div
                key={fe.path}
                style={{
                  backgroundColor: "var(--bg-primary)",
                  padding: "0.6rem 0.8rem",
                  borderRadius: "4px",
                  border: "1px solid var(--border-color)",
                }}
              >
                <div style={{ fontWeight: 600, color: "var(--accent-yellow)", fontFamily: "var(--font-mono)", fontSize: "0.85rem" }}>
                  📁 {fe.path}/
                </div>
                <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)", marginTop: "0.2rem" }}>
                  {fe.explanation}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Directory Tree */}
      <div className="card">
        <h3 className="card-title">
          <FolderTree size={18} color="var(--accent-blue)" />
          Repository Directory Tree
        </h3>
        <div
          style={{
            maxHeight: "400px",
            overflowY: "auto",
            backgroundColor: "var(--bg-primary)",
            padding: "1rem",
            borderRadius: "6px",
            border: "1px solid var(--border-color)",
          }}
        >
          <TreeView node={architecture.tree} />
        </div>
      </div>
    </div>
  );
};
