"""Cupid Candidate Service — jobseeker/contractor profile management.

Handles CRUD for candidates across all types:
  - jobseeker: traditional employment seekers
  - contractor: independent contractors
  - freelancer: gig/freelance professionals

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
from psycopg2.extras import RealDictCursor

DB_DSN = os.getenv("CUPID_DSN", "postgres://postgres@127.0.0.1:5432/xmrt_suite")
SERVICE_PORT = int(os.getenv("CANDIDATE_SERVICE_PORT", "8081"))


def get_conn():
    return psycopg2.connect(DB_DSN)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.candidates")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"WARNING: Database connectivity check failed: {e}")
    yield


app = FastAPI(
    title="Cupid Candidate Service",
    description="Candidate profile management for jobseekers, contractors, and freelancers.",
    version="1.0.0",
    lifespan=lifespan,
)


class CandidateCreate(BaseModel):
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    candidate_type: str = Field(..., pattern="^(jobseeker|contractor|freelancer)$")
    industry_id: Optional[str] = None
    skills: List[str] = []
    certifications: List[str] = []
    clearance: Optional[str] = None
    experience_years: Optional[float] = None
    rate: Optional[float] = None
    rate_currency: str = "USD"
    availability: Optional[str] = None
    resume_url: Optional[str] = None
    linkedin_url: Optional[str] = None
    portfolio_url: Optional[str] = None


class CandidateUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    industry_id: Optional[str] = None
    skills: Optional[List[str]] = None
    certifications: Optional[List[str]] = None
    clearance: Optional[str] = None
    experience_years: Optional[float] = None
    rate: Optional[float] = None
    rate_currency: Optional[str] = None
    availability: Optional[str] = None
    resume_url: Optional[str] = None
    linkedin_url: Optional[str] = None
    portfolio_url: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(active|passive|unavailable)$")


class CandidateResponse(BaseModel):
    id: str
    name: str
    email: Optional[str]
    phone: Optional[str]
    location: Optional[str]
    candidate_type: str
    industry_id: Optional[str]
    skills: List[str]
    certifications: List[str]
    clearance: Optional[str]
    experience_years: Optional[float]
    rate: Optional[float]
    rate_currency: str
    availability: Optional[str]
    resume_url: Optional[str]
    linkedin_url: Optional[str]
    portfolio_url: Optional[str]
    status: str
    created_at: str
    updated_at: str


@app.get("/health")
async def health():
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.candidates")
        cur.close()
        conn.close()
        return {"status": "ok", "service": "candidate-service"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "degraded", "error": str(e)})


@app.post("/candidates", response_model=CandidateResponse, status_code=201)
async def create_candidate(candidate: CandidateCreate):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO cupid.candidates
           (name, email, phone, location, candidate_type, industry_id, skills,
            certifications, clearance, experience_years, rate, rate_currency,
            availability, resume_url, linkedin_url, portfolio_url)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING id, name, email, phone, location, candidate_type, industry_id,
                     skills, certifications, clearance, experience_years, rate,
                     rate_currency, availability, resume_url, linkedin_url,
                     portfolio_url, status, created_at, updated_at""",
        (
            candidate.name, candidate.email, candidate.phone, candidate.location,
            candidate.candidate_type, candidate.industry_id,
            json.dumps(candidate.skills), json.dumps(candidate.certifications),
            candidate.clearance, candidate.experience_years, candidate.rate,
            candidate.rate_currency, candidate.availability, candidate.resume_url,
            candidate.linkedin_url, candidate.portfolio_url,
        ),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return _row_to_response(row)


@app.get("/candidates", response_model=List[CandidateResponse])
async def list_candidates(
    candidate_type: Optional[str] = Query(None, pattern="^(jobseeker|contractor|freelancer)$"),
    industry_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, pattern="^(active|passive|unavailable)$"),
    skill: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conn = get_conn()
    cur = conn.cursor()
    query = "SELECT id, name, email, phone, location, candidate_type, industry_id, skills, certifications, clearance, experience_years, rate, rate_currency, availability, resume_url, linkedin_url, portfolio_url, status, created_at, updated_at FROM cupid.candidates WHERE 1=1"
    params: List[Any] = []
    if candidate_type:
        query += " AND candidate_type = %s"
        params.append(candidate_type)
    if industry_id:
        query += " AND industry_id = %s"
        params.append(industry_id)
    if status:
        query += " AND status = %s"
        params.append(status)
    if skill:
        query += " AND skills @> %s"
        params.append(json.dumps([skill]))
    query += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_row_to_response(r) for r in rows]


@app.get("/candidates/{candidate_id}", response_model=CandidateResponse)
async def get_candidate(candidate_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, name, email, phone, location, candidate_type, industry_id, skills, certifications, clearance, experience_years, rate, rate_currency, availability, resume_url, linkedin_url, portfolio_url, status, created_at, updated_at FROM cupid.candidates WHERE id = %s",
        (candidate_id,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Candidate not found")
    return _row_to_response(row)


@app.patch("/candidates/{candidate_id}", response_model=CandidateResponse)
async def update_candidate(candidate_id: str, update: CandidateUpdate):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cupid.candidates WHERE id = %s", (candidate_id,))
    if not cur.fetchone():
        cur.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Candidate not found")

    fields = []
    params: List[Any] = []
    for field, value in update.model_dump(exclude_unset=True).items():
        if value is not None:
            if field in ("skills", "certifications"):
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
    params.append(candidate_id)
    query = f"UPDATE cupid.candidates SET {', '.join(fields)} WHERE id = %s RETURNING id, name, email, phone, location, candidate_type, industry_id, skills, certifications, clearance, experience_years, rate, rate_currency, availability, resume_url, linkedin_url, portfolio_url, status, created_at, updated_at"
    cur.execute(query, params)
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return _row_to_response(row)


@app.delete("/candidates/{candidate_id}", status_code=204)
async def delete_candidate(candidate_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM cupid.candidates WHERE id = %s", (candidate_id,))
    conn.commit()
    cur.close()
    conn.close()
    return JSONResponse(status_code=204, content=None)


def _row_to_response(row) -> CandidateResponse:
    return CandidateResponse(
        id=str(row[0]), name=row[1], email=row[2], phone=row[3], location=row[4],
        candidate_type=row[5], industry_id=str(row[6]) if row[6] else None,
        skills=row[7] if row[7] else [], certifications=row[8] if row[8] else [],
        clearance=row[9],
        experience_years=float(row[10]) if row[10] is not None else None,
        rate=float(row[11]) if row[11] is not None else None,
        rate_currency=row[12], availability=row[13], resume_url=row[14],
        linkedin_url=row[15], portfolio_url=row[16], status=row[17],
        created_at=row[18].isoformat() if row[18] else None,
        updated_at=row[19].isoformat() if row[19] else None,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=SERVICE_PORT)
