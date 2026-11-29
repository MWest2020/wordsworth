# Design

Withdrawn; see `proposal.md`.

**Decision:** one split of `key-service-cutover-seam`, not two. The split by
theme (seam versus maintenance, PR #578) is kept because it is self-contained
(each change carries its own design), the seam was rebuilt and passed every
role on it, and maintenance shares no code with the seam.

**Rejected:** keeping this change beside `key-service-cutover-maintenance`
(the same requirements in two directories); building it from the failed
builder's branch (that branch is superseded by the passed build).
