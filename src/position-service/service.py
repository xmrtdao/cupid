"""Cupid Position Service — job vacancy, government RFP, contract management.

Handles CRUD for positions across all types:
  - job_vacancy: traditional employment openings
  - government_rfp: government requests for proposals
  - contract_opportunity: independent contract work

Can run standalone or as part of the Cupid matchmaker ecosystem.
"""

import os
import sys
import json
from datetime import datetime
from typing import Optional, List, Dict, Any
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import psycopg2

DB_DSN = os.getenv("CUPID_DSN", "postgres://postgres@127.0.0.1:5432/xmrt_suite")
SERVICE_PORT = int(os.getenv("POSITION_SERVICE_PORT", "8082"))


def get_conn():
    return psycopg2.connect(DB_DSN)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.positions")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"WARNING: Database connectivity check failed: {e}")
    yield


app = FastAPI(
    title="Cupid Position Service",
    description="Position management for job vacancies, government RFPs, and contract opportunities.",
    version="1.0.0",
    lifespan=lifespan,
)


class PositionCreate(BaseModel):
    title: str
    description: Optional[str] = None
    position_type: str = Field(..., pattern="^(job_vacancy|government_rfp|contract_opportunity)$")
    industry_id: Optional[str] = None
    location: Optional[str] = None
    rate_min: Optional[float] = None
    rate_max: Optional[float] = None
    rate_currency: str = "USD"
    clearance_required: Optional[str] = None
    required_skills: List[str] = []
    preferred_skills: List[str] = []
    experience_min_years: Optional[int] = None
    availability_needed: Optional[str] = None
    employer_name: Optional[str] = None
    employer_contact: Optional[str] = None
    source_url: Optional[str] = None


class PositionUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    industry_id: Optional[str] = None
    location: Optional[str] = None
    rate_min: Optional[float] = None
    rate_max: Optional[float] = None
    rate_currency: Optional[str] = None
    clearance_required: Optional[str] = None
    required_skills: Optional[List[str]] = None
    preferred_skills: Optional[List[str]] = None
    experience_min_years: Optional[int] = None
    availability_needed: Optional[str] = None
    employer_name: Optional[str] = None
    employer_contact: Optional[str] = None
    source_url: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(open|closed|filled|paused)$")


class PositionResponse(BaseModel):
    id: str
    title: str
    description: Optional[str]
    position_type: str
    industry_id: Optional[str]
    location: Optional[str]
    rate_min: Optional[float]
    rate_max: Optional[float]
    rate_currency: str
    clearance_required: Optional[str]
    required_skills: List[str]
    preferred_skills: List[str]
    experience_min_years: Optional[int]
    availability_needed: Optional[str]
    employer_name: Optional[str]
    employer_contact: Optional[str]
    source_url: Optional[str]
    status: str
    created_at: str
    updated_at: str


@app.get("/health")
async def health():
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.positions")
        cur.close()
        conn.close()
        return {"status": "ok", "service": "position-service"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "degraded", "error": str(e)})


