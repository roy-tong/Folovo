# Security policy

## Supported versions

| Version | Status |
| --- | --- |
| 0.7.x | Current; security fixes land on the latest patch release |
| 0.6.x and earlier | Not supported; upgrade first |

## Report a vulnerability privately

Use GitHub private vulnerability reporting:

<https://github.com/roy-tong/Topicovo/security/advisories/new>

If that entry is not enabled yet, find a non-public contact on the maintainer's GitHub profile. Do not disclose details in a public issue.

Include:

- affected version, operating system and Python version;
- a minimal reproduction with synthetic data;
- actual impact and the boundary you believe is affected;
- a suggested fix, if you have one.

Do not submit real credentials, cookies, personal data, or platform content collected without authorization. The maintainer aims to acknowledge within 7 days; complex fixes get a mitigation and a progress note rather than an unrealistic deadline.

## Scope notes

Topicovo is local-first. It does not run a hosted service, does not ship credentials, and does not include a scheduler or daemon. Reports about a third-party source's terms, paywalls or access controls belong to that source, not to Topicovo. Topicovo refuses pages blocked by WAF or anti-bot challenges and never fetches full text behind paywalls.
