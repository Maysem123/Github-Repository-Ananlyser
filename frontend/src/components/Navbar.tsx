import React from "react";
import { GitBranch, Search, Loader2 } from "lucide-react";

interface NavbarProps {
  url: string;
  setUrl: (url: string) => void;
  onAnalyze: () => void;
  isLoading: boolean;
}

export const Navbar: React.FC<NavbarProps> = ({ url, setUrl, onAnalyze, isLoading }) => {
  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (url.trim()) {
      onAnalyze();
    }
  };

  const handleSelectExample = (exampleUrl: string) => {
    setUrl(exampleUrl);
  };

  return (
    <header className="app-header">
      <div className="brand">
        <GitBranch size={24} />
        <span>Repo Analyzer</span>
      </div>

      <form className="search-form" onSubmit={handleSubmit}>
        <div className="search-input-wrapper">
          <Search size={16} className="search-icon" />
          <input
            type="text"
            className="search-input"
            placeholder="Paste public GitHub repository URL (e.g. https://github.com/pallets/click)"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            disabled={isLoading}
          />
        </div>
        <button type="submit" className="btn-primary" disabled={isLoading || !url.trim()}>
          {isLoading ? <Loader2 size={16} className="spin" /> : "Analyze"}
        </button>
      </form>

      <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
        <span style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>Quick:</span>
        <button
          className="badge"
          style={{ background: "var(--bg-tertiary)", color: "var(--text-primary)", border: "1px solid var(--border-color)", cursor: "pointer" }}
          onClick={() => handleSelectExample("https://github.com/octocat/Spoon-Knife")}
          type="button"
        >
          Spoon-Knife
        </button>
        <button
          className="badge"
          style={{ background: "var(--bg-tertiary)", color: "var(--text-primary)", border: "1px solid var(--border-color)", cursor: "pointer" }}
          onClick={() => handleSelectExample("https://github.com/pallets/click")}
          type="button"
        >
          click
        </button>
      </div>
    </header>
  );
};
