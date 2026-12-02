"""Cupid — AI-driven matchmaker service.

Standalone agent service that intelligently matches:
  - Jobseekers with job vacancies
  - Contractors with government RFPs and contract opportunities
  - Professionals with opportunities across all industries

Cupid is primarily a feature of jobbymcjobberson.com but is designed
to run as a fully independent service with its own API, database, and
AI matching engine.

Services:
  - candidate-service: jobseeker/contractor profile management
  - position-service: job vacancy, government RFP, contract management
  - matching-engine: AI-powered match scoring
  - matchmaker: introduction pairing + outreach tracking
  - api: REST gateway for all services
"""

import os
import sys
import json
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import psycopg2
from psycopg2.extras import RealDictCursor
import httpx

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DB_DSN = os.getenv("CUPID_DSN", "postgres://postgres@127.0.0.1:5432/xmrt_suite")
SERVICE_PORT = int(os.getenv("CUPID_PORT", "8080"))

# Service URLs for inter-service communication (standalone mode)
CANDIDATE_SERVICE_URL = os.getenv("CANDIDATE_SERVICE_URL", "http://127.0.0.1:8081")
POSITION_SERVICE_URL = os.getenv("POSITION_SERVICE_URL", "http://127.0.0.1:8082")
MATCHING_ENGINE_URL = os.getenv("MATCHING_ENGINE_URL", "http://127.0.0.1:8083")
MATCHMAKER_SERVICE_URL = os.getenv("MATCHMAKER_SERVICE_URL", "http://127.0.0.1:8084")


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_conn():
    return psycopg2.connect(DB_DSN)


def dict_rows(cur):
    return [dict(zip([d[0] for d in cur.description], row)) for row in cur.fetchall()]


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
class IndustryCreate(BaseModel):
    name: str
    naics_code: Optional[str] = None
    description: Optional[str] = None


class IndustryResponse(BaseModel):
    id: str
    name: str
    naics_code: Optional[str]
    description: Optional[str]
    created_at: str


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


class MatchResponse(BaseModel):
    id: str
    candidate_id: str
    position_id: str
    match_score: float
    skills_score: float
    location_score: float
    rate_score: float
    availability_score: float
    clearance_score: float
    experience_score: float
    industry_score: float
    reasoning: Optional[str]
    ai_model_used: Optional[str]
    created_at: str


class PairingCreate(BaseModel):
    match_id: str
    introduction_message: Optional[str] = None


class PairingResponse(BaseModel):
    id: str
    match_id: str
    candidate_id: str
    position_id: str
    match_score: float
    pairing_status: str
    candidate_outreach_status: str
    employer_outreach_status: str
    introduction_message: Optional[str]
    candidate_response: Optional[str]
    employer_response: Optional[str]
    outreach_notes: Optional[str]
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: verify database connectivity
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.industries")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"WARNING: Database connectivity check failed: {e}")
    yield


app = FastAPI(
    title="Cupid — AI Matchmaker Service",
    description="Standalone matchmaker for jobseekers, vacancies, government RFPs, and contractors across all industries.",
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.industries")
        cur.close()
        conn.close()
        return {"status": "ok", "service": "cupid", "database": "connected"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "degraded", "database": str(e)})


# ---------------------------------------------------------------------------
# Industries
# ---------------------------------------------------------------------------
@app.post("/industries", response_model=IndustryResponse, status_code=201)
async def create_industry(industry: IndustryCreate):
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO cupid.industries (name, naics_code, description) VALUES (%s, %s, %s) RETURNING id, name, naics_code, description, created_at",
            (industry.name, industry.naics_code, industry.description),
        )
        row = cur.fetchone()
        conn.commit()
        return IndustryResponse(
            id=str(row[0]), name=row[1], naics_code=row[2],
            description=row[3], created_at=row[4].isoformat() if row[4] else None,
        )
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(status_code=409, detail="Industry already exists")
    finally:
        cur.close()
        conn.close()


@app.get("/industries", response_model=List[IndustryResponse])
async def list_industries():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name, naics_code, description, created_at FROM cupid.industries ORDER BY name")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [
        IndustryResponse(
            id=str(r[0]), name=r[1], naics_code=r[2], description=r[3],
            created_at=r[4].isoformat() if r[4] else None,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Positions
# ---------------------------------------------------------------------------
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
    return _position_row_to_response(row)


@app.get("/positions", response_model=List[PositionResponse])
async def list_positions(
    position_type: Optional[str] = Query(None, pattern="^(job_vacancy|government_rfp|contract_opportunity)$"),
    industry_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, pattern="^(open|closed|filled|paused)$"),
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
    query += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_position_row_to_response(r) for r in rows]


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
    return _position_row_to_response(row)


