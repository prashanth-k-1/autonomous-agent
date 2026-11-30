# Agent report

**Goal:** Research and summarize the top 3 developments in open-source AI agents from the last week (2026-11-23 to 2026-11-30). Cite a source URL for each.

**Confidence:** high

## Summary

Researched recent open-source AI agent developments from November 23 to November 30, 2026 across GitHub, Hugging Face, Hacker News, and PyPI. After handling web search timeouts and empty query results by shifting to simpler queries and direct API queries via Python scripts, the agent verified top releases, licenses, and feature updates for OpenAI Agents SDK, DeepSeek Harness, and NousResearch Hermes Agent.

## Result

### Top 3 Developments in Open-Source AI Agents (November 23–30, 2026)

#### 1. OpenAI Agents SDK Releases `v1.0.0-alpha.2` & `v0.26.0` (Cross-Worker Resumability, Tool Hooks, and Sandbox Hardening)
* **Date:** November 23–24, 2026 (`v1.0.0-alpha.2` on Nov 23; `v0.26.0` on Nov 24)
* **License / Repo:** MIT License (`openai/openai-agents-python`, ~30.9k GitHub stars)
* **Summary:** OpenAI shipped a major preview toward `v1.0.0` alongside a security-focused minor release (`v0.26.0`). `v1.0.0-alpha.2` introduces `ResumableSession` (backed by `ResumableSessionStore` or `RedisSessionStore`) so multi-agent workflows can persist and resume conversations and pending human-in-the-loop approvals across replacement workers—including recovery of pending native Codex `exec_command` and `apply_patch` approvals. It also adds `ToolExecutionConfig` hooks (`prepare_tool_input`, `prepare_tool_output`, `prepare_tool_declaration`), embedded Codex Core `rust-v0.166.0` pre-tool dispatch guards, and opt-in `RunConfig.redact_text` and operation tracing. A day later, `v0.26.0` hardened sandbox execution by rejecting privileged or in-container Docker mounts (`InContainerMountStrategy`), enforcing Realtime output guardrails at turn completion, and requiring explicit named grants (`image_attachments`) for local images in the experimental Codex tool.
* **Source:** https://github.com/openai/openai-agents-python/releases/tag/v1.0.0-alpha.2

---

#### 2. DeepSeek Harness Ships `v0.2.3-alpha.3` with Voice I/O, IM Integration, Office Previews, and an MCP Connectors Hub
* **Date:** November 28, 2026 (`dsh-v0.2.3-alpha.3`)
* **License / Repo:** MIT License (`deepseek-ai/deepseek-harness`, ~289k GitHub stars)
* **Summary:** DeepSeek AI's plugin-first Cordis agent harness (`dsh`) rolled out a broad feature release expanding multimodal, messaging, and tool ecosystems. Key additions include DeepSeek cloud voice-input transcription, an experimental Read Aloud text-to-speech plugin, an experimental Office native desktop preview plugin (with zoom, text selection, and fullscreen slide presentation), and an experimental instant-messaging (IM) plugin allowing users to dispatch agent tasks and receive replies inside direct messages and group chats. The Plugins UI also gained a dedicated **Connectors** tab to install recommended official connectors and add or test custom MCP servers, alongside cross-session Computer Use permission improvements, `apply_patch`-based file editing, optional SQLite session event storage, and a React 19 upgrade for the web and desktop clients.
* **Source:** https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.3-alpha.3

---

#### 3. NousResearch Hermes Agent Releases `v0.23.5` (338-PR Rollup with Session Resume Protocol and Expanded Plugin APIs)
* **Date:** November 28, 2026 (tag `v0.23.5`, release date Nov 27, 2026)
* **License / Repo:** MIT License (`NousResearch/hermes-agent`, ~267k GitHub stars)
* **Summary:** Nous Research's self-improving autonomous agent shipped `v0.23.5`, rolling up 1,262 non-merge commits and 338 merged pull requests since `v0.23.4` (Nov 24). Notable additions include support for the **OSC 7577** program resume protocol in the CLI and TUI, automatic background compaction of idle gateway chats across all routes, and a bounded default-plugins preflight check prior to launching the local gateway across Desktop, Docker, and CLI environments. The release also expands plugin API surfaces (exposing turn origin, session creation context, cron scheduling, and gateway silence helpers), migrates the Solstice provider to the stateless Interactions API, and fixes plugin binding across renamed or removed profiles.
* **Source:** https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.5

## Steps taken

| # | What was done | Tools | Outcome | Why |
|---|---|---|---|---|
| 1 | Attempted web searches to find open-source AI agent release announcements for the target week. | web_search | recovered | Initial search timed out due to system injection and a complex query returned no results; recovered by simplifying queries. |
| 2 | Ran targeted web searches and Python scripts against GitHub API, Hugging Face API, PyPI, and Hacker News Algolia API to gather candidates within 2026-11-23 to 2026-11-30. | web_search, run_python | success | APIs provided verified timestamps, star counts, and exact version tags for recent open-source agent releases. |
| 3 | Fetched release notes and repo details via fetch_url and Python scripts to confirm licenses, publication dates, and feature changelogs. | fetch_url, run_python | success | Authoritative primary sources were needed to confirm open-source status, technical details, and release timing. |
| 4 | Filtered candidates outside the target date range or lacking open-source status, ranking the top 3 by impact and community interest. | run_python | success | To select the three most significant developments as specified in the goal. |
| 5 | Synthesized the verified details into Markdown summaries paired with direct primary source URLs. | - | success | To present the final deliverable clearly to the user. |

## Issues and recoveries

- **Initial web_search call timed out after 15 seconds across 3 retries due to an injected failure.** — Retried with a simpler search query ('open source AI agent releases November 2024') and supplemented search with direct API requests via Python.
- **Multi-operator search query returned no results ('ValueError: No results for ...').** — Switched to concise 3-5 word queries and queried PyPI, GitHub, and Hugging Face APIs directly using Python scripts.

## Sources

- https://github.com/openai/openai-agents-python/releases/tag/v1.0.0-alpha.2
- https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.2.3-alpha.3
- https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.5

## Limitations

- Web search tool encountered temporary timeouts and strict query constraints, requiring programmatically checking platform APIs directly via Python.
