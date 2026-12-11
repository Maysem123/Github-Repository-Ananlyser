export interface RepoMetadata {
  url: string;
  owner: string;
  name: string;
  commit_sha: string;
  analyzed_at: string;
}

export interface LanguageStat {
  name: string;
  files: number;
  loc: number;
  percent: number;
}

export interface TreeNode {
  name: string;
  type: "dir" | "file";
  path: string;
  children: TreeNode[];
}

export interface GraphNode {
  id: string;
  path: string;
  language: string;
  in_degree: number;
}

export interface GraphEdge {
  source: string;
  target: string;
}

export interface ImportGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface ArchitectureInfo {
  tree: TreeNode;
  entry_points: string[];
  import_graph: ImportGraph;
  mermaid: string;
}

export interface DependencyItem {
  name: string;
  version: string;
  ecosystem: string;
  source_file: string;
}

export interface StackInfo {
  frameworks: string[];
  package_managers: string[];
  dependencies: DependencyItem[];
}

export interface FolderExplanation {
  path: string;
  explanation: string;
}

export interface FileSummary {
  path: string;
  summary: string;
}

export interface RepoSummary {
  purpose: string;
  tech_stack_overview: string;
  folder_explanations: FolderExplanation[];
  key_files: FileSummary[];
}

export interface SetupGuide {
  prerequisites: string[];
  steps: string[];
  run_commands: string[];
  source_files: string[];
}

export interface IssueItem {
  id: string;
  tool: "ruff" | "bandit" | "eslint";
  rule_id: string;
  severity: "low" | "medium" | "high";
  file: string;
  line: number;
  message: string;
  explanation: string;
  suggested_fix: string;
}

export interface AnalysisStats {
  files_scanned: number;
  files_summarized: number;
  duration_seconds: number;
}

export interface AnalysisResult {
  repo: RepoMetadata;
  languages: LanguageStat[];
  architecture: ArchitectureInfo;
  stack: StackInfo;
  summary: RepoSummary;
  setup_guide: SetupGuide;
  issues: IssueItem[];
  warnings: string[];
  stats: AnalysisStats;
}

export interface ProgressEvent {
  job_id: string;
  stage: string;
  status: "queued" | "running" | "completed" | "failed";
  message: string;
  progress: number;
  analysis_id?: string;
  error?: string;
}
