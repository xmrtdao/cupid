"""Cupid Matching Engine — AI-powered match scoring.

Computes match scores between candidates and positions across multiple
dimensions:
  - skills overlap (weighted 40%)
  - location compatibility (20%)
  - rate compatibility (20%)
  - availability alignment (10%)
  - clearance match (5%)
  - experience level (5%)

Uses AI model registry to track which model produced each match.
Can run standalone or as part of the Cupid matchmaker ecosystem.
"""

import os
import sys
import json
import math
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import psycopg2

DB_DSN = os.getenv("CUPID_DSN", "postgres://postgres@127.0.0.1:5432/xmrt_suite")
SERVICE_PORT = int(os.getenv("MATCHING_ENGINE_PORT", "8083"))


def get_conn():
    return psycopg2.connect(DB_DSN)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.matches")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"WARNING: Database connectivity check failed: {e}")
    yield


app = FastAPI(
    title="Cupid Matching Engine",
    description="AI-powered match scoring between candidates and positions.",
    version="1.0.0",
    lifespan=lifespan,
)


class MatchGenerateRequest(BaseModel):
    candidate_id: Optional[str] = None
    position_id: Optional[str] = None
    min_score: float = Field(0.5, ge=0, le=1)
    force_recompute: bool = False


class MatchScoreDetail(BaseModel):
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
    reasoning: str


# Scoring weights (sum to 1.0)
WEIGHTS = {
    "skills": 0.25,
    "location": 0.15,
    "rate": 0.20,
    "availability": 0.10,
    "clearance": 0.10,
    "experience": 0.10,
    "industry": 0.10,
}


def skills_score(cand_skills: List[str], pos_skills: List[str]) -> float:
    """Jaccard overlap of skill sets."""
    if not pos_skills:
        return 0.0
    cset = {s.lower() for s in cand_skills}
    pset = {s.lower() for s in pos_skills}
    if not pset:
        return 0.0
    intersection = len(cset & pset)
    union = len(cset | pset)
    return intersection / union if union > 0 else 0.0


def location_score(cand_loc: Optional[str], pos_loc: Optional[str]) -> float:
    if not cand_loc or not pos_loc:
        return 0.5
    if cand_loc.lower() == pos_loc.lower():
        return 1.0
    if "remote" in cand_loc.lower() or "remote" in pos_loc.lower():
        return 0.8
    return 0.0


def rate_score(cand_rate: Optional[float], pos_min: Optional[float], pos_max: Optional[float]) -> float:
    if cand_rate is None or pos_min is None or pos_max is None:
        return 0.5
    if pos_min <= cand_rate <= pos_max:
        return 1.0
    if cand_rate < pos_min:
        return max(0.0, cand_rate / pos_min) if pos_min > 0 else 0.0
    return max(0.0, pos_max / cand_rate) if cand_rate > 0 else 0.0


def availability_score(cand_avail: Optional[str], pos_avail: Optional[str]) -> float:
    if not cand_avail or not pos_avail:
        return 0.5
    ca = cand_avail.lower()
    pa = pos_avail.lower()
    if ca == pa:
        return 1.0
    for t in ("contract", "freelance"):
        if t in ca and t in pa:
            return 1.0
    if "full-time" in ca and "full-time" in pa:
        return 1.0
    if "part-time" in ca and "part-time" in pa:
        return 1.0
    return 0.3


def clearance_score(cand_clearance: Optional[str], pos_clearance: Optional[str]) -> float:
    if not pos_clearance:
        return 1.0  # no clearance required
    if not cand_clearance:
        return 0.0  # position requires clearance, candidate has none
    if cand_clearance.upper() == pos_clearance.upper():
        return 1.0
    # Hierarchy: TS > S > C > none
    hierarchy = {"TS": 3, "S": 2, "C": 1, "NONE": 0}
    cand_level = hierarchy.get(cand_clearance.upper(), 0)
    pos_level = hierarchy.get(pos_clearance.upper(), 0)
    if cand_level >= pos_level:
        return 1.0
    return 0.3


def experience_score(cand_years: Optional[float], pos_min_years: Optional[int]) -> float:
    if pos_min_years is None:
        return 1.0
    if cand_years is None:
        return 0.5
    if cand_years >= pos_min_years:
        return 1.0
    return cand_years / pos_min_years if pos_min_years > 0 else 0.0


