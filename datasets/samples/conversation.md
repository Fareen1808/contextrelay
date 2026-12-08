User: Build a release dashboard for the Atlas team.
User: Global constraint: never include customer identifiers in exported logs.
User: Use Java 21 for the API.
Assistant: We could use PostgreSQL to store deployment history.
User: Use SQLite for the deployment history.
User: Switch to Java 17 because our runner only supports Java 17.
User: Require JWT authentication for GET /api/releases.
Assistant: The JWT configuration belongs in SecurityConfig.java. The previous token check returned 401 when the authorization header was missing.
User: Reject storing access tokens in localStorage.
User: Deploy with Docker Compose on port 8080.
User: The Docker health endpoint is /health and must respond within 2 seconds.
Assistant: Dashboard.tsx can display the deployment history and release timestamps.
User: Pending: add a Docker healthcheck to compose.yaml.
