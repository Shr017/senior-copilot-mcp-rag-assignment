## Summary

<!-- What this change does, in two or three sentences. -->

## Scope

<!-- Components touched. What is deliberately left out. -->

## Architecture changes

<!-- New modules, changed boundaries, changed contracts. "None" if none. -->

## MCP tools added or changed

<!-- Server, tool, kind (read or write), and a link to its catalogue entry. -->

## RAG workflow added or changed

<!-- Corpus, ingestion, retrieval, citations, injection defences. -->

## Screenshots

<!-- GUI changes: discovery view, execution trace, evidence panel. -->

## Test evidence

<!-- Commands run and their result, for example:
     uv run pytest            -> N passed
     uv run mypy              -> no issues
     npm test -- --run        -> N passed -->

## Design decisions

<!-- Choices made and alternatives rejected. Link docs/design-decisions.md. -->

## Known limitations

<!-- What does not work yet, or was not verified. -->

## Review checklist

- [ ] Formatting, linting and type checking pass
- [ ] New behaviour has tests, including the error path
- [ ] The copilot reaches source systems only through MCP tools
- [ ] Write operations require a signed approval
- [ ] No secret in code, logs, test data or documentation
- [ ] `docs/mcp-tool-catalog.md` regenerated if a tool changed
- [ ] README and docs updated
