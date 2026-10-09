# System Multi-Agent Registry

## Purpose
Defines the roles, routing rules, and orchestration architecture for specialized sub-agents operating within this repository workspace.

## System Topology
* **code-reviewer** (`.claude/agents/code-reviewer.md`): Audits files for performance optimizations, security anti-patterns, and styling guidelines.
* **test-writer** (`.claude/agents/test-writer.md`): Automatically generates functional, integration, and unit tests based on structural requirements.

## Delegation & Coordination Routing
1. Code modifications triggered by user requests or agent actions are handed off to `code-reviewer` for quality control before commit stage.
2. New feature implementations or bug fixes automatically flag a task sub-routine routed to `test-writer` to maintain test coverage metrics.
