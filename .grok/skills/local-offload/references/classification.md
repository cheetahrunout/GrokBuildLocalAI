# grok vs local

If unsure, Grok keeps the task.

## Local (easy)

- Tests for code that already exists, given signatures and expected behavior
- Boilerplate copied from a neighboring file (DTOs, serializers, simple CRUD)
- CSS or a simple UI component that matches an existing one
- Docs, comments, changelogs
- Mechanical edits inside claimed files (fill in a schema, rename in one file)
- Config / CI YAML that copies a known pattern in this repo

Each local task must name a small, exclusive `claimed_files` list. Prefer 1–3 files.

## Grok (hard)

- Architecture, new subsystems, public APIs
- Subtle bugs, concurrency, security, auth
- Cross-cutting refactors
- Test infrastructure other tests depend on
- Anything that overlaps an in-flight local claim
- Anything unclear, or that needs web search
