# Project Rules & Guidelines

## Security rules (mandatory)
- Never hard-code secrets, API keys, tokens, passwords or license keys. Read them from environment variables or a .env file that is listed in .gitignore.
- Always create .gitignore entries for .env, *.pem, *.key, database files and backups.
- Use parameterised queries only. Never build SQL, shell commands or file paths from raw user input.
- Validate and sanitise all user input on the server side. Escape output in templates.
- Hash passwords with bcrypt or argon2. Never use MD5 or SHA1 for passwords.
- Do not log secrets, tokens or personal data.
- Disable debug mode and verbose error pages in production.
- Enforce authentication and authorisation on every route that returns or changes data.
- Add rate limiting to login and API endpoints.
- Use HTTPS and keep certificate verification enabled.
- Only suggest packages that exist on the official registry. State the exact package name and pin versions.
- If a requirement would force an insecure shortcut, stop and ask instead of doing it.

## Architecture Guidelines
- Multi-tenant data isolation: every query involving customer or business data MUST filter by `tenant_id`.
- Vector search (RAG): always constrain cosine distance and limit top_k to avoid unbounded token consumption.
- Crawler safety: check `is_global` IP (SSRF guard), observe robots.txt, respect crawl delays, and preserve path redirects.
- Prompt injection defence: sanitize untrusted external web text before embedding into system prompt context.