def industry_score(cand_industry_id: Optional[str], pos_industry_id: Optional[str]) -> float:
    if not pos_industry_id:
        return 1.0
    if not cand_industry_id:
        return 0.5
    if cand_industry_id == pos_industry_id:
        return 1.0
    return 0.0


def get_active_ai_model(cur) -> Optional[Dict[str, Any]]:
    cur.execute(
        "SELECT id, model_name, model_provider, model_version, capabilities FROM cupid.ai_model_registry WHERE is_active = TRUE ORDER BY created_at DESC LIMIT 1"
    )
    row = cur.fetchone()
    if not row:
        return None
    return {
        "id": str(row[0]),
        "model_name": row[1],
        "model_provider": row[2],
        "model_version": row[3],
        "capabilities": row[4] or [],
    }


def compute_match(candidate: Dict[str, Any], position: Dict[str, Any], ai_model: Optional[Dict[str, Any]]) -> MatchScoreDetail:
    cand_skills = candidate.get("skills") or []
    pos_skills = position.get("required_skills") or []
    s = skills_score(cand_skills, pos_skills)
    l = location_score(candidate.get("location"), position.get("location"))
    r = rate_score(candidate.get("rate"), position.get("rate_min"), position.get("rate_max"))
    a = availability_score(candidate.get("availability"), position.get("availability_needed"))
    c = clearance_score(candidate.get("clearance"), position.get("clearance_required"))
    e = experience_score(candidate.get("experience_years"), position.get("experience_min_years"))
    i = industry_score(candidate.get("industry_id"), position.get("industry_id"))

    match_score = round(
        WEIGHTS["skills"] * s +
        WEIGHTS["location"] * l +
        WEIGHTS["rate"] * r +
        WEIGHTS["availability"] * a +
        WEIGHTS["clearance"] * c +
        WEIGHTS["experience"] * e +
        WEIGHTS["industry"] * i,
        4,
    )

    reasoning_parts = []
    if s > 0.5:
        reasoning_parts.append(f"strong skills overlap ({s:.0%})")
    if l >= 0.8:
        reasoning_parts.append("location compatible")
    if r >= 0.8:
        reasoning_parts.append("rate within range")
    if a >= 0.8:
        reasoning_parts.append("availability aligned")
    if c >= 1.0:
        reasoning_parts.append("clearance match")
    if not reasoning_parts:
        reasoning_parts.append("moderate overall fit")

    return MatchScoreDetail(
        candidate_id=str(candidate["id"]),
        position_id=str(position["id"]),
        match_score=match_score,
        skills_score=round(s, 4),
        location_score=round(l, 4),
        rate_score=round(r, 4),
        availability_score=round(a, 4),
        clearance_score=round(c, 4),
        experience_score=round(e, 4),
        industry_score=round(i, 4),
        reasoning=", ".join(reasoning_parts),
    )


@app.get("/health")
async def health():
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.matches")
        cur.close()
        conn.close()
        return {"status": "ok", "service": "matching-engine"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "degraded", "error": str(e)})


@app.get("/models")
async def list_models():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, model_name, model_provider, model_version, capabilities, is_active, created_at FROM cupid.ai_model_registry ORDER BY created_at DESC"
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [
        {
            "id": str(r[0]), "model_name": r[1], "model_provider": r[2],
            "model_version": r[3], "capabilities": r[4] or [],
            "is_active": r[5], "created_at": r[6].isoformat() if r[6] else None,
        }
        for r in rows
    ]


@app.post("/models", status_code=201)
async def register_model(
    model_name: str = Query(...),
    model_provider: str = Query(...),
    model_version: Optional[str] = Query(None),
    capabilities: List[str] = Query([]),
    set_active: bool = Query(False),
):
    conn = get_conn()
    cur = conn.cursor()
    if set_active:
        cur.execute("UPDATE cupid.ai_model_registry SET is_active = FALSE")
    cur.execute(
        """INSERT INTO cupid.ai_model_registry
           (model_name, model_provider, model_version, capabilities, is_active)
           VALUES (%s,%s,%s,%s,%s)
           RETURNING id, model_name, model_provider, model_version, capabilities, is_active, created_at""",
        (model_name, model_provider, model_version, json.dumps(capabilities), set_active),
    )
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return {
        "id": str(row[0]), "model_name": row[1], "model_provider": row[2],
        "model_version": row[3], "capabilities": row[4] or [],
        "is_active": row[5], "created_at": row[6].isoformat() if row[6] else None,
    }


