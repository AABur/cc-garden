# Token-engineering levers

Prompt caching (5m=1.25x / 1h=2x write, read 0.025x-0.1x by model; per-model cacheable minimum),
context editing / proactive `/compact` (Claude Code auto-compacts near 400k by default), per-subagent
model selection, tool-search vs full MCP schema loading, `effort` parameter
(the default differs by model), subagent fan-out multiplier, `.claudeignore`,
plan-mode, `@file` vs pasted blobs. See spec for sourcing.