@app.post("/positions", response_model=PositionResponse, status_code=201)
async def create_position(position: PositionCreate):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO cupid.positions
           (title, description, position_type, industry_id, location, rate_min, rate_max,
            rate_currency, clearance_required, required_skills, preferred_skills,
            experience_min_years, availability_needed, employer_name, employer_contact,
            source_url)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING id, title, description, position_type, industry_id, location,
                     rate_min, rate_max, rate_currency, clearance_required,
                     required_skills, preferred_skills, experience_min_years,
                     availability_needed, employer_name, employer_contact, source_url,
                     status, created_at, updated_at""",
        (
            position.title, position.description, position.position_type,
            position.industry_id, position.location, position.rate_min,
            position.rate_max, position.rate_currency, position.clearance_required,
            json.dumps(position.required_skills), json.dumps(position.preferred_skills),
            position.experience_min_years, position.availability_needed,
            position.employer_name, position.employer_contact, position.source_url,
        ),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return _row_to_response(row)


@app.get("/positions", response_model=List[PositionResponse])
async def list_positions(
    position_type: Optional[str] = Query(None, pattern="^(job_vacancy|government_rfp|contract_opportunity)$"),
    industry_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, pattern="^(open|closed|filled|paused)$"),
    skill: Optional[str] = Query(None),
    location: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conn = get_conn()
    cur = conn.cursor()
    query = "SELECT id, title, description, position_type, industry_id, location, rate_min, rate_max, rate_currency, clearance_required, required_skills, preferred_skills, experience_min_years, availability_needed, employer_name, employer_contact, source_url, status, created_at, updated_at FROM cupid.positions WHERE 1=1"
    params: List[Any] = []
    if position_type:
        query += " AND position_type = %s"
        params.append(position_type)
    if industry_id:
        query += " AND industry_id = %s"
        params.append(industry_id)
    if status:
        query += " AND status = %s"
        params.append(status)
    if skill:
        query += " AND required_skills @> %s"
        params.append(json.dumps([skill]))
    if location:
        query += " AND location ILIKE %s"
        params.append(f"%{location}%")
    query += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_row_to_response(r) for r in rows]


@app.get("/positions/{position_id}", response_model=PositionResponse)
async def get_position(position_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, title, description, position_type, industry_id, location, rate_min, rate_max, rate_currency, clearance_required, required_skills, preferred_skills, experience_min_years, availability_needed, employer_name, employer_contact, source_url, status, created_at, updated_at FROM cupid.positions WHERE id = %s",
        (position_id,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Position not found")
    return _row_to_response(row)


@app.patch("/positions/{position_id}", response_model=PositionResponse)
async def update_position(position_id: str, update: PositionUpdate):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cupid.positions WHERE id = %s", (position_id,))
    if not cur.fetchone():
        cur.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Position not found")

    fields = []
    params: List[Any] = []
    for field, value in update.model_dump(exclude_unset=True).items():
        if value is not None:
            if field in ("required_skills", "preferred_skills"):
                fields.append(f"{field} = %s")
                params.append(json.dumps(value))
            else:
                fields.append(f"{field} = %s")
                params.append(value)
    if not fields:
        cur.close()
        conn.close()
        raise HTTPException(status_code=400, detail="No fields to update")
    fields.append("updated_at = NOW()")
    params.append(position_id)
    query = f"UPDATE cupid.positions SET {', '.join(fields)} WHERE id = %s RETURNING id, title, description, position_type, industry_id, location, rate_min, rate_max, rate_currency, clearance_required, required_skills, preferred_skills, experience_min_years, availability_needed, employer_name, employer_contact, source_url, status, created_at, updated_at"
    cur.execute(query, params)
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return _row_to_response(row)


@app.delete("/positions/{position_id}", status_code=204)
async def delete_position(position_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM cupid.positions WHERE id = %s", (position_id,))
    conn.commit()
    cur.close()
    conn.close()
    return JSONResponse(status_code=204, content=None)


def _row_to_response(row) -> PositionResponse:
    return PositionResponse(
        id=str(row[0]), title=row[1], description=row[2], position_type=row[3],
        industry_id=str(row[4]) if row[4] else None, location=row[5],
        rate_min=float(row[6]) if row[6] is not None else None,
        rate_max=float(row[7]) if row[7] is not None else None,
        rate_currency=row[8], clearance_required=row[9],
        required_skills=row[10] if row[10] else [],
        preferred_skills=row[11] if row[11] else [],
        experience_min_years=row[12], availability_needed=row[13],
        employer_name=row[14], employer_contact=row[15], source_url=row[16],
        status=row[17],
        created_at=row[18].isoformat() if row[18] else None,
        updated_at=row[19].isoformat() if row[19] else None,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=SERVICE_PORT)
