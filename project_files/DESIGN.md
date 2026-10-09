# Architecture & System Design Context

## Overview
Captures global architecture principles, high-level components, system flowcharts, and technical boundaries governing this project repository.

## Guiding Principles
* **Modularity First:** Maintain a strict separation of concerns between core logic, interfaces, and agent skills.
* **Context Efficiency:** Ensure project configurations and schema definition files remain compact to conserve context window utilization during operations.
* **Deterministic Contract Enforcement:** Keep functional execution paths highly predictable with comprehensive edge-case handling.

## Component Layout & Boundaries
* `/src`: Application source entry points and core functional definitions.
* `/skills`: Discovered capability extensions that agents leverage to perform complex tool workflows.
* `/.claude`: Environment control tier mapping agent configuration parameters and sub-agent blueprints.
