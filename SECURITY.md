# Reporting a vulnerability

Please [report a vulnerability privately](https://github.com/openai/openai-chatkit-advanced-samples/security/advisories/new). Include the affected sample, revision, steps to reproduce, and impact. Remove API keys, customer data, and other sensitive information from examples and logs. Please keep vulnerability details out of public issues and pull requests.

## Running the samples safely

Use these examples on a trusted development machine with fictional data. Keep `OPENAI_API_KEY` on the backend. Vite exposes `VITE_` variables to the browser.

The single-process [session helper](shared/chatkit_sample/sessions.py) uses a random, HttpOnly, SameSite=Strict cookie for each demo. It sets Secure over HTTPS. Anyone with the cookie can use the session. Cookies are shared across ports on the same host, so run only trusted local services. The backend accepts localhost, 127.0.0.1 and IPv6 loopback, checks browser origins and leaves cross-origin access disabled.

Each process holds up to 32 browser sessions. A new session receives HTTP 503 at capacity. Idle sessions are discarded on a subsequent request after one hour. A backend restart drops all sessions, including files and application state. The samples disable Agents SDK tracing and request `store=False` for Responses. Deleting local history does not erase data already sent to an API or a browser. Review [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data/) before using sensitive inputs.

## Before deployment

- Authenticate users and check their permissions on every read, write, tool call and download. Replace process memory with storage scoped to the authenticated user and tenant. Use transactions for related writes and include all workers in expiry and revocation.
- Serve the app and API on a dedicated HTTPS origin. Configure trusted hosts, proxy headers, origin checks, secure cookies and CSRF protection for your deployment. A ChatKit domain key is public and does not authenticate users.
- Apply request, storage, concurrency, rate and model spending limits. Isolate file storage, check formats, scan uploads as appropriate and enforce data retention and deletion policies.
- Keep secrets in server-side configuration. Review logs, tracing, error reporting and browser telemetry for sensitive data.
