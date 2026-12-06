"""Innovo Ideas Suite API — shared backend for the 10 prototype PWAs.

Single generic record store on PostgreSQL (Neon):
  innovo_records(id, app, collection, data JSONB, created_at, updated_at)
The PWAs keep working offline from localStorage and sync through these
endpoints when online. DATABASE_URL comes from the environment only.
"""
import os, json
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import psycopg2
import psycopg2.extras

DATABASE_URL = os.environ.get("DATABASE_URL", "")

DDL = """
CREATE TABLE IF NOT EXISTS innovo_records (
  id BIGSERIAL PRIMARY KEY,
  app TEXT NOT NULL,
  collection TEXT NOT NULL,
  data JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_innovo_app_coll ON innovo_records(app, collection);
"""

def conn():
    if not DATABASE_URL:
        raise HTTPException(500, "DATABASE_URL not configured")
    return psycopg2.connect(DATABASE_URL, connect_timeout=15)

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        c = conn()
        with c, c.cursor() as cur:
            cur.execute(DDL)
        c.close()
    except Exception:
        pass  # health endpoint reports DB state
    yield

app = FastAPI(title="Innovo Ideas Suite API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.get("/")
def root():
    return {"service": "innovo-suite-api", "status": "ok"}

@app.get("/health/db")
def health_db():
    try:
        c = conn()
        with c.cursor() as cur:
            cur.execute("SELECT count(*) FROM innovo_records")
            n = cur.fetchone()[0]
        c.close()
        return {"db": "ok", "records": n}
    except Exception as e:
        return {"db": "error", "detail": str(e)[:200]}

@app.get("/api/{app_name}/{collection}")
def list_records(app_name: str, collection: str):
    c = conn()
    with c.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT id, data, created_at, updated_at FROM innovo_records WHERE app=%s AND collection=%s ORDER BY id DESC",
                    (app_name, collection))
        rows = cur.fetchall()
    c.close()
    return {"items": [{"id": r["id"], **(r["data"] or {}),
                        "created_at": r["created_at"].isoformat() if r["created_at"] else None} for r in rows]}

@app.post("/api/{app_name}/{collection}")
async def create_record(app_name: str, collection: str, req: Request):
    payload = await req.json()
    c = conn()
    with c, c.cursor() as cur:
        cur.execute("INSERT INTO innovo_records(app, collection, data) VALUES(%s,%s,%s) RETURNING id",
                    (app_name, collection, json.dumps(payload)))
        rid = cur.fetchone()[0]
    c.close()
    return {"id": rid, **payload}

@app.put("/api/{app_name}/{collection}/{rid}")
async def update_record(app_name: str, collection: str, rid: int, req: Request):
    payload = await req.json()
    c = conn()
    with c, c.cursor() as cur:
        cur.execute("UPDATE innovo_records SET data=%s, updated_at=now() WHERE id=%s AND app=%s AND collection=%s",
                    (json.dumps(payload), rid, app_name, collection))
        if cur.rowcount == 0:
            raise HTTPException(404, "record not found")
    c.close()
    return {"id": rid, **payload}

@app.delete("/api/{app_name}/{collection}/{rid}")
def delete_record(app_name: str, collection: str, rid: int):
    c = conn()
    with c, c.cursor() as cur:
        cur.execute("DELETE FROM innovo_records WHERE id=%s AND app=%s AND collection=%s", (rid, app_name, collection))
        if cur.rowcount == 0:
            raise HTTPException(404, "record not found")
    c.close()
    return {"deleted": rid}
