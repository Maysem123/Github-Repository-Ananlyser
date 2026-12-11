import React, { useEffect, useRef } from "react";
import mermaid from "mermaid";

mermaid.initialize({
  startOnLoad: false,
  theme: "dark",
  securityLevel: "antiscript",
  fontFamily: "Inter, sans-serif",
});

interface MermaidViewerProps {
  chart: string;
}

export const MermaidViewer: React.FC<MermaidViewerProps> = ({ chart }) => {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!chart || !containerRef.current) return;
    const id = `mermaid-${Math.random().toString(36).substr(2, 9)}`;

    mermaid
      .render(id, chart)
      .then(({ svg }) => {
        if (containerRef.current) {
          containerRef.current.innerHTML = svg;
        }
      })
      .catch((err) => {
        console.error("Mermaid render error:", err);
        if (containerRef.current) {
          containerRef.current.innerHTML = `<pre class="mermaid-error">Could not render diagram\n${chart}</pre>`;
        }
      });
  }, [chart]);

  return (
    <div
      ref={containerRef}
      style={{
        overflowX: "auto",
        backgroundColor: "var(--bg-primary)",
        padding: "1.5rem",
        borderRadius: "6px",
        border: "1px solid var(--border-color)",
        minHeight: "150px",
      }}
    />
  );
};
