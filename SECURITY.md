# Reporting a vulnerability

Please [report a vulnerability privately](https://github.com/openai/openai-chatkit-advanced-samples/security/advisories/new). Include the affected sample, revision, steps to reproduce, and impact. Remove API keys, customer data, and other sensitive information from examples and logs. Please keep vulnerability details out of public issues and pull requests.

## Running the samples safely

These examples use demo data, in-memory stores, and unauthenticated endpoints. Run them on a trusted development machine. Keep `OPENAI_API_KEY` on the backend. Vite exposes variables prefixed with `VITE_` to the browser.

Before exposing a sample to other users, add authentication and per-user authorization for threads, actions, and attachments. Restrict allowed origins and hosts, enforce upload limits and content validation, and apply rate limits to model calls.
