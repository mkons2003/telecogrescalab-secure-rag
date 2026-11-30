# MCP as the RBAC Boundary

> **Scope:** Design and implementation of a hybrid RAG architecture with Role-Based Access Control using the Model Context Protocol.
> **Status:** Accepted (supersedes the "MCP Client → Claude 3.5" depiction in `database_architecture.md` §3.1 and `implementation_plan.md` §1.1).

## 1. The correction

The original diagrams placed MCP on the outbound edge of the system: FastAPI would retrieve chunks, mask them, and then "call Claude 3.5 via MCP". That treats MCP as an LLM transport, which it is not. In MCP, the **host** (the application running the model) is the client, and capabilities are published by **servers** that the host connects to. Under the original arrangement the protocol would sit *after* retrieval, so it would carry no authorization meaning at all — and the thesis claim, "RBAC using MCP", would have nothing to defend.

Inverting the direction makes the protocol load-bearing:

```
LLM host (Claude / agent)  ──MCP client──▶  telecogresca-secure-rag (MCP server)
                                                 │
                                    authorize per call (OAuth 2.1 + RBAC)
                                                 │
                        ┌────────────────────────┼────────────────────────┐
                        ▼                        ▼                        ▼
                 PostgreSQL 16               Qdrant                    MinIO
              (identity, RBAC, audit)   (pre-filtered ANN)     (raw blobs, not exposed)
```

The MCP server becomes the only path from a model to association data, and every crossing of that path is an authorization decision with an audit record.

## 2. Authorization model

Two independent checks gate every call. Conflating them is the failure mode this design avoids.

| Check | Source of truth | Question it answers |
| :--- | :--- | :--- |
| **Scope** | Access token (`rag:search`, `rag:read_document`, `rag:list_sources`, `rag:admin`) | May this client invoke this tool? |
| **Tag grant** | PostgreSQL `role_permissions` via `v_user_allowed_tags` | Which documents may this user read? |

A token is never trusted for document access. It carries a subject claim; `users.oauth_subject` maps that subject to exactly one role, and the role's tag grants are read from the database on each call. A compromised or over-scoped token therefore still cannot widen document visibility.

Per the 2026-07-28 MCP authorization spec, the server is an OAuth 2.1 **resource server**: it validates tokens, never issues them. The SDK publishes RFC 9728 Protected Resource Metadata at `/.well-known/oauth-protected-resource/mcp` and answers unauthenticated requests with `401` plus a `WWW-Authenticate` pointer to that document. Tokens are audience-bound to `MCP_RESOURCE_SERVER_URL` (RFC 8707) and rejected otherwise, so a token minted for a different service cannot be replayed here.

## 3. Enforcement order

`mcp_server.guard.authorize_tool_call` is the only way a tool authorizes itself, so a new tool cannot skip a step:

1. **Authenticate** — a verified `AccessToken` must exist, else deny (fail closed).
2. **Check scopes** — the tool's required scopes must be present, else deny.
3. **Resolve tags** — read `allowed_tags` for the token subject from PostgreSQL.
4. **Guard the pre-filter** — an empty tag set denies the call; it never becomes an unfiltered search.

Step 4 is the enforcement of **INV-1**. Qdrant has no concept of users: an unfiltered search traverses every vector in the collection, so "no grants" must mean "no call", not "no filter".

## 4. What is deliberately not exposed

- **Document text is not a resource.** Hosts attach MCP resources into prompts without a tool call, so chunk text stays behind `get_document_chunk`, where the tag check and audit record happen per call. Resources publish only the RBAC model and the caller's own tag list.
- **MinIO blobs are not exposed at all.** Raw PDFs and EMLs carry unmasked PII and original attachments. If re-processing ever needs them, the path is an admin tool issuing a short-lived presigned URL, not a resource URI.
- **stdio is not a deployment target.** A pipe has no `Authorization` header, so the token verifier is never consulted there. `MCP_ALLOW_UNAUTHENTICATED_STDIO` exists for local experiments only and logs a warning on startup.
- **Local role bearers are not a deployment target.** `MCP_ALLOW_LOCAL_ROLE_TOKENS` lets `Authorization: Bearer role:<section>` skip Keycloak so `backend/scripts/ask.py` can exercise the same MCP tools. The subject still has to exist in `users.oauth_subject`; tag grants still come from PostgreSQL. Keep the flag false anywhere that is not a developer machine.

## 5. Fail-closed defaults

| Situation | Behavior |
| :--- | :--- |
| No token (stdio, in-memory client) | Denied, unless the explicit local-dev flag is set |
| Token valid, scope missing | Denied (403 semantics, `ToolError` the model can read) |
| Token subject not linked to an active user | Denied |
| Role has zero tag grants | Denied before Qdrant is contacted |
| Tool has no registered scope policy | `KeyError` — unknown tools are not implicitly public |
| Token audience ≠ this server's URI | Rejected at verification |

## 6. Audit

`audit_logs` gains `mcp_tool_name`, `mcp_client_id`, `mcp_request_id`, `granted_scopes`, and `allowed_tags`, so each row shows which agent invoked which capability under which grants. `user_id` became nullable because machine-to-machine calls have a client but not always a user; a `CHECK` constraint requires at least one of the two, since an unattributable row is not an audit row. Denied calls are recorded as well — a rejection is the evidence that RBAC held. Follow-up turns add `conversation_id` and `conversation_turn`; the user's wording is stored as `query_text`, while search may concatenate the previous question. Last-turn chunk ids are re-checked against the current role's tags before they are reused.
