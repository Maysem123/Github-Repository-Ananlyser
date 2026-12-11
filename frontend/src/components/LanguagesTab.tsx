import React from "react";
import { AnalysisResult } from "../types";
import { PieChart } from "lucide-react";

interface LanguagesTabProps {
  data: AnalysisResult;
}

const LANG_COLORS: Record<string, string> = {
  Python: "#3572A5",
  JavaScript: "#f1e05a",
  TypeScript: "#3178c6",
  "JavaScript (JSX)": "#e34c26",
  "TypeScript (TSX)": "#2b7489",
  HTML: "#e34c26",
  CSS: "#563d7c",
  Markdown: "#083fa1",
  TOML: "#9c4221",
  YAML: "#cb171e",
  Rust: "#dea584",
  Go: "#00ADD8",
  Other: "#8b949e",
};

export const LanguagesTab: React.FC<LanguagesTabProps> = ({ data }) => {
  const { languages } = data;
  const totalLoc = languages.reduce((sum, l) => sum + l.loc, 0);

  return (
    <div>
      <div className="card">
        <h3 className="card-title">
          <PieChart size={18} color="var(--accent-blue)" />
          Language Distribution
        </h3>

        {/* Visual Bar */}
        <div
          style={{
            display: "flex",
            height: "12px",
            borderRadius: "6px",
            overflow: "hidden",
            marginBottom: "1.5rem",
          }}
        >
          {languages.map((l) => (
            <div
              key={l.name}
              style={{
                width: `${l.percent}%`,
                backgroundColor: LANG_COLORS[l.name] || "#8b949e",
              }}
              title={`${l.name}: ${l.percent}%`}
            />
          ))}
        </div>

        {/* Table */}
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.9rem" }}>
          <thead>
            <tr style={{ borderBottom: "1px solid var(--border-color)", textAlign: "left", color: "var(--text-secondary)" }}>
              <th style={{ padding: "0.75rem 0.5rem" }}>Language</th>
              <th style={{ padding: "0.75rem 0.5rem", textAlign: "right" }}>Files</th>
              <th style={{ padding: "0.75rem 0.5rem", textAlign: "right" }}>Lines of Code</th>
              <th style={{ padding: "0.75rem 0.5rem", textAlign: "right" }}>Percentage</th>
            </tr>
          </thead>
          <tbody>
            {languages.map((l) => (
              <tr key={l.name} style={{ borderBottom: "1px solid var(--bg-tertiary)" }}>
                <td style={{ padding: "0.75rem 0.5rem", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                  <span
                    style={{
                      width: "10px",
                      height: "10px",
                      borderRadius: "50%",
                      backgroundColor: LANG_COLORS[l.name] || "#8b949e",
                    }}
                  />
                  <span style={{ fontWeight: 500, color: "var(--text-white)" }}>{l.name}</span>
                </td>
                <td style={{ padding: "0.75rem 0.5rem", textAlign: "right", fontFamily: "var(--font-mono)" }}>
                  {l.files}
                </td>
                <td style={{ padding: "0.75rem 0.5rem", textAlign: "right", fontFamily: "var(--font-mono)" }}>
                  {l.loc.toLocaleString()}
                </td>
                <td style={{ padding: "0.75rem 0.5rem", textAlign: "right", fontFamily: "var(--font-mono)", fontWeight: 600, color: "var(--accent-blue)" }}>
                  {l.percent.toFixed(1)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
