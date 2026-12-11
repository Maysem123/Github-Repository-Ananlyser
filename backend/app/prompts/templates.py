"""Prompts for LLM summarization, setup guide extraction, and issue explanation.

Rules:
- State the task in one sentence.
- Include only the given excerpt.
- Forbid guessing ("If the excerpt does not show it, say 'not shown'").
- Cap the output length.
"""

FILE_SUMMARY_PROMPT = """\
Summarize the primary purpose and responsibilities of '{file_path}' in 2-3 concise sentences based strictly on the excerpt below.
If the excerpt does not show enough information, say 'Purpose not shown in excerpt'.
Do not guess or assume functionality beyond what is shown. Keep under 100 words.

File: {file_path}
```
{content_excerpt}
```
"""

REPO_PURPOSE_PROMPT = """\
Determine the project purpose and high-level tech stack overview based strictly on the provided repository README and manifest summaries.
Return a valid JSON object with exactly two keys:
- "purpose": 2-3 sentences describing what the repository does and its goal.
- "tech_stack_overview": 1-2 sentences describing the core technologies and frameworks used.

If the information is not shown, write "not shown". Never invent or guess details.

Excerpts:
{context_excerpts}
"""

FOLDER_EXPLANATION_PROMPT = """\
Explain the purpose of folder '{folder_path}' in exactly one sentence based on the files listed inside it.
If the purpose is not evident, state 'Contains source files for {folder_path}'. Do not guess.

Folder: {folder_path}
Files:
{file_list}
"""

SETUP_GUIDE_PROMPT = """\
Extract setup prerequisites, installation steps, and run commands strictly from the provided README and manifest excerpts.
Return a valid JSON object with exactly four keys:
- "prerequisites": list of required software/tools explicitly mentioned (or ["not shown"])
- "steps": list of installation or configuration steps explicitly mentioned (or ["not shown"])
- "run_commands": list of execution commands explicitly mentioned (or ["not shown"])
- "source_files": list of file paths where instructions were found

Never invent or hallucinate commands or steps not present in the excerpts. If a section is absent, set it to ["not shown"].

Excerpts:
{context_excerpts}
"""

ISSUE_EXPLANATION_PROMPT = """\
Explain this potential code issue reported by {tool} and provide a suggested fix based strictly on the code context.
Return a valid JSON object with exactly two keys:
- "explanation": 1-2 sentences explaining the potential issue identified by rule {rule_id}.
- "suggested_fix": 1-2 sentences describing the recommended fix or refactoring.

If the excerpt does not show enough context, state 'Context not shown in excerpt'. Do not guess.

Tool: {tool}
Rule ID: {rule_id}
Message: {message}
File: {file}:{line}

Code Context:
```
{code_context}
```
"""
