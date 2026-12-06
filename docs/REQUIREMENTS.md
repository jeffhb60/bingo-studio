# Requirements

Status: proposed Phase 0 baseline. Reference: https://github.com/jeffhb60/bingo/tree/main (main reviewed at d7d49a4d8550012236dd88afae7579b7856eab65).

## Scope for v1.0

| ID | Requirement | Acceptance |
| --- | --- | --- |
| FR-01 | Shared classic 75-number BINGO | Five ordered columns contain exactly their standard 15 values each. |
| FR-02 | Private custom definitions | Exactly five ASCII heading letters, repeated letters permitted; each column contains at least one distinct nonblank string or integer. Normalize values; reject bool and casefold duplicates within a column. |
| FR-03 | Draw sessions | Shuffle once, draw without replacement, track current/previous/history/counts; exhausted deck cannot advance. |
| FR-04 | Persistence | Resume after restart with original definition and exact remaining order; definition changes cannot alter existing sessions. |
| FR-05 | Session management | List, reset with confirmation, delete, and clear own sessions with confirmation; reset starts a new round. |
| FR-06 | Matrix | Full call pool with drawn and latest indicators; repeated headings/values distinguished by column index. Does not verify a physical card. |
| FR-07 | Accounts | Invite-only account provisioning, login/logout, password change/reset and account disabling; no public registration. |
| FR-08 | Isolation | Users see and change only their own data plus read-only shared default definition. |
| FR-09 | Customization | Create, copy, import legacy JSON (256 KiB cap), export definitions, validate and version revisions; preserve free_center as metadata. |
| FR-10 | Preferences | Personal site title, tagline, accent, and history limit (0–50). |
| FR-11 | Browser interface | Responsive home, library, caller, matrix, saved sessions, settings, and account pages; keyboard navigation. |
| FR-12 | API | Versioned JSON API with typed contracts and documented errors; legacy plain-text API/standalone caller optional. |

## Nonfunctional requirements

| ID | Requirement |
| --- | --- |
| NFR-01 | Transactions protect draws, reset, delete, and related state changes. Duplicate or stale submissions cannot advance a round unexpectedly. |
| NFR-02 | Domain logic is independently testable; all runtime dependencies locked and CI passes on Windows and Linux. |
| NFR-03 | Password hashes, opaque revocable sessions, CSRF protections, rate limits, secure cookies and HTTPS in production; secrets never logged. |
| NFR-04 | Accessibility: target WCAG 2.2 AA; keyboard operation, contrast, focus management, and non-color indicators. |
| NFR-05 | Proposed production target: 100 concurrent active users; p95 gameplay API latency <=250 ms on documented hardware/workload, excluding network transit. Validate before claiming. |
| NFR-06 | Database backup and restore drill; documented retention, recovery procedures, and operational monitoring. |
| NFR-07 | Logs exclude credentials, private game content by default, session tokens, and future draw order. |

## Deferred

Player cards, automated winning-pattern checks, real-time rooms/projector, auto-calling, organization administration, payments/prizes, and bulk migration of old user/session data. Legacy game JSON import remains in scope. No wagering features are planned.
