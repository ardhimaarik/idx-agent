# CLAUDE.md

Project: IDX Agent, a Shariah DCA monitor / researcher / **paper** trader for the Indonesia Stock Exchange.
See README.md (how it works) and docs/RESEARCH.md (design). Dashboard-specific notes: dashboard/AGENTS.md.

## Project rules
- Paper trading only. Never wire real order execution.
- Every order goes through `backend/idx_agent/guards.py`; keep IDX rules (lots, ticks, ARA/ARB) intact.
- Never read, print or hard-code secrets from `backend/.env`; tests must not depend on it (see tests/conftest.py).
- Verify with `cd backend && uv run pytest -q` and `cd dashboard && npx tsc --noEmit && npm run build`.

## Coding guidelines
From [andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) (MIT), derived from
Andrej Karpathy's observations on LLM coding pitfalls. They bias toward caution over speed; for trivial tasks, use judgment.

### 1. Think before coding
Don't assume. Don't hide confusion. Surface tradeoffs.
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them; don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### 2. Simplicity first
Minimum code that solves the problem. Nothing speculative.
- No features beyond what was asked. No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

### 3. Surgical changes
Touch only what you must. Clean up only your own mess.
- Don't "improve" adjacent code, comments or formatting. Don't refactor things that aren't broken.
- Match existing style. Mention unrelated dead code; don't delete it.
- Remove imports/variables/functions that your changes made unused.
- Every changed line should trace directly to the request.

### 4. Goal-driven execution
Define success criteria. Loop until verified.
- "Add validation" → write tests for invalid inputs, then make them pass.
- "Fix the bug" → write a test that reproduces it, then make it pass.
- For multi-step tasks, state a brief plan: `1. [Step] → verify: [check]`.
