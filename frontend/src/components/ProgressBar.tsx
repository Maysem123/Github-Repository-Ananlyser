import React from "react";
import { ProgressEvent } from "../types";

interface ProgressBarProps {
  event: ProgressEvent | null;
}

const STAGES = [
  "clone",
  "scan",
  "languages",
  "parse",
  "manifests",
  "graph",
  "lint",
  "summarize",
  "explain",
  "index",
  "done",
];

export const ProgressBar: React.FC<ProgressBarProps> = ({ event }) => {
  if (!event) return null;

  const currentStageIndex = STAGES.indexOf(event.stage);

  return (
    <div className="progress-card">
      <div className="progress-header">
        <span style={{ color: "var(--text-white)" }}>
          {event.status === "failed" ? "Analysis Failed" : event.message}
        </span>
        <span style={{ color: "var(--accent-blue)", fontFamily: "var(--font-mono)" }}>
          {Math.round(event.progress * 100)}%
        </span>
      </div>

      <div className="progress-track">
        <div
          className="progress-fill"
          style={{
            width: `${Math.max(5, event.progress * 100)}%`,
            backgroundColor: event.status === "failed" ? "var(--accent-red)" : undefined,
          }}
        />
      </div>

      <div className="progress-steps">
        {STAGES.map((stg, idx) => {
          const isDone = currentStageIndex > idx || event.stage === "done";
          const isActive = event.stage === stg;
          return (
            <span
              key={stg}
              className={`step-chip ${isActive ? "active" : ""} ${isDone ? "completed" : ""}`}
            >
              {stg}
            </span>
          );
        })}
      </div>
    </div>
  );
};