@app.post("/matches/generate")
async def generate_matches(request: MatchGenerateRequest):
    conn = get_conn()
    cur = conn.cursor()

    # Load candidates
    cand_query = "SELECT id, name, email, phone, location, candidate_type, industry_id, skills, certifications, clearance, experience_years, rate, rate_currency, availability, resume_url, linkedin_url, portfolio_url, status FROM cupid.candidates WHERE status = 'active'"
    cand_params: List[Any] = []
    if request.candidate_id:
        cand_query += " AND id = %s"
        cand_params.append(request.candidate_id)
    cur.execute(cand_query, cand_params)
    candidates = cur.fetchall()
    cand_cols = [d[0] for d in cur.description]

    # Load positions
    pos_query = "SELECT id, title, description, position_type, industry_id, location, rate_min, rate_max, rate_currency, clearance_required, required_skills, preferred_skills, experience_min_years, availability_needed, employer_name, employer_contact, source_url, status FROM cupid.positions WHERE status = 'open'"
    pos_params: List[Any] = []
    if request.position_id:
        pos_query += " AND id = %s"
        pos_params.append(request.position_id)
    cur.execute(pos_query, pos_params)
    positions = cur.fetchall()
    pos_cols = [d[0] for d in cur.description]

    ai_model = get_active_ai_model(cur)

    # Compute matches
    results: List[MatchScoreDetail] = []
    written = 0

    for cand_row in candidates:
        cand = dict(zip(cand_cols, cand_row))
        for pos_row in positions:
            pos = dict(zip(pos_cols, pos_row))

            # Skip if match already exists and not forcing recompute
            if not request.force_recompute:
                cur.execute(
                    "SELECT id FROM cupid.matches WHERE candidate_id = %s AND position_id = %s",
                    (cand["id"], pos["id"]),
                )
                if cur.fetchone():
                    continue

            detail = compute_match(cand, pos, ai_model)
            if detail.match_score >= request.min_score:
                results.append(detail)

                # Upsert match
                cur.execute(
                    """INSERT INTO cupid.matches
                       (candidate_id, position_id, match_score, skills_score,
                        location_score, rate_score, availability_score,
                        clearance_score, experience_score, industry_score,
                        reasoning, ai_model_used)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (candidate_id, position_id) DO UPDATE
                       SET match_score = EXCLUDED.match_score,
                           skills_score = EXCLUDED.skills_score,
                           location_score = EXCLUDED.location_score,
                           rate_score = EXCLUDED.rate_score,
                           availability_score = EXCLUDED.availability_score,
                           clearance_score = EXCLUDED.clearance_score,
                           experience_score = EXCLUDED.experience_score,
                           industry_score = EXCLUDED.industry_score,
                           reasoning = EXCLUDED.reasoning,
                           ai_model_used = EXCLUDED.ai_model_used,
                           created_at = NOW()""",
                    (
                        cand["id"], pos["id"], detail.match_score,
                        detail.skills_score, detail.location_score,
                        detail.rate_score, detail.availability_score,
                        detail.clearance_score, detail.experience_score,
                        detail.industry_score, detail.reasoning,
                        ai_model["model_name"] if ai_model else None,
                    ),
                )
                written += 1

    conn.commit()
    cur.close()
    conn.close()

    return {
        "status": "ok",
        "candidates_evaluated": len(candidates),
        "positions_evaluated": len(positions),
        "matches_written": written,
        "min_score": request.min_score,
        "matches": [
            {
                "candidate_id": r.candidate_id,
                "position_id": r.position_id,
                "match_score": r.match_score,
                "reasoning": r.reasoning,
            }
            for r in results
        ],
    }


@app.get("/matches", response_model=List[dict])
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
        {
            "id": str(r[0]), "candidate_id": str(r[1]), "position_id": str(r[2]),
            "match_score": float(r[3]), "skills_score": float(r[4]),
            "location_score": float(r[5]), "rate_score": float(r[6]),
            "availability_score": float(r[7]), "clearance_score": float(r[8]),
            "experience_score": float(r[9]), "industry_score": float(r[10]),
            "reasoning": r[11], "ai_model_used": r[12],
            "created_at": r[13].isoformat() if r[13] else None,
        }
        for r in rows
    ]


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=SERVICE_PORT)
