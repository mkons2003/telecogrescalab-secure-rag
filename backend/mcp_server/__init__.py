"""MCP integration layer.

This package is the single boundary through which an LLM host reaches the
hybrid RAG stack (PostgreSQL, Qdrant, MinIO). Every capability is published as
an MCP tool or resource and is authorized per call against the caller's RBAC
role before any data access happens.
"""
