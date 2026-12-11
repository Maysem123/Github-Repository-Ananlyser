import React, { useState, useRef, useEffect } from "react";
import { Send, Bot, User, CornerDownLeft, FileText } from "lucide-react";

interface ChatTabProps {
  analysisId: string;
}

interface Message {
  role: "user" | "assistant";
  content: string;
}

export const ChatTab: React.FC<ChatTabProps> = ({ analysisId }) => {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content: "Hello! I have indexed the symbols and code chunks for this repository. Ask any question and I will answer strictly with `file:line` citations.",
    },
  ]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages, isStreaming]);

  const handleSend = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!input.trim() || isStreaming) return;

    const userQuestion = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: userQuestion }]);
    setIsStreaming(true);

    // Placeholder for streaming assistant answer
    setMessages((prev) => [...prev, { role: "assistant", content: "" }]);

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ analysis_id: analysisId, question: userQuestion }),
      });

      if (!response.ok) {
        let detail = `Request failed (HTTP ${response.status}).`;
        try {
          const errJson = await response.json();
          if (errJson.detail) detail = errJson.detail;
        } catch {
          // keep default message
        }
        throw new Error(detail);
      }
      if (!response.body) {
        throw new Error("No response body");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let assistantText = "";
      let buffer = "";

      // Parse Server-Sent Events: events end with a blank line; an event's
      // "data:" lines are joined with newlines. Partial events stay buffered.
      const flushEvents = (final: boolean) => {
        buffer = buffer.replace(/\r\n?/g, "\n");
        const events = buffer.split("\n\n");
        buffer = final ? "" : events.pop() ?? "";
        let changed = false;
        for (const evt of events) {
          const dataLines = evt
            .split("\n")
            .filter((l) => l.startsWith("data:"))
            .map((l) => (l.startsWith("data: ") ? l.slice(6) : l.slice(5)));
          if (dataLines.length === 0) continue;
          assistantText += dataLines.join("\n");
          changed = true;
        }
        if (changed) {
          const text = assistantText;
          setMessages((prev) => {
            const updated = [...prev];
            updated[updated.length - 1] = { role: "assistant", content: text };
            return updated;
          });
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        flushEvents(false);
      }
      buffer += decoder.decode();
      flushEvents(true);
    } catch (err) {
      console.error("Chat streaming error:", err);
      setMessages((prev) => {
        const updated = [...prev];
        updated[updated.length - 1] = {
          role: "assistant",
          content: err instanceof Error && err.message ? `Sorry, the chat failed: ${err.message}` : "Sorry, an error occurred while streaming the answer.",
        };
        return updated;
      });
    } finally {
      setIsStreaming(false);
    }
  };

  // Render text and convert citations (e.g. `path:10-25`) into clickable highlight chips
  const renderFormattedText = (text: string) => {
    const citationRegex = /(`?[\w./\-]+\.\w+:\d+(?:-\d+)?`?)/g;
    const parts = text.split(citationRegex);

    return parts.map((part, i) => {
      if (part.match(/[\w./\-]+\.\w+:\d+(?:-\d+)?/)) {
        const clean = part.replace(/`/g, "");
        return (
          <span key={i} className="citation-chip" title="Click to view file citation">
            <FileText size={12} style={{ display: "inline", marginRight: "3px" }} />
            {clean}
          </span>
        );
      }
      return part;
    });
  };

  return (
    <div className="card chat-window" style={{ padding: 0 }}>
      <div className="chat-messages">
        {messages.map((m, idx) => (
          <div key={idx} className={`chat-bubble ${m.role}`}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", marginBottom: "0.3rem", fontSize: "0.75rem", opacity: 0.7 }}>
              {m.role === "assistant" ? <Bot size={14} /> : <User size={14} />}
              <span>{m.role === "assistant" ? "Repository Assistant" : "You"}</span>
            </div>
            <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.5 }}>
              {m.role === "assistant" ? renderFormattedText(m.content) : m.content}
            </div>
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>

      <form className="chat-input-bar" onSubmit={handleSend}>
        <input
          type="text"
          className="search-input"
          placeholder="Ask a question about this repository (answers cite exact file:lines)..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={isStreaming}
        />
        <button type="submit" className="btn-primary" disabled={isStreaming || !input.trim()}>
          {isStreaming ? "Streaming..." : <Send size={16} />}
        </button>
      </form>
    </div>
  );
};
