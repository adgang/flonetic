# AGENTS.md

## Goal

The selected product name is Flonetic.

The selected product direction is a data flow agent.

Do not choose the final app architecture without the user's direction.

## Code Structure

Use two top-level language folders:

```text
js/
  packages/
    apps/
    libs/

python/
  packages/
    apps/
    libs/
```

Use `js/packages/apps/` for runnable JavaScript or TypeScript applications.

Use `js/packages/libs/` for reusable JavaScript or TypeScript libraries.

Use `python/packages/apps/` for runnable Python applications.

Use `python/packages/libs/` for reusable Python libraries.

Do not create additional top-level source folders such as `apps/`, `packages/`, or `services/`.

## Tooling

Use `pnpm` for JavaScript package management.

Use `uv` for Python package management.

Use `nx` for workspace task orchestration.

Use `prettier` for formatting.

Keep root configuration minimal until the first concrete use case is selected.

## Naming

Use `Flonetic` as the product name.

Use `flonetic` for package, project, and repository identifiers.

## Product Direction

Flonetic is a data flow agent.

The core idea is that a user can describe where data should go, and the agent helps plan, inspect, move, validate, or explain that movement.

Do not narrow this into a specific source, destination, dashboard, or workflow until the user selects the first use case.
