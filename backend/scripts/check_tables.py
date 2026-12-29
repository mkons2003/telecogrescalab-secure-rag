import os

import psycopg2
from dotenv import load_dotenv

load_dotenv()

pg_user = os.getenv("POSTGRES_USER", "app_user")
pg_password = os.getenv("PG_PASSWORD") or os.getenv("POSTGRES_PASSWORD", "change_me")
pg_db = os.getenv("POSTGRES_DB", "telecogrescalab")
pg_host = os.getenv("POSTGRES_HOST", "localhost")
pg_port = int(os.getenv("POSTGRES_PORT", "5432"))

try:
    conn = psycopg2.connect(
        dbname=pg_db,
        user=pg_user,
        password=pg_password,
        host=pg_host,
        port=pg_port
    )
    cur = conn.cursor()
    
    for table in ["document_chunks", "documents"]:
        cur.execute(f"SELECT column_name FROM information_schema.columns WHERE table_name='{table}';")
        cols = [c[0] for c in cur.fetchall()]
        print(f"--- Columnes de '{table}' ---")
        print(cols)
        print()
        
    cur.close()
    conn.close()
except Exception as e:  # noqa: BLE001 - CLI diagnostic script
    print(f"Error: {e}")
