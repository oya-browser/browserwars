<!-- Private reporting and data handling for contributors and benchmark operators. -->
# Security policy

Report suspected security problems through [GitHub private vulnerability reporting](https://github.com/oya-browser/browserwars/security/advisories/new). Include the affected revision, impact and minimal steps using synthetic data. Do not open a public issue with sensitive details.

Only the current `main` branch receives fixes. The published report works without secrets. Use dedicated accounts and spending limits for optional live studies. Store credentials in `bench/hosts/.env`. Treat raw evidence, temporary browser URLs, headers, traces and recordings as private.

If a credential is disclosed, revoke it at the provider and notify the maintainers privately. Removing a file from the latest commit does not revoke access.
