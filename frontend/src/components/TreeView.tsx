import React, { useState } from "react";
import { TreeNode } from "../types";
import { Folder, FileCode, ChevronRight, ChevronDown } from "lucide-react";

interface TreeViewProps {
  node: TreeNode;
  level?: number;
}

export const TreeView: React.FC<TreeViewProps> = ({ node, level = 0 }) => {
  const [isOpen, setIsOpen] = useState(level < 2);
  const isDir = node.type === "dir";

  return (
    <div style={{ marginLeft: `${level * 16}px`, fontSize: "0.85rem" }}>
      <div
        onClick={() => isDir && setIsOpen(!isOpen)}
        style={{
          display: "flex",
          alignItems: "center",
          gap: "0.4rem",
          padding: "0.25rem 0.4rem",
          borderRadius: "4px",
          cursor: isDir ? "pointer" : "default",
          userSelect: "none",
        }}
        onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = "var(--bg-tertiary)")}
        onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = "transparent")}
      >
        {isDir ? (
          <>
            {isOpen ? <ChevronDown size={14} color="var(--text-secondary)" /> : <ChevronRight size={14} color="var(--text-secondary)" />}
            <Folder size={15} color="var(--accent-yellow)" />
          </>
        ) : (
          <>
            <span style={{ width: 14 }} />
            <FileCode size={15} color="var(--accent-blue)" />
          </>
        )}
        <span style={{ color: isDir ? "var(--text-white)" : "var(--text-primary)", fontFamily: "var(--font-mono)" }}>
          {node.name}
        </span>
      </div>

      {isDir && isOpen && node.children && (
        <div>
          {node.children.map((child, idx) => (
            <TreeView key={`${child.path}-${idx}`} node={child} level={level + 1} />
          ))}
        </div>
      )}
    </div>
  );
};
