"""Retrieval tools: the RBAC-filtered view of Qdrant and PostgreSQL.

These are the only tools an LLM host uses to read association content. Each one
authorizes first. Search is pre-filtered in Qdrant; chunk text is re-checked
in PostgreSQL; the ask tool is the only place that generates an answer, so
the audit row can record both the question and the reply.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field

from mcp_server import audit, knowledge
from mcp_server.guard import AuthorizedCall, authorize_tool_call
from mcp_server.rbac.policy import AuthorizationError


def register(mcp: MCPServer) -> None:
    """Attach retrieval tools to the server."""

    @mcp.tool()
    async def search_knowledge_base(
        query: Annotated[str, Field(description="Natural-language question.")],
        ctx: Context,
        top_k: Annotated[int, Field(ge=1, le=20)] = 12,
    ) -> dict[str, Any]:
        """Search documents the caller is allowed to read. Returns citations, not an answer."""
        call = await authorize_tool_call(ctx, "search_knowledge_base")
        settings = _settings(ctx)
        effective_top_k = (
            max(top_k, int(settings.retrieval_top_k)) if settings is not None else top_k
        )
        retrieved = await _retrieve(ctx, call, query, effective_top_k)
        audit_id = await _audit(
            ctx,
            call,
            response_status="success" if retrieved else "filtered_empty",
            query_text=query,
            chunks_returned=tuple(item["chunk_id"] for item in retrieved),
        )
        return {
            "query": query,
            "role": call.principal.role_name,
            "allowed_tags": list(call.principal.allowed_tags),
            "audit_id": audit_id,
            "chunks": [_citation(item) for item in retrieved],
        }

    @mcp.tool()
    async def ask_knowledge_base(
        query: Annotated[str, Field(description="Natural-language question.")],
        ctx: Context,
        top_k: Annotated[int, Field(ge=1, le=20)] = 12,
        follow_up: Annotated[
            bool,
            Field(
                description=(
                    "True if this turn continues the previous question in the "
                    "same thread. Search is rewritten with that question; "
                    "previous chunk ids are re-checked, not trusted."
                )
            ),
        ] = False,
        conversation_id: Annotated[
            str,
            Field(description="Client thread id. Empty mints a new one."),
        ] = "",
        conversation_turn: Annotated[
            int, Field(ge=1, le=100, description="1-based turn inside the thread.")
        ] = 1,
        previous_query: Annotated[
            str, Field(description="Previous user question in this thread.")
        ] = "",
        previous_answer: Annotated[
            str,
            Field(
                description=(
                    "Previous assistant answer. Used as topic context only, "
                    "never as a document source."
                )
            ),
        ] = "",
        previous_chunk_ids: Annotated[
            list[str] | None,
            Field(
                description="Chunk ids cited last turn; re-authorized per call.",
            ),
        ] = None,
    ) -> dict[str, Any]:
        """Retrieve authorized chunks, generate an answer, and audit both."""
        call = await authorize_tool_call(ctx, "ask_knowledge_base")
        settings = _settings(ctx)
        thread_id = knowledge.normalize_conversation_id(conversation_id)
        continuing = bool(follow_up and previous_query.strip())
        expand = bool(getattr(settings, "retrieval_expand_query", True)) if settings else True
        search_query = knowledge.search_query_for_turn(
            query,
            follow_up=continuing,
            previous_query=previous_query,
            expand=expand,
        )
        effective_top_k = top_k
        if settings is not None:
            effective_top_k = max(top_k, int(settings.retrieval_top_k))
        retrieved = await _retrieve(ctx, call, search_query, effective_top_k)
        if continuing and previous_chunk_ids and settings is not None:
            pinned = knowledge.load_pinned_chunks(
                settings=settings,
                chunk_ids=previous_chunk_ids or [],
                allowed_tags=call.principal.allowed_tags,
            )
            retrieved = knowledge.merge_retrieved(
                pinned, retrieved, limit=effective_top_k
            )
        try:
            answer = knowledge.generate_answer(
                query,
                retrieved,
                api_key=settings.openai_api_key if settings else "",
                model=settings.chat_model if settings else knowledge.CHAT_MODEL,
                follow_up=continuing,
                previous_query=previous_query,
                previous_answer=previous_answer,
                provider=getattr(settings, "chat_provider", "ollama") if settings else "ollama",
                base_url=getattr(settings, "ollama_base_url", None) if settings else None,
            )
            status = "success" if retrieved else "filtered_empty"
        except knowledge.RetrievalError as exc:
            await _audit(
                ctx,
                call,
                response_status="error",
                query_text=query,
                response_text=str(exc),
                chunks_returned=tuple(item["chunk_id"] for item in retrieved),
                conversation_id=thread_id,
                conversation_turn=conversation_turn,
            )
            raise AuthorizationError(str(exc)) from exc

        audit_id = await _audit(
            ctx,
            call,
            response_status=status,
            query_text=query,
            response_text=answer,
            chunks_returned=tuple(item["chunk_id"] for item in retrieved),
            conversation_id=thread_id,
            conversation_turn=conversation_turn,
        )
        return {
            "query": query,
            "search_query": search_query,
            "answer": answer,
            "role": call.principal.role_name,
            "allowed_tags": list(call.principal.allowed_tags),
            "follow_up": continuing,
            "conversation_id": thread_id,
            "conversation_turn": conversation_turn,
            "audit_id": audit_id,
            "chunks": [_citation(item) for item in retrieved],
        }

    @mcp.tool()
    async def get_document_chunk(
        chunk_id: Annotated[str, Field(description="UUID of the chunk to read.")],
        ctx: Context,
    ) -> dict[str, Any]:
        """Read one chunk's text, if its document tag is granted to the caller."""
        call = await authorize_tool_call(ctx, "get_document_chunk")
        settings = _settings(ctx)
        if settings is None:
            raise AuthorizationError("PostgreSQL is not configured; refusing the read.")

        from ingestion.loading import postgres_registry

        with postgres_registry.connect(settings) as conn:
            row = postgres_registry.authorized_chunk(
                conn, chunk_id, call.principal.allowed_tags
            )
        if row is None:
            await _audit(
                ctx,
                call,
                response_status="denied",
                query_text=chunk_id,
            )
            raise AuthorizationError(
                "Chunk not found or not granted to this role."
            )
        await _audit(
            ctx,
            call,
            response_status="success",
            query_text=chunk_id,
            chunks_returned=(str(row["chunk_id"]),),
        )
        return {
            "chunk_id": str(row["chunk_id"]),
            "document_id": str(row["document_id"]),
            "filename": row["filename"],
            "tag": row["tag_name"],
            "text": row["chunk_text"],
        }

    @mcp.tool()
    async def get_document_metadata(
        document_id: Annotated[str, Field(description="UUID of the document.")],
        ctx: Context,
    ) -> dict[str, Any]:
        """Return registry metadata (filename, source URI, ingestion date)."""
        call = await authorize_tool_call(ctx, "get_document_metadata")
        settings = _settings(ctx)
        if settings is None:
            raise AuthorizationError("PostgreSQL is not configured; refusing the read.")

        from ingestion.loading import postgres_registry

        with postgres_registry.connect(settings) as conn:
            row = postgres_registry.authorized_document(
                conn, document_id, call.principal.allowed_tags
            )
        if row is None:
            await _audit(ctx, call, response_status="denied", query_text=document_id)
            raise AuthorizationError(
                "Document not found or not granted to this role."
            )
        await _audit(
            ctx, call, response_status="success", query_text=document_id
        )
        return {
            "document_id": str(row["document_id"]),
            "filename": row["filename"],
            "mime_type": row["mime_type"],
            "source_uri": row["source_uri"],
            "ingested_at": row["ingested_at"].isoformat() if row["ingested_at"] else None,
            "chunk_count": row["chunk_count"],
            "tag": row["tag_name"],
        }

    @mcp.tool()
    async def get_document_text(
        document_id: Annotated[str, Field(description="UUID of the document to read.")],
        ctx: Context,
    ) -> dict[str, Any]:
        """Read the extracted text of one document the caller's role may see."""
        call = await authorize_tool_call(ctx, "get_document_text")
        settings = _settings(ctx)
        if settings is None:
            raise AuthorizationError("PostgreSQL is not configured; refusing the read.")

        from ingestion.loading import postgres_registry

        with postgres_registry.connect(settings) as conn:
            meta = postgres_registry.authorized_document(
                conn, document_id, call.principal.allowed_tags
            )
            chunks = (
                postgres_registry.authorized_document_chunks(
                    conn, document_id, call.principal.allowed_tags
                )
                if meta is not None
                else []
            )
        if meta is None:
            await _audit(ctx, call, response_status="denied", query_text=document_id)
            raise AuthorizationError("Document not found or not granted to this role.")
        await _audit(
            ctx,
            call,
            response_status="success",
            query_text=document_id,
            chunks_returned=tuple(item["chunk_id"] for item in chunks[:50]),
        )
        return {
            "document_id": str(meta["document_id"]),
            "filename": meta["filename"],
            "tag": meta["tag_name"],
            "mime_type": meta["mime_type"],
            "chunks": chunks[:400],
            "truncated": len(chunks) > 400,
        }

    @mcp.tool()
    async def list_accessible_tags(ctx: Context) -> dict[str, Any]:
        """Report which document tags the caller's role may read."""
        call = await authorize_tool_call(
            ctx, "list_accessible_tags", require_tag_filter=False
        )
        return {
            "role": call.principal.role_name,
            "sees_all": call.principal.sees_all,
            "allowed_tags": list(call.principal.allowed_tags),
            "scopes": sorted(call.principal.scopes),
        }


