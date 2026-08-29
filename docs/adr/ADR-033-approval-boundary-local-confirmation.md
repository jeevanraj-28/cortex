# ADR-033: Approval Boundary and Local Confirmation Requirement

## Status
Accepted (Deviation-with-reason from Master Build Prompt §20.1)

## Context
`CORTEX_MASTER_BUILD_PROMPT.md` §20.1 specifies an HTTP API approve endpoint (`POST /v1/actions/{id}/approve`). However, relying purely on a bearer token over HTTP allows any client with token access to authorize actions without proof of local operator presence.

## Decision
1. **Local CLI Approval as Primary Path**: The standard approval workflow is local and interactive: `cortex action approve <proposal_id> --confirm`.
2. **Strict Dual-Requirement for API Approval**:
   - `actions.allow_api_approval = true` (default `false`), AND
   - An `X-Cortex-Approval-Confirm` HTTP header containing `hmac_sha256(token_file_secret, proposal_fingerprint)`, proving access to the 0600-permission token file on the local filesystem.
3. **Rejection on Missing Local Confirmation**: Calls without this confirmation return HTTP 403 `approval_requires_local_confirmation`.

## Rejected Alternatives
1. **Unrestricted Token-Only API Approval**:
   - Rejected: Insufficient proof of operator intent for action execution.
2. **Completely Disabling API Approval**:
   - Rejected: Preserves the API endpoint specified in the master prompt while adding cryptographic proof of local presence.

## Consequences
- **Positive**: Prevents remote or compromised bearer tokens from approving actions without local file access.
- **Negative**: API clients seeking to automate approval must compute the confirmation HMAC using the local secret.
