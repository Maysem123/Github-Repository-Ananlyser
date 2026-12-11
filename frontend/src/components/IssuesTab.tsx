import React, { useState } from "react";
import { AnalysisResult, IssueItem } from "../types";
import { AlertTriangle, ShieldAlert, CheckCircle, ChevronDown, ChevronUp } from "lucide-react";

interface IssuesTabProps {
  data: AnalysisResult;
}

export const IssuesTab: React.FC<IssuesTabProps> = ({ data }) => {
  const { issues } = data;
  const [filter, setFilter] = useState<"all" | "high" | "medium" | "low">("all");
  const [expandedId, setExpandedId] = useState<string | null>(issues.length > 0 ? issues[0].id : null);

  const filteredIssues = issues.filter((iss) => (filter === "all" ? true : iss.severity === filter));

  const countBySeverity = {
    high: issues.filter((i) => i.severity === "high").length,
    medium: issues.filter((i) => i.severity === "medium").length,
    low: issues.filter((i) => i.severity === "low").length,
  };

  return (
    <div>
      <div className="card" style={{ marginBottom: "1rem" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
          <h3 className="card-title" style={{ margin: 0 }}>
            <AlertTriangle size={18} color="var(--accent-yellow)" />
            Potential Issues ({issues.length})
          </h3>

          {/* Severity filter pills */}
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <button
              onClick={() => setFilter("all")}
              className="badge"
              style={{
                cursor: "pointer",
                border: "1px solid var(--border-color)",
                background: filter === "all" ? "var(--accent-blue)" : "var(--bg-tertiary)",
                color: filter === "all" ? "#fff" : "var(--text-secondary)",
              }}
            >
              All ({issues.length})
            </button>
            <button
              onClick={() => setFilter("high")}
              className="badge badge-high"
              style={{ cursor: "pointer", opacity: filter === "high" || filter === "all" ? 1 : 0.4 }}
            >
              High ({countBySeverity.high})
            </button>
            <button
              onClick={() => setFilter("medium")}
              className="badge badge-medium"
              style={{ cursor: "pointer", opacity: filter === "medium" || filter === "all" ? 1 : 0.4 }}
            >
              Medium ({countBySeverity.medium})
            </button>
            <button
              onClick={() => setFilter("low")}
              className="badge badge-low"
              style={{ cursor: "pointer", opacity: filter === "low" || filter === "all" ? 1 : 0.4 }}
            >
              Low ({countBySeverity.low})
            </button>
          </div>
        </div>
      </div>

      {filteredIssues.length > 0 ? (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {filteredIssues.map((issue) => {
            const isExpanded = expandedId === issue.id;
            return (
              <div
                key={issue.id}
                style={{
                  backgroundColor: "var(--bg-secondary)",
                  border: "1px solid var(--border-color)",
                  borderRadius: "6px",
                  overflow: "hidden",
                }}
              >
                {/* Header */}
                <div
                  onClick={() => setExpandedId(isExpanded ? null : issue.id)}
                  style={{
                    padding: "0.8rem 1.2rem",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    cursor: "pointer",
                    backgroundColor: isExpanded ? "var(--bg-tertiary)" : "transparent",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: "0.8rem", flexWrap: "wrap" }}>
                    <span className={`badge badge-${issue.severity}`}>
                      {issue.severity.toUpperCase()}
                    </span>
                    <span
                      style={{
                        fontSize: "0.8rem",
                        fontFamily: "var(--font-mono)",
                        backgroundColor: "var(--bg-primary)",
                        padding: "0.1rem 0.5rem",
                        borderRadius: "4px",
                        color: "var(--text-secondary)",
                      }}
                    >
                      {issue.tool} · {issue.rule_id}
                    </span>
                    <span style={{ fontWeight: 500, color: "var(--text-white)", fontSize: "0.9rem" }}>
                      {issue.message}
                    </span>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: "0.8rem" }}>
                    <span style={{ fontFamily: "var(--font-mono)", fontSize: "0.8rem", color: "var(--accent-blue)" }}>
                      {issue.file}:{issue.line}
                    </span>
                    {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                  </div>
                </div>

                {/* Details Body */}
                {isExpanded && (
                  <div style={{ padding: "1.2rem", borderTop: "1px solid var(--border-color)", display: "flex", flexDirection: "column", gap: "1rem" }}>
                    {/* Explanation */}
                    <div>
                      <div style={{ fontWeight: 600, fontSize: "0.85rem", color: "var(--text-white)", marginBottom: "0.3rem" }}>
                        Why this is a potential issue:
                      </div>
                      <p style={{ fontSize: "0.85rem", color: "var(--text-primary)", lineHeight: 1.5 }}>
                        {issue.explanation || "No explanation generated."}
                      </p>
                    </div>

                    {/* Suggested Fix */}
                    <div style={{ backgroundColor: "rgba(63, 185, 80, 0.1)", borderLeft: "3px solid var(--accent-green)", padding: "0.8rem 1rem", borderRadius: "0 4px 4px 0" }}>
                      <div style={{ fontWeight: 600, fontSize: "0.85rem", color: "var(--accent-green)", marginBottom: "0.2rem" }}>
                        Suggested Fix:
                      </div>
                      <div style={{ fontSize: "0.85rem", color: "var(--text-primary)" }}>
                        {issue.suggested_fix || "Follow official tool guidelines to resolve."}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      ) : (
        <div className="card" style={{ textAlign: "center", padding: "3rem 1rem" }}>
          <CheckCircle size={36} color="var(--accent-green)" style={{ margin: "0 auto 1rem" }} />
          <h4 style={{ color: "var(--text-white)", marginBottom: "0.5rem" }}>No Potential Issues Found</h4>
          <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>
            The linters found no findings matching the filter '{filter}'.
          </p>
        </div>
      )}
    </div>
  );
};
