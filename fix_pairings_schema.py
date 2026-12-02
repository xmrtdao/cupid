import psycopg2

conn = psycopg2.connect("postgres://postgres@127.0.0.1:5432/xmrt_suite")
cur = conn.cursor()

# Check columns in cupid.pairings
cur.execute("""
    SELECT column_name, data_type, is_nullable 
    FROM information_schema.columns 
    WHERE table_schema='cupid' AND table_name='pairings'
    ORDER BY ordinal_position
""")
cols = cur.fetchall()
print("cupid.pairings columns:")
for c in cols:
    print(f"  {c[0]}: {c[1]} ({c[2]})")

# Add missing columns if needed
col_names = {c[0] for c in cols}

if "match_score" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN match_score NUMERIC NOT NULL DEFAULT 0")
    print("Added match_score column")

if "pairing_status" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN pairing_status TEXT NOT NULL DEFAULT 'pending'")
    print("Added pairing_status column")

if "candidate_outreach_status" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN candidate_outreach_status TEXT NOT NULL DEFAULT 'pending'")
    print("Added candidate_outreach_status column")

if "employer_outreach_status" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN employer_outreach_status TEXT NOT NULL DEFAULT 'pending'")
    print("Added employer_outreach_status column")

if "introduction_message" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN introduction_message TEXT")
    print("Added introduction_message column")

if "outreach_notes" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN outreach_notes TEXT")
    print("Added outreach_notes column")

if "created_at" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN created_at TIMESTAMPTZ DEFAULT NOW()")
    print("Added created_at column")

if "updated_at" not in col_names:
    cur.execute("ALTER TABLE cupid.pairings ADD COLUMN updated_at TIMESTAMPTZ DEFAULT NOW()")
    print("Added updated_at column")

# Add UNIQUE constraint if not exists
cur.execute("""
    SELECT conname FROM pg_constraint 
    WHERE conrelid = 'cupid.pairings'::regclass AND contype = 'u'
""")
unique_constraints = cur.fetchall()
has_unique_candidate_position = any('candidate_id' in c[0] and 'position_id' in c[0] for c in unique_constraints)
if not has_unique_candidate_position:
    cur.execute("ALTER TABLE cupid.pairings ADD CONSTRAINT pairings_candidate_position_unique UNIQUE (candidate_id, position_id)")
    print("Added UNIQUE constraint on (candidate_id, position_id)")

conn.commit()
cur.close()
conn.close()
print("Schema fix complete")
