import psycopg2

conn = psycopg2.connect("postgres://postgres@127.0.0.1:5432/xmrt_suite")
cur = conn.cursor()

WEIGHTS = {"skills":0.25,"location":0.15,"rate":0.20,"availability":0.10,
           "clearance":0.10,"experience":0.10,"industry":0.10}

def skills_score(cand_skills, pos_skills):
    if not pos_skills:
        return 0.0
    cset = {s.lower() for s in cand_skills}
    pset = {s.lower() for s in pos_skills}
    if not pset:
        return 0.0
    return len(cset & pset) / len(cset | pset)

def location_score(cand_loc, pos_loc):
    if not cand_loc or not pos_loc:
        return 0.5
    if cand_loc.lower() == pos_loc.lower():
        return 1.0
    if "remote" in cand_loc.lower() or "remote" in pos_loc.lower():
        return 0.8
    return 0.0

def rate_score(cand_rate, pos_min, pos_max):
    if cand_rate is None or pos_min is None or pos_max is None:
        return 0.5
    cr = float(cand_rate); rmin = float(pos_min); rmax = float(pos_max)
    if rmin <= cr <= rmax:
        return 1.0
    if cr < rmin:
        return max(0.0, cr / rmin) if rmin > 0 else 0.0
    return max(0.0, rmax / cr) if cr > 0 else 0.0

def availability_score(cand_avail, pos_avail):
    if not cand_avail or not pos_avail:
        return 0.5
    ca = cand_avail.lower(); pa = pos_avail.lower()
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

def clearance_score(cand_clearance, pos_clearance):
    if not pos_clearance:
        return 1.0
    if not cand_clearance:
        return 0.0
    if cand_clearance.upper() == pos_clearance.upper():
        return 1.0
    hierarchy = {"TS": 3, "S": 2, "C": 1, "NONE": 0}
    cl = hierarchy.get(cand_clearance.upper(), 0)
    pl = hierarchy.get(pos_clearance.upper(), 0)
    return 1.0 if cl >= pl else 0.3

# Load candidates
cur.execute("SELECT id, name, skills, location, rate, clearance, availability FROM cupid.candidates WHERE status='active'")
candidates = cur.fetchall()

# Load positions
cur.execute("SELECT id, title, required_skills, location, rate_min, rate_max, clearance_required, availability_needed FROM cupid.positions WHERE status='open'")
positions = cur.fetchall()

matches_written = 0
for cand in candidates:
    cid, cname, cskills, clocation, crate, ccclearance, cavail = cand
    cskills = cskills or []
    for pos in positions:
        pid, ptitle, poskills, plocation, prmin, prmax, pclearance, pavail = pos
        poskills = poskills or []

        cur.execute("SELECT id FROM cupid.matches WHERE candidate_id=%s AND position_id=%s", (cid, pid))
        if cur.fetchone():
            continue

        s = skills_score(cskills, poskills)
        l = location_score(clocation, plocation)
        r = rate_score(crate, prmin, prmax)
        a = availability_score(cavail, pavail)
        c = clearance_score(ccclearance, pclearance)
        e = 1.0  # experience not tracked per-candidate in seed data
        i = 1.0  # industry alignment

        match_score = round(
            WEIGHTS["skills"]*s + WEIGHTS["location"]*l + WEIGHTS["rate"]*r +
            WEIGHTS["availability"]*a + WEIGHTS["clearance"]*c +
            WEIGHTS["experience"]*e + WEIGHTS["industry"]*i, 4)

        reasoning = []
        if s > 0.5: reasoning.append(f"skills={s:.0%}")
        if l >= 0.8: reasoning.append("location compatible")
        if r >= 0.8: reasoning.append("rate within range")
        if a >= 0.8: reasoning.append("availability aligned")
        if c >= 1.0: reasoning.append("clearance match")
        if not reasoning: reasoning.append("moderate fit")

        cur.execute(
            """INSERT INTO cupid.matches
               (candidate_id, position_id, match_score, skills_score, location_score,
                rate_score, availability_score, clearance_score, experience_score,
                industry_score, reasoning, ai_model_used)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (candidate_id, position_id) DO UPDATE
               SET match_score=EXCLUDED.match_score, skills_score=EXCLUDED.skills_score,
                   location_score=EXCLUDED.location_score, rate_score=EXCLUDED.rate_score,
                   availability_score=EXCLUDED.availability_score,
                   clearance_score=EXCLUDED.clearance_score,
                   experience_score=EXCLUDED.experience_score,
                   industry_score=EXCLUDED.industry_score,
                   reasoning=EXCLUDED.reasoning, ai_model_used=EXCLUDED.ai_model_used,
                   created_at=NOW()""",
            (cid, pid, match_score, round(s,4), round(l,4), round(r,4), round(a,4),
             round(c,4), round(e,4), round(i,4),
             f"AI-computed: {', '.join(reasoning)}", "cupid-matching-v1"),
        )
        matches_written += 1

conn.commit()

# Matchmaker: greedy one-to-one pairing
cur.execute("SELECT id, candidate_id, position_id, match_score FROM cupid.matches WHERE match_score >= 0.5 ORDER BY match_score DESC, id ASC")
matches = cur.fetchall()

used_candidates = set()
used_positions = set()
pairings_written = 0

for match_id, cand_id, pos_id, score in matches:
    if cand_id in used_candidates or pos_id in used_positions:
        continue
    used_candidates.add(cand_id)
    used_positions.add(pos_id)
    cur.execute(
        """INSERT INTO cupid.pairings
           (match_id, candidate_id, position_id, match_score,
            pairing_status, candidate_outreach_status, employer_outreach_status,
            outreach_notes, created_at, updated_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
           ON CONFLICT (candidate_id, position_id) DO UPDATE
           SET match_score=EXCLUDED.match_score, updated_at=NOW()""",
        (match_id, cand_id, pos_id, float(score), "pending", "pending", "pending",
         f"Auto-paired by Cupid matchmaker. Score {float(score):.4f}."),
    )
    pairings_written += 1

conn.commit()
cur.close()
conn.close()
print(f"Matches: {matches_written}, Pairings: {pairings_written}")