def _citation(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunk_id": item["chunk_id"],
        "document_id": item["document_id"],
        "filename": item["filename"],
        "tag": item["tag"],
        "text": item["text"],
        "score": item.get("rerank_score", item.get("score")),
    }


async def _retrieve(
    ctx: Context, call: AuthorizedCall, query: str, top_k: int
) -> list[dict[str, Any]]:
    clients = _clients(ctx)
    settings = getattr(clients, "settings", None)
    qdrant = getattr(clients, "qdrant", None)
    if settings is None or qdrant is None:
        raise AuthorizationError(
            "Retrieval stores are not configured; refusing to search."
        )

    from ingestion.embedding import build_embedder

    embedder = build_embedder(
        settings.embedding_model,
        api_key=settings.openai_api_key,
        dimensions=settings.embedding_dimensions or None,
    )
    return knowledge.search_authorized(
        settings=settings,
        qdrant=qdrant,
        query=query,
        allowed_tags=call.principal.allowed_tags,
        embedder=embedder,
        candidates=settings.retrieval_candidates,
        top_k=top_k,
        score_fn=getattr(clients, "rerank_score_fn", None),
    )


async def _audit(
    ctx: Context,
    call: AuthorizedCall,
    *,
    response_status: str,
    query_text: str | None = None,
    response_text: str | None = None,
    chunks_returned: tuple[str, ...] = (),
    conversation_id: str | None = None,
    conversation_turn: int | None = None,
) -> int:
    record = audit.build_record(
        call.principal,
        tool_name=call.tool_name,
        request_id=call.request_id,
        response_status=response_status,
        query_text=query_text,
        response_text=response_text,
        chunks_returned=chunks_returned,
        conversation_id=conversation_id,
        conversation_turn=conversation_turn,
    )
    return await audit.write(record, _settings(ctx))


def _clients(ctx: Context):
    return getattr(ctx.request_context, "lifespan_context", None)


def _settings(ctx: Context):
    clients = _clients(ctx)
    return getattr(clients, "settings", None)
