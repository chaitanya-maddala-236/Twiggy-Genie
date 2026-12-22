# Development Agent Protocol

This file specifies the proposed Manager, Planner, Executioner and Tester governance. It is a written workflow contract. The repository does not currently contain a persistent multi-agent scheduler, shared task database, automated budget ledger or agent recovery service.

## Roles

- Manager retains release approval and resolves priority conflicts.
- High-Level Planner owns milestones, dependency ordering and task allocation.
- Low-Level Planner owns technical architecture and API/MCP contracts.
- Executioner owns only an assigned implementation slice and records changed files.
- Tester independently checks acceptance criteria and reports evidence.

## Task states

`PROPOSED → APPROVED → ASSIGNED → IN_PROGRESS → TESTING → REVIEW → COMPLETED`

Failed review moves to `REWORK`, then returns to `TESTING`. A task cannot enter `COMPLETED` without an acceptance result and reproducible evidence. The Manager approves release milestones.

## Required task record

Each task should record an ID, objective, priority, owner, dependencies, file ownership, acceptance criteria, status, output artifacts, test commands, evidence, reviewer and rework notes. Do not assign overlapping write ownership without an explicit coordination decision.

## Handoff and failure recovery

Executioners provide a concise change summary, files touched, tests run and known gaps. Testers work from acceptance criteria rather than assuming the implementation is correct. On interruption, return the task to `ASSIGNED` or `REWORK` with the latest durable artifact and test state. Secrets and personal tokens are never handoff artifacts.

## Current implementation status

The workflow above is documentation only. Persistent cross-agent state, dependency enforcement, file locks, approval UI, automatic retries and LLM usage budgets remain unimplemented. The current CI workflow independently runs compile checks, pytest and the 40-intent local evaluation.