def _position_row_to_response(row) -> PositionResponse:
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


# ---------------------------------------------------------------------------
# Candidates
# ---------------------------------------------------------------------------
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
    return _candidate_row_to_response(row)


@app.get("/candidates", response_model=List[CandidateResponse])
async def list_candidates(
    candidate_type: Optional[str] = Query(None, pattern="^(jobseeker|contractor|freelancer)$"),
    industry_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, pattern="^(active|passive|unavailable)$"),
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
    query += " ORDER BY created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_candidate_row_to_response(r) for r in rows]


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
    return _candidate_row_to_response(row)


def _candidate_row_to_response(row) -> CandidateResponse:
    return CandidateResponse(
        id=str(row[0]), name=row[1], email=row[2], phone=row[3], location=row[4],
        candidate_type=row[5], industry_id=str(row[6]) if row[6] else None,
        skills=row[7] if row[7] else [], certifications=row[8] if row[8] else [],
        clearance=row[9], experience_years=float(row[10]) if row[10] is not None else None,
        rate=float(row[11]) if row[11] is not None else None,
        rate_currency=row[12], availability=row[13], resume_url=row[14],
        linkedin_url=row[15], portfolio_url=row[16], status=row[17],
        created_at=row[18].isoformat() if row[18] else None,
        updated_at=row[19].isoformat() if row[19] else None,
    )


# ---------------------------------------------------------------------------
# Matches
# ---------------------------------------------------------------------------
@app.get("/matches", response_model=List[MatchResponse])
async def list_matches(
    candidate_id: Optional[str] = Query(None),
    position_id: Optional[str] = Query(None),
    min_score: Optional[float] = Query(None, ge=0, le=1),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conn = get_conn()
    cur = conn.cursor()
    query = "SELECT id, candidate_id, position_id, match_score, skills_score, location_score, rate_score, availability_score, clearance_score, experience_score, industry_score, reasoning, ai_model_used, created_at FROM cupid.matches WHERE 1=1"
    params: List[Any] = []
    if candidate_id:
        query += " AND candidate_id = %s"
        params.append(candidate_id)
    if position_id:
        query += " AND position_id = %s"
        params.append(position_id)
    if min_score is not None:
        query += " AND match_score >= %s"
        params.append(min_score)
    query += " ORDER BY match_score DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [
        MatchResponse(
            id=str(r[0]), candidate_id=str(r[1]), position_id=str(r[2]),
            match_score=float(r[3]), skills_score=float(r[4]),
            location_score=float(r[5]), rate_score=float(r[6]),
            availability_score=float(r[7]), clearance_score=float(r[8]),
            experience_score=float(r[9]), industry_score=float(r[10]),
            reasoning=r[11], ai_model_used=r[12],
            created_at=r[13].isoformat() if r[13] else None,
        )
        for r in rows
    ]


