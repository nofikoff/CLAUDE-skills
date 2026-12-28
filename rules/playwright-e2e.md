---
paths:
  - "**/playwright.config.*"
  - "**/e2e/**"
  - "**/*.e2e.*"
---

## Playwright e2e: requests held in the test's own route handler

**A request held in a `page.route` / `context.route` handler never leaves the browser**: no server log line, no `OPTIONS` either. When the handler's state is per worker (a rate budget, a queue), the hold outlives the browser context, so the next test stalls too.

- A wait after a step whose calls pass such a handler is the handler's longest hold plus the answer, never a round 30 s.
- "Nothing reached the server" sends me to the route handlers first, before the backend or the edge: a budget route has held one call for almost a minute, which looks exactly like a network fault.
