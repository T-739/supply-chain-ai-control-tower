"""Service layer for the Operations API.

Services own business workflows that span multiple repositories
(e.g. "create incident + initial event + audit row in one
transaction"). They MUST NOT commit or roll back themselves — the
request-time DB dependency owns transaction boundaries — but they
DO own the rule that every business write also appends an
`audit_logs` row.

This package is the seam M2.2 onward will plug HTTP routes into. No
HTTP routes are registered in this slice.
"""
