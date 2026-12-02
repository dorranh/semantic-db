# Agents

## Development

- Install deps with uv
- Lint and format with ruff
- Typecheck with pyright
- Unit test with pytest
- Where applicable, use hypothesis for PBT
- Use types. Use type aliases, newtypes, etc. where they improve readability.
- All Python code follows the Google style guide
- Keep docs terse and man-style as much as possible.
- Docs must omit unncessary details, especially those such as "function X does Y, ignoring behavior Z" when Z was a transient change during development.
- Do NOT edit top-level docs like the README without explicit approval

## Style

- Keep modules organized with proper bounded contexts
- When generating code, optimize for cognitive load
- Keep public interfaces to a minimum
- Public interfaces should be well documented with docstrings
