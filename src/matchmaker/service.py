"""Cupid Matchmaker Service — introduction pairing + outreach tracking.

Creates pairings from high-scoring matches using greedy one-to-one
assignment (no double-booking either side), and tracks outreach status
to both candidate and employer.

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
SERVICE_PORT = int(os.getenv("MATCHMAKER_SERVICE_PORT", "8084"))


def get_conn():
    return psycopg2.connect(DB_DSN)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.pairings")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"WARNING: Database connectivity check failed: {e}")
    yield


app = FastAPI(
    title="Cupid Matchmaker Service",
    description="Introduction pairing and outreach tracking for Cupid matches.",
    version="1.0.0",
    lifespan=lifespan,
)


class IntroduceRequest(BaseModel):
    match_id: Optional[str] = None
    min_score: float = Field(0.7, ge=0, le=1)
    dry_run: bool = False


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


@app.get("/health")
async def health():
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM cupid.pairings")
        cur.close()
        conn.close()
        return {"status": "ok", "service": "matchmaker-service"}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "degraded", "error": str(e)})


@app.post("/pairings/introduce")
async def introduce_pairings(request: IntroduceRequest):
    conn = get_conn()
    cur = conn.cursor()

    # Load matches above threshold, ordered by score desc
    query = """
        SELECT m.id, m.candidate_id, m.position_id, m.match_score
        FROM cupid.matches m
        WHERE m.match_score >= %s
    """
    params: List[Any] = [request.min_score]
    if request.match_id:
        query += " AND m.id = %s"
        params.append(request.match_id)
    query += " ORDER BY m.match_score DESC, m.id ASC"
    cur.execute(query, params)
    matches = cur.fetchall()

    if request.dry_run:
        pairings = []
        for match_id, cand_id, pos_id, score in matches:
            pairings.append({
                "match_id": str(match_id),
                "candidate_id": str(cand_id),
                "position_id": str(pos_id),
                "match_score": float(score),
            })
        return {
            "status": "dry_run",
            "matches_above_threshold": len(matches),
            "would_pair": len(pairings),
            "pairings": pairings,
        }

    # Greedy one-to-one assignment
    used_candidates = set()
    used_positions = set()
    written = 0

    for match_id, cand_id, pos_id, score in matches:
        if cand_id in used_candidates or pos_id in used_positions:
            continue
        used_candidates.add(cand_id)
        used_positions.add(pos_id)

        cur.execute(
            """INSERT INTO cupid.pairings
               (match_id, candidate_id, position_id, match_score,
                pairing_status, candidate_outreach_status,
                employer_outreach_status, outreach_notes, created_at, updated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
               ON CONFLICT (candidate_id, position_id) DO UPDATE
               SET match_score = EXCLUDED.match_score,
                   updated_at = NOW()""",
            (
                match_id, cand_id, pos_id, float(score), "pending",
                "pending", "pending",
                f"Auto-paired by Cupid matchmaker. Match score {float(score):.4f}.",
            ),
        )
        written += 1

    conn.commit()

    # Return created pairings
    cur.execute(
        """SELECT p.id, p.match_id, p.candidate_id, p.position_id, p.match_score,
                  p.pairing_status, p.candidate_outreach_status,
                  p.employer_outreach_status, p.introduction_message,
                  p.candidate_response, p.employer_response, p.outreach_notes,
                  p.created_at, p.updated_at
           FROM cupid.pairings p
           WHERE p.created_at >= NOW() - INTERVAL '5 minutes'
           ORDER BY p.match_score DESC"""
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()

    return {
        "status": "ok",
        "matches_evaluated": len(matches),
        "pairings_created": written,
        "pairings": [
            {
                "id": str(r[0]), "match_id": str(r[1]), "candidate_id": str(r[2]),
                "position_id": str(r[3]), "match_score": float(r[4]),
                "pairing_status": r[5], "candidate_outreach_status": r[6],
                "employer_outreach_status": r[7], "introduction_message": r[8],
                "candidate_response": r[9], "employer_response": r[10],
                "outreach_notes": r[11],
                "created_at": r[12].isoformat() if r[12] else None,
                "updated_at": r[13].isoformat() if r[13] else None,
            }
            for r in rows
        ],
    }


@app.get("/pairings", response_model=List[PairingResponse])
async def list_pairings(
    candidate_id: Optional[str] = Query(None),
    position_id: Optional[str] = Query(None),
    pairing_status: Optional[str] = Query(None, pattern="^(pending|introduced|interviewing|hired|declined|expired)$"),
    candidate_outreach: Optional[str] = Query(None, pattern="^(pending|contacted|responded|declined)$"),
    employer_outreach: Optional[str] = Query(None, pattern="^(pending|contacted|responded|declined)$"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    conn = get_conn()
    cur = conn.cursor()
    query = """
        SELECT p.id, p.match_id, p.candidate_id, p.position_id, p.match_score,
               p.pairing_status, p.candidate_outreach_status,
               p.employer_outreach_status, p.introduction_message,
               p.candidate_response, p.employer_response, p.outreach_notes,
               p.created_at, p.updated_at
        FROM cupid.pairings p WHERE 1=1
    """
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
    if candidate_outreach:
        query += " AND p.candidate_outreach_status = %s"
        params.append(candidate_outreach)
    if employer_outreach:
        query += " AND p.employer_outreach_status = %s"
        params.append(employer_outreach)
    query += " ORDER BY p.created_at DESC LIMIT %s OFFSET %s"
    params.extend([limit, offset])
    cur.execute(query, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return [_row_to_response(r) for r in rows]


@app.get("/pairings/{pairing_id}", response_model=PairingResponse)
async def get_pairing(pairing_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """SELECT p.id, p.match_id, p.candidate_id, p.position_id, p.match_score,
                  p.pairing_status, p.candidate_outreach_status,
                  p.employer_outreach_status, p.introduction_message,
                  p.candidate_response, p.employer_response, p.outreach_notes,
                  p.created_at, p.updated_at
           FROM cupid.pairings p WHERE p.id = %s""",
        (pairing_id,),
    )
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Pairing not found")
    return _row_to_response(row)


@app.patch("/pairings/{pairing_id}/outreach")
async def update_outreach(
    pairing_id: str = PathParam(...),
    candidate_outreach_status: Optional[str] = Query(None, pattern="^(pending|contacted|responded|declined)$"),
    employer_outreach_status: Optional[str] = Query(None, pattern="^(pending|contacted|responded|declined)$"),
    pairing_status: Optional[str] = Query(None, pattern="^(pending|introduced|interviewing|hired|declined|expired)$"),
    outreach_notes: Optional[str] = Query(None),
):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id FROM cupid.pairings WHERE id = %s", (pairing_id,))
    if not cur.fetchone():
        cur.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Pairing not found")

    fields = []
    params: List[Any] = []
    if candidate_outreach_status is not None:
        fields.append("candidate_outreach_status = %s")
        params.append(candidate_outreach_status)
    if employer_outreach_status is not None:
        fields.append("employer_outreach_status = %s")
        params.append(employer_outreach_status)
    if pairing_status is not None:
        fields.append("pairing_status = %s")
        params.append(pairing_status)
    if outreach_notes is not None:
        fields.append("outreach_notes = %s")
        params.append(outreach_notes)
    if not fields:
        cur.close()
        conn.close()
        raise HTTPException(status_code=400, detail="No fields to update")
    fields.append("updated_at = NOW()")
    params.append(pairing_id)
    cur.execute(
        f"UPDATE cupid.pairings SET {', '.join(fields)} WHERE id = %s RETURNING id",
        params,
    )
    conn.commit()
    cur.close()
    conn.close()
    return {"status": "ok", "pairing_id": pairing_id}


@app.delete("/pairings/{pairing_id}", status_code=204)
async def delete_pairing(pairing_id: str = PathParam(...)):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM cupid.pairings WHERE id = %s", (pairing_id,))
    conn.commit()
    cur.close()
    conn.close()
    return JSONResponse(status_code=204, content=None)


def _row_to_response(row) -> PairingResponse:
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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=SERVICE_PORT)
