import React, { useState } from "react";
import { AnalysisResult } from "../types";
import { Terminal, Package, Copy, Check } from "lucide-react";

interface SetupTabProps {
  data: AnalysisResult;
}

export const SetupTab: React.FC<SetupTabProps> = ({ data }) => {
  const { setup_guide, stack } = data;
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  const copyCommand = (cmd: string, idx: number) => {
    navigator.clipboard.writeText(cmd);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 2000);
  };

  return (
    <div>
      {/* Run Commands */}
      <div className="card">
        <h3 className="card-title">
          <Terminal size={18} color="var(--accent-green)" />
          Execution Commands
        </h3>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          {setup_guide.run_commands.map((cmd, idx) => (
            <div
              key={idx}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                backgroundColor: "var(--bg-primary)",
                border: "1px solid var(--border-color)",
                padding: "0.6rem 1rem",
                borderRadius: "6px",
                fontFamily: "var(--font-mono)",
                fontSize: "0.85rem",
              }}
            >
              <code>$ {cmd}</code>
              <button
                onClick={() => copyCommand(cmd, idx)}
                style={{
                  background: "none",
                  border: "none",
                  color: "var(--text-secondary)",
                  cursor: "pointer",
                  display: "flex",
                  alignItems: "center",
                  gap: "0.3rem",
                }}
              >
                {copiedIdx === idx ? <Check size={14} color="var(--accent-green)" /> : <Copy size={14} />}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Prerequisites & Setup Steps */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "1.5rem" }}>
        <div className="card">
          <h3 className="card-title">Prerequisites</h3>
          <ul style={{ paddingLeft: "1.2rem", fontSize: "0.9rem", color: "var(--text-primary)" }}>
            {setup_guide.prerequisites.map((prereq, idx) => (
              <li key={idx} style={{ marginBottom: "0.4rem" }}>
                {prereq}
              </li>
            ))}
          </ul>
        </div>

        <div className="card">
          <h3 className="card-title">Installation Steps</h3>
          <ol style={{ paddingLeft: "1.2rem", fontSize: "0.9rem", color: "var(--text-primary)" }}>
            {setup_guide.steps.map((step, idx) => (
              <li key={idx} style={{ marginBottom: "0.4rem" }}>
                {step}
              </li>
            ))}
          </ol>
        </div>
      </div>

      {/* Dependencies */}
      <div className="card">
        <h3 className="card-title">
          <Package size={18} color="var(--accent-purple)" />
          Manifest Dependencies ({stack.dependencies.length})
        </h3>
        {stack.dependencies.length > 0 ? (
          <div style={{ maxHeight: "350px", overflowY: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
              <thead>
                <tr style={{ borderBottom: "1px solid var(--border-color)", textAlign: "left", color: "var(--text-secondary)" }}>
                  <th style={{ padding: "0.5rem" }}>Package</th>
                  <th style={{ padding: "0.5rem" }}>Version</th>
                  <th style={{ padding: "0.5rem" }}>Ecosystem</th>
                  <th style={{ padding: "0.5rem" }}>Source</th>
                </tr>
              </thead>
              <tbody>
                {stack.dependencies.map((dep, idx) => (
                  <tr key={`${dep.name}-${idx}`} style={{ borderBottom: "1px solid var(--bg-tertiary)" }}>
                    <td style={{ padding: "0.5rem", fontWeight: 600, color: "var(--text-white)", fontFamily: "var(--font-mono)" }}>
                      {dep.name}
                    </td>
                    <td style={{ padding: "0.5rem", color: "var(--accent-blue)", fontFamily: "var(--font-mono)" }}>
                      {dep.version || "*"}
                    </td>
                    <td style={{ padding: "0.5rem", color: "var(--text-secondary)" }}>
                      {dep.ecosystem}
                    </td>
                    <td style={{ padding: "0.5rem", color: "var(--text-secondary)", fontFamily: "var(--font-mono)" }}>
                      {dep.source_file}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>No explicit package dependencies declared in manifests.</p>
        )}
      </div>
    </div>
  );
};
