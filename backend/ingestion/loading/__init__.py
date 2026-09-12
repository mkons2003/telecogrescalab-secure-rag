"""Persistence sinks for extracted documents: MinIO, PostgreSQL, and Qdrant.

Each store is written by its own module, and `backend/scripts/load_ingested_data.py`
orders those writes so that an interrupted run can be repaired by running it
again.
"""
