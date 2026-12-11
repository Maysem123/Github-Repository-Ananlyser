import React, { useState } from "react";
import { Navbar } from "./components/Navbar";
import { ProgressBar } from "./components/ProgressBar";
import { OverviewTab } from "./components/OverviewTab";
import { ArchitectureTab } from "./components/ArchitectureTab";
import { LanguagesTab } from "./components/LanguagesTab";
import { SetupTab } from "./components/SetupTab";
import { IssuesTab } from "./components/IssuesTab";
import { ChatTab } from "./components/ChatTab";
import { AnalysisResult, ProgressEvent } from "./types";
import {
  FileCode2,
  GitBranch,
  Layers,
  Terminal,
  AlertTriangle,
  MessageSquare,
  AlertCircle,
  Clock,
} from "lucide-react";
import "./App.css";

type TabType = "overview" | "architecture" | "languages" | "setup" | "issues" | "chat";

export const App: React.FC = () => {
  const [url, setUrl] = useState("https://github.com/octocat/Spoon-Knife");
  const [isLoading, setIsLoading] = useState(false);
  const [progressEvent, setProgressEvent] = useState<ProgressEvent | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [activeTab, setActiveTab] = useState<TabType>("overview");
  const [error, setError] = useState<string | null>(null);
  const [analysisId, setAnalysisId] = useState<string | null>(null);

  const startAnalysis = async () => {
    if (!url.trim()) return;

    setIsLoading(true);
    setError(null);
    setAnalysisId(null);
    setProgressEvent({
      job_id: "",
      stage: "clone",
      status: "queued",
      message: "Initiating analysis request...",
      progress: 0.02,
    });

    try {
      const resp = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: url.trim() }),
      });

      if (!resp.ok) {
        const errJson = await resp.json();
        throw new Error(errJson.detail || "Failed to start analysis");
      }

      const { job_id } = await resp.json();

      // Listen to SSE events
      const eventSource = new EventSource(`/api/jobs/${job_id}/events`);

      const handleEventPayload = async (payload: ProgressEvent) => {
        setProgressEvent(payload);

        if (payload.status === "completed" && payload.analysis_id) {
          eventSource.close();
          clearInterval(pollTimer);
          setAnalysisId(payload.analysis_id);
          const resResp = await fetch(`/api/analyses/${payload.analysis_id}`);
          const resultData: AnalysisResult = await resResp.json();
          setAnalysis(resultData);
          setIsLoading(false);
        } else if (payload.status === "failed") {
          eventSource.close();
          clearInterval(pollTimer);
          setError(payload.message || "Analysis failed.");
          setIsLoading(false);
        }
      };

      const handleRawMessage = (event: MessageEvent) => {
        try {
          const payload: ProgressEvent = JSON.parse(event.data);
          handleEventPayload(payload);
        } catch (e) {
          console.error("Error parsing SSE event:", e);
        }
      };

      eventSource.onmessage = handleRawMessage;
      eventSource.addEventListener("message", handleRawMessage);
      eventSource.addEventListener("progress", handleRawMessage);

      // Fallback polling every 1.5s to ensure fast-cached or edge cases never hang
      const pollTimer = setInterval(async () => {
        try {
          const jobRes = await fetch(`/api/jobs/${job_id}`);
          if (jobRes.ok) {
            const jobData = await jobRes.json();
            if (jobData.status === "completed" && jobData.analysis_id) {
              clearInterval(pollTimer);
              eventSource.close();
              setAnalysisId(jobData.analysis_id);
              const resResp = await fetch(`/api/analyses/${jobData.analysis_id}`);
              const resultData: AnalysisResult = await resResp.json();
              setAnalysis(resultData);
              setIsLoading(false);
            } else if (jobData.status === "failed") {
              clearInterval(pollTimer);
              eventSource.close();
              setError(jobData.message || "Analysis failed.");
              setIsLoading(false);
            }
          }
        } catch (e) {
          // Ignore polling errors
        }
      }, 1500);

      eventSource.onerror = () => {
        // SSE connection dropped; polling timer will handle completion
      };
    } catch (err: any) {
      console.error(err);
      setError(err.message || "An error occurred.");
      setIsLoading(false);
    }
  };

  return (
    <div>
      <Navbar url={url} setUrl={setUrl} onAnalyze={startAnalysis} isLoading={isLoading} />

      <main className="container">
        {/* Error message */}
        {error && (
          <div
            style={{
              backgroundColor: "rgba(248, 81, 73, 0.1)",
              border: "1px solid var(--accent-red)",
              padding: "1rem",
              borderRadius: "6px",
              color: "var(--accent-red)",
              marginBottom: "1.5rem",
              display: "flex",
              alignItems: "center",
              gap: "0.5rem",
            }}
          >
            <AlertCircle size={18} />
            <span>{error}</span>
          </div>
        )}

        {/* Live SSE progress bar */}
        {isLoading && <ProgressBar event={progressEvent} />}

        {/* Loaded Analysis View */}
        {analysis ? (
          <div>
            {/* Repo Header */}
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                marginBottom: "1.5rem",
                gap: "1rem",
              }}
            >
              <div>
                <h1 style={{ fontSize: "1.6rem", fontWeight: 700, color: "var(--text-white)", display: "flex", alignItems: "center", gap: "0.5rem" }}>
                  <GitBranch size={24} color="var(--accent-blue)" />
                  {analysis.repo.owner} / {analysis.repo.name}
                </h1>
                <span style={{ fontSize: "0.85rem", color: "var(--text-secondary)", fontFamily: "var(--font-mono)" }}>
                  Commit {analysis.repo.commit_sha.slice(0, 10)} · Analyzed at {new Date(analysis.repo.analyzed_at).toLocaleString()}
                </span>
              </div>

              <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
                <span className="badge" style={{ background: "var(--bg-secondary)", border: "1px solid var(--border-color)", color: "var(--text-secondary)" }}>
                  <Clock size={12} style={{ display: "inline", marginRight: "4px" }} />
                  {analysis.stats.duration_seconds.toFixed(2)}s analysis
                </span>
                <span className="badge" style={{ background: "rgba(63, 185, 80, 0.15)", color: "var(--accent-green)", border: "1px solid rgba(63, 185, 80, 0.4)" }}>
                  {analysis.stats.files_scanned} files
                </span>
              </div>
            </div>

            {/* Warnings Box if any */}
            {analysis.warnings.length > 0 && (
              <div className="warning-box">
                <div style={{ fontWeight: 600, color: "var(--accent-yellow)", marginBottom: "0.25rem" }}>
                  Analysis Notices & Warnings:
                </div>
                <ul style={{ paddingLeft: "1.2rem", margin: 0 }}>
                  {analysis.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            {/* Navigation Tabs */}
            <nav className="tabs-nav">
              <button
                className={`tab-btn ${activeTab === "overview" ? "active" : ""}`}
                onClick={() => setActiveTab("overview")}
              >
                <Layers size={16} />
                Overview
              </button>
              <button
                className={`tab-btn ${activeTab === "architecture" ? "active" : ""}`}
                onClick={() => setActiveTab("architecture")}
              >
                <GitBranch size={16} />
                Architecture
              </button>
              <button
                className={`tab-btn ${activeTab === "languages" ? "active" : ""}`}
                onClick={() => setActiveTab("languages")}
              >
                <FileCode2 size={16} />
                Languages
                <span className="tab-badge">{analysis.languages.length}</span>
              </button>
              <button
                className={`tab-btn ${activeTab === "setup" ? "active" : ""}`}
                onClick={() => setActiveTab("setup")}
              >
                <Terminal size={16} />
                Setup & Stack
              </button>
              <button
                className={`tab-btn ${activeTab === "issues" ? "active" : ""}`}
                onClick={() => setActiveTab("issues")}
              >
                <AlertTriangle size={16} />
                Potential Issues
                <span className="tab-badge" style={{ backgroundColor: analysis.issues.length > 0 ? "rgba(248, 81, 73, 0.3)" : undefined }}>
                  {analysis.issues.length}
                </span>
              </button>
              <button
                className={`tab-btn ${activeTab === "chat" ? "active" : ""}`}
                onClick={() => setActiveTab("chat")}
              >
                <MessageSquare size={16} />
                Codebase Chat
              </button>
            </nav>

            {/* Tab Contents */}
            {activeTab === "overview" && <OverviewTab data={analysis} />}
            {activeTab === "architecture" && <ArchitectureTab data={analysis} />}
            {activeTab === "languages" && <LanguagesTab data={analysis} />}
            {activeTab === "setup" && <SetupTab data={analysis} />}
            {activeTab === "issues" && <IssuesTab data={analysis} />}
            {activeTab === "chat" && <ChatTab analysisId={analysisId ?? ""} />}
          </div>
        ) : (
          !isLoading && (
            <div className="card" style={{ textAlign: "center", padding: "4rem 2rem", marginTop: "2rem" }}>
              <GitBranch size={48} color="var(--accent-blue)" style={{ margin: "0 auto 1.5rem", opacity: 0.8 }} />
              <h2 style={{ color: "var(--text-white)", marginBottom: "0.75rem" }}>
                Analyze Any Public GitHub Repository
              </h2>
              <p style={{ color: "var(--text-secondary)", maxWidth: "550px", margin: "0 auto 2rem", fontSize: "0.95rem" }}>
                Enter any public GitHub URL above to generate a deterministic breakdown of languages, AST symbols,
                module import graphs, static analysis findings, and retrieval-first chat with citations.
              </p>
              <button
                className="btn-primary"
                style={{ margin: "0 auto", padding: "0.7rem 1.5rem" }}
                onClick={startAnalysis}
              >
                Analyze Sample Repository
              </button>
            </div>
          )
        )}
      </main>
    </div>
  );
};
