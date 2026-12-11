# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in XYplane, please avoid opening a public issue with exploit details. Instead:

1. Use GitHub's private vulnerability reporting on `https://github.com/bokchoichalie/XYplane/security/advisories/new` (if enabled), or
2. Open a minimal issue on [GitHub Issues](https://github.com/bokchoichalie/XYplane/issues) requesting private contact without posting sensitive details.

## Security Design Notes

- **Assistant API Keys**: API keys entered in `Assistant` / `Settings` are kept in memory for the current session only and are never written to `.xyp` files or `QSettings`.
- **External MCP Server**: The optional local MCP server binds strictly to loopback (`127.0.0.1`), uses a per-session random Bearer token, and routes mutating or save/export actions through XYplane's approval card.
- **Formulas**: Worksheet `F(x)=` expressions are parsed via `ast` with an explicit allowlist of safe mathematical functions rather than Python `eval()`.
