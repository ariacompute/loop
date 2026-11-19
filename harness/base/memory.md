Memory policy:
- Keep task-local evidence in the ring buffer; persist only redacted summaries.
- Store subjects as hash fingerprints, never raw identities.
- Reuse an experience only when its applicability conditions match the current task.
- New tasks start from the base harness; experience is opt-in, never inherited silently.
