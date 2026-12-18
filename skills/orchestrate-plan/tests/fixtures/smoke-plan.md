# Calc Plan (smoke fixture)

Minimal 3-step plan for the orchestrate-plan smoke test. Drop into a fresh Python sandbox repo and run `/orchestrate-plan <this file>` to verify end-to-end.

## Steps

### Step 1.1: add(a, b)

<!-- plan-meta:
allowed_paths:
  - "calc/**"
  - "tests/**"
gate_commands:
  lint: "ruff check --fix ."
  type: "pyright"
  test_quick: "pytest tests -q"
  test_full: "pytest -q"
-->

Реализовать `calc.add(a: int, b: int) -> int`. Тест: `add(2, 3) == 5` и коммутативность `add(a, b) == add(b, a)`.

### Step 1.2: multiply(a, b)

<!-- plan-meta:
allowed_paths:
  - "calc/**"
  - "tests/**"
gate_commands:
  lint: "ruff check --fix ."
  type: "pyright"
  test_quick: "pytest tests -q"
  test_full: "pytest -q"
-->

Реализовать `calc.multiply(a: int, b: int) -> int`. Тест: `multiply(3, 4) == 12` и нулевой операнд `multiply(0, x) == 0`.

### Step 1.3: history table

<!-- plan-meta:
allowed_paths:
  - "calc/**"
  - "tests/**"
gate_commands:
  lint: "ruff check --fix ."
  type: "pyright"
  test_quick: "pytest tests -q"
  test_full: "pytest -q"
-->

Хранить историю вычислений в SQLite: schema migration создаёт таблицу `history (op TEXT, a INT, b INT, result INT)`, `calc.record(db, op, a, b, result)` пишет строку. Тест: после `record(db, "add", 2, 3, 5)` в свежей базе ровно одна строка с этими значениями.

## Session Map

- [ ] S1 (~60K) Steps 1.1, 1.2 — **current**
- [ ] S2 (~120K) Steps 1.3
