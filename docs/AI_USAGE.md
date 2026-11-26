# Use of AI tools

The subject asks for transparency about AI use. This file is the record; keep it up to date.

## Tool

Claude (Anthropic), used as a coding assistant from the editor (Claude Code).

## What was generated with AI assistance

| Area | AI contribution | Human responsibility |
|---|---|---|
| Project plan and stack choice | proposed a plan and options with trade-offs | chose FastAPI + PostgreSQL + Redis + Flutter; must be able to defend each choice (ARCHITECTURE.md, API.md) |
| Back-end code (auth, profiles, friends, events, playlists, delegation, realtime) | first implementation and tests | review every module, understand the concurrency design, adapt edge cases |
| Concurrency design (vote constraints, fractional indexing, row locks) | proposed and implemented | must be explained at the defense: see ARCHITECTURE.md § Concurrency |
| Load tests and the performance fixes they triggered | wrote Locust scenarios, analysed failures, fixed them | rerun on the defense machine, read and explain the numbers |
| Documentation in `docs/` | drafted | reviewed and corrected |
| Mobile app (Flutter) | first implementation | test on real devices, configure Google/Facebook apps |

## Rules we follow

* Nothing is merged that a team member cannot explain line by line.
* Tests run against a real PostgreSQL and Redis, not mocks, so the concurrency claims are
  actually exercised.
* The load test surfaced real bugs that the unit tests missed (see LOADTEST.md): AI output is
  verified by measurement, not trusted.
* Secrets are never pasted into an AI tool.