@app.get("/matches/{match_id}", response_model=MatchResponse)
async def get_match(match_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, candidate_id, position_id, match_score, skills_score, location_score, rate_score, availability_score, clearance_score, experience_score, industry_score, reasoning, ai_model_used, created_at FROM cupid.matches WHERE id = %s",
        (match_id,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Match not found")
    return MatchResponse(
        id=str(row[0]), candidate_id=str(row[1]), position_id=str(row[2]),
        match_score=float(row[3]), skills_score=float(row[4]),
        location_score=float(row[5]), rate_score=float(row[6]),
        availability_score=float(row[7]), clearance_score=float(row[8]),
        experience_score=float(row[9]), industry_score=float(row[10]),
        reasoning=row[11], ai_model_used=row[12],
        created_at=row[13].isoformat() if row[13] else None,
    )


# ---------------------------------------------------------------------------
# Pairings
# ---------------------------------------------------------------------------
@app.post("/pairings", response_model=PairingResponse, status_code=201)
async def create_pairing(pairing: PairingCreate):
    conn = get_conn()
    cur = conn.cursor()
    # Get match details
    cur.execute(
        "SELECT m.id, m.candidate_id, m.position_id, m.match_score FROM cupid.matches m WHERE m.id = %s",
        (pairing.match_id,),
    )
    match_row = cur.fetchone()
    if not match_row:
        raise HTTPException(status_code=404, detail="Match not found")
    _, cand_id, pos_id, score = match_row

    cur.execute(
        """INSERT INTO cupid.pairings
           (match_id, candidate_id, position_id, match_score, pairing_status,
            candidate_outreach_status, employer_outreach_status, introduction_message)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING id, match_id, candidate_id, position_id, match_score,
                     pairing_status, candidate_outreach_status,
                     employer_outreach_status, introduction_message,
                     candidate_response, employer_response, outreach_notes,
                     created_at, updated_at""",
        (
            pairing.match_id, cand_id, pos_id, float(score), "pending",
            "pending", "pending", pairing.introduction_message,
        ),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return _pairing_row_to_response(row)


@app.get("/pairings", response_model=List[PairingResponse])
async def list_pairings(
    candidate_id: Optional[str] = Query(None),
    position_id: Optional[str] = Query(None),
    pairing_status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conn = get_conn()
    cur = conn.cursor()
    query = "SELECT p.id, p.match_id, p.candidate_id, p.position_id, p.match_score, p.pairing_status, p.candidate_outreach_status, p.employer_outreach_status, p.introduction_message, p.candidate_response, p.employer_response, p.outreach_notes, p.created_at, p.updated_at FROM cupid.pairings p WHERE 1=1"
    params: List[Any] = []
    if candidate_id:
        query += " AND p.candidate_id = %s"
        params.append(candidate_id)
    if position_id:
        query += " AND p.position_id = %s"
        params.append(position_id)
    if pairing_status:
        query += " AND p.pairing_status = %s"
        params.append(pairing_status)
    query += " ORDER BY p.created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_pairing_row_to_response(r) for r in rows]


@app.get("/pairings/{pairing_id}", response_model=PairingResponse)
async def get_pairing(pairing_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT p.id, p.match_id, p.candidate_id, p.position_id, p.match_score, p.pairing_status, p.candidate_outreach_status, p.employer_outreach_status, p.introduction_message, p.candidate_response, p.employer_response, p.outreach_notes, p.created_at, p.updated_at FROM cupid.pairings p WHERE p.id = %s",
        (pairing_id,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Pairing not found")
    return _pairing_row_to_response(row)


def _pairing_row_to_response(row) -> PairingResponse:
    return PairingResponse(
        id=str(row[0]), match_id=str(row[1]), candidate_id=str(row[2]),
        position_id=str(row[3]), match_score=float(row[4]),
        pairing_status=row[5], candidate_outreach_status=row[6],
        employer_outreach_status=row[7], introduction_message=row[8],
        candidate_response=row[9], employer_response=row[10],
        outreach_notes=row[11],
        created_at=row[12].isoformat() if row[12] else None,
        updated_at=row[13].isoformat() if row[13] else None,
    )


# ---------------------------------------------------------------------------
# Match generation endpoint (triggers matching engine)
# ---------------------------------------------------------------------------
@app.post("/matches/generate")
async def generate_matches(
    candidate_id: Optional[str] = Query(None),
    position_id: Optional[str] = Query(None),
    min_score: float = Query(0.5, ge=0, le=1),
):
    """Trigger the matching engine to compute matches between candidates and positions."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            resp = await client.post(
                f"{MATCHING_ENGINE_URL}/matches/generate",
                json={
                    "candidate_id": candidate_id,
                    "position_id": position_id,
                    "min_score": min_score,
                },
            )
            if resp.status_code >= 400:
                raise HTTPException(
                    status_code=resp.status_code,
                    detail=f"Matching engine error: {resp.text}",
                )
            return resp.json()
        except httpx.ConnectError:
            # Fallback: matching engine not running as separate service,
            # try local computation (placeholder)
            raise HTTPException(
                status_code=503,
                detail="Matching engine service not available",
            )


# ---------------------------------------------------------------------------
# Pairing introduction endpoint (triggers matchmaker)
# ---------------------------------------------------------------------------
@app.post("/pairings/introduce")
async def introduce_pairings(
    match_id: Optional[str] = Query(None),
    min_score: float = Query(0.7, ge=0, le=1),
):
    """Trigger the matchmaker to create pairings from high-scoring matches."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            resp = await client.post(
                f"{MATCHMAKER_SERVICE_URL}/pairings/introduce",
                json={"match_id": match_id, "min_score": min_score},
            )
            if resp.status_code >= 400:
                raise HTTPException(
                    status_code=resp.status_code,
                    detail=f"Matchmaker service error: {resp.text}",
                )
            return resp.json()
        except httpx.ConnectError:
            raise HTTPException(
                status_code=503,
                detail="Matchmaker service not available",
            )


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------
@app.get("/stats")
async def stats():
    conn = get_conn()
    cur = conn.cursor()
    stats = {}
    for table in ["industries", "positions", "candidates", "matches", "pairings"]:
        cur.execute(f"SELECT count(*) FROM cupid.{table}")
        stats[table] = cur.fetchone()[0]
    cur.close()
    conn.close()
    return {"service": "cupid", "counts": stats}
