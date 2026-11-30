# Security policy

Report vulnerabilities privately through GitHub Security Advisories. Do not publish credentials or exploit details in public issues.

Security invariants:
- Remote discovery/probing is opt-in.
- Consultive commands do not initialize or write the registry.
- Credentials are redacted before output or persistence.
- External agent-runtime configuration is outside this project's read/write boundary.
- Tests use mocked transports only.
