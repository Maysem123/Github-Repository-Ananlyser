import React from "react";
import { AnalysisResult } from "../types";
import { Info, Layers, FileText, CheckCircle2 } from "lucide-react";

interface OverviewTabProps {
  data: AnalysisResult;
}

export const OverviewTab: React.FC<OverviewTabProps> = ({ data }) => {
  const { summary, stack, repo, stats } = data;

  return (
    <div>
      {/* Purpose */}
      <div className="card">
        <h3 className="card-title">
          <Info size={18} color="var(--accent-blue)" />
          Repository Purpose
        </h3>
        <p style={{ fontSize: "1.05rem", lineHeight: 1.6, color: "var(--text-white)" }}>
          {summary.purpose || "No repository purpose provided."}
        </p>
      </div>

      {/* Tech Stack Overview */}
      <div className="card">
        <h3 className="card-title">
          <Layers size={18} color="var(--accent-purple)" />
          Tech Stack & Architecture
        </h3>
        <p style={{ marginBottom: "1rem", color: "var(--text-primary)" }}>
          {summary.tech_stack_overview}
        </p>

        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
          {stack.frameworks.map((fw) => (
            <span key={fw} className="badge" style={{ background: "rgba(188, 140, 255, 0.15)", color: "var(--accent-purple)", border: "1px solid rgba(188, 140, 255, 0.4)" }}>
              {fw}
            </span>
          ))}
          {stack.package_managers.map((pm) => (
            <span key={pm} className="badge" style={{ background: "rgba(63, 185, 80, 0.15)", color: "var(--accent-green)", border: "1px solid rgba(63, 185, 80, 0.4)" }}>
              {pm}
            </span>
          ))}
        </div>
      </div>

      {/* Key Files */}
      <div className="card">
        <h3 className="card-title">
          <FileText size={18} color="var(--accent-green)" />
          Key Source Files ({summary.key_files.length})
        </h3>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {summary.key_files.map((kf) => (
            <div
              key={kf.path}
              style={{
                backgroundColor: "var(--bg-primary)",
                border: "1px solid var(--border-color)",
                padding: "0.8rem 1rem",
                borderRadius: "6px",
              }}
            >
              <div style={{ fontWeight: 600, color: "var(--accent-blue)", fontFamily: "var(--font-mono)", fontSize: "0.9rem", marginBottom: "0.25rem" }}>
                {kf.path}
              </div>
              <div style={{ fontSize: "0.85rem", color: "var(--text-secondary)" }}>
                {kf.summary}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Metadata & Performance */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "1rem" }}>
        <div className="card" style={{ padding: "1rem" }}>
          <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>Commit SHA</span>
          <div style={{ fontFamily: "var(--font-mono)", fontWeight: 600, color: "var(--text-white)", marginTop: "0.25rem" }}>
            {repo.commit_sha.slice(0, 10)}
          </div>
        </div>
        <div className="card" style={{ padding: "1rem" }}>
          <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>Files Scanned</span>
          <div style={{ fontWeight: 600, color: "var(--text-white)", marginTop: "0.25rem" }}>
            {stats.files_scanned} files
          </div>
        </div>
        <div className="card" style={{ padding: "1rem" }}>
          <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>Analysis Duration</span>
          <div style={{ fontWeight: 600, color: "var(--accent-green)", marginTop: "0.25rem" }}>
            {stats.duration_seconds.toFixed(2)}s
          </div>
        </div>
      </div>
    </div>
  );
};
