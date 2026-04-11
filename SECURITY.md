# Security Policy

## Reporting a vulnerability

If you discover a security vulnerability in mcp-searxng, please report it through
[GitHub's private vulnerability reporting](https://github.com/magnus919/mcp-searxng/security/advisories/new).

**Do not open a public issue for security vulnerabilities.**

You should receive an initial response within 72 hours. The maintainer will work with you
to understand the issue, assess its impact, and coordinate a fix and disclosure timeline.

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.1.x   | Yes       |

## Security design

For details on the security architecture (bearer token handling, Origin validation,
rate limiting, query privacy, container hardening), see the
[Threat model](README.md#threat-model) section of the README.
