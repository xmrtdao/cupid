import psycopg2
import json

conn = psycopg2.connect("postgres://postgres@127.0.0.1:5432/xmrt_suite")
cur = conn.cursor()

cur.execute("SELECT id, name FROM cupid.industries")
industry_map = {name: str(iid) for iid, name in cur.fetchall()}

positions = [
    ("Senior Backend Engineer", "Build scalable backend services", "job_vacancy",
     industry_map["Technology"], "Austin, TX", 110.0, 150.0, "USD", None,
     ["Python", "PostgreSQL", "AWS", "Docker"], ["Kubernetes", "Terraform"], 4, "Full-time",
     "TechFlow Inc", "hiring@techflow.com", "https://techflow.com/jobs/backend"),
    ("Frontend Lead", "Lead frontend architecture", "job_vacancy",
     industry_map["Technology"], "Remote", 130.0, 170.0, "USD", None,
     ["TypeScript", "React", "Node.js"], ["GraphQL", "AWS"], 5, "Contract",
     "WebScale Labs", "jobs@webscale.com", "https://webscale.com/careers"),
    ("ML Engineer", "Build ML infrastructure", "job_vacancy",
     industry_map["Technology"], "Seattle, WA", 150.0, 200.0, "USD", "TS",
     ["Python", "Machine Learning", "PyTorch", "Kubernetes"], ["AWS"], 4, "Full-time",
     "AI Dynamics", "careers@aidynamics.com", "https://aidynamics.com/jobs"),
    ("Federal Cloud Migration RFP", "Migrate federal agency workloads to secure cloud", "government_rfp",
     industry_map["Government & Public Sector"], "Washington, DC", 200.0, 250.0, "USD", "TS",
     ["AWS", "Kubernetes", "Terraform", "Python", "Security"], ["FedRAMP", "CISSP"], 8, "Contract",
     "General Services Administration", "rfp@gsa.gov", "https://sam.gov/opp/cloud-migration-2026"),
    ("Defense Cybersecurity Contract", "Cybersecurity assessment and hardening for DoD systems", "government_rfp",
     industry_map["Defense & Aerospace"], "Fort Meade, MD", 180.0, 220.0, "USD", "TS",
     ["Cybersecurity", "Python", "Network Security", "Risk Assessment"], ["CISSP", "CEH"], 10, "Contract",
     "Department of Defense", "contracts@dod.mil", "https://sam.gov/opp/dod-cyber-2026"),
    ("DevOps Contractor", "CI/CD pipeline and infrastructure automation", "contract_opportunity",
     industry_map["Technology"], "Remote", 120.0, 160.0, "USD", None,
     ["Go", "Kubernetes", "Terraform", "AWS", "Python"], ["HashiCorp Terraform"], 5, "Contract",
     "CloudOps Inc", "contracts@cloudops.com", "https://cloudops.com/contracts/devops"),
    ("Data Analytics Contractor", "Healthcare data analytics and reporting", "contract_opportunity",
     industry_map["Healthcare"], "Chicago, IL", 100.0, 130.0, "USD", None,
     ["Python", "SQL", "Tableau", "Healthcare Analytics"], ["HIPAA"], 3, "Part-time",
     "HealthData Partners", "work@healthdatapartners.com", "https://healthdatapartners.com/contracts"),
    ("Legal Translation Freelance", "Spanish-English legal document translation", "contract_opportunity",
     industry_map["Professional Services"], "Miami, FL", 60.0, 90.0, "USD", None,
     ["Spanish", "English", "Legal Research", "Contract Drafting"], ["Notary Public"], 2, "Part-time",
     "CrossBorder Legal", "jobs@crossborder.law", "https://crossborder.law/freelance"),
    ("Renewable Energy Analyst", "Solar and wind project analysis", "contract_opportunity",
     industry_map["Energy & Utilities"], "Denver, CO", 95.0, 125.0, "USD", None,
     ["Python", "Data Analysis", "Renewable Energy", "GIS"], ["LEED Green Associate"], 3, "Contract",
     "GreenGrid Solutions", "hiring@greengrid.com", "https://greengrid.com/jobs/analyst"),
]

count = 0
for (title, desc, ptype, iid, location, rmin, rmax, cur_curr, clearance,
     req_skills, pref_skills, exp_min, avail, employer, contact, url) in positions:
    cur.execute(
        """INSERT INTO cupid.positions
           (title, description, position_type, industry_id, location, rate_min, rate_max,
            rate_currency, clearance_required, required_skills, preferred_skills,
            experience_min_years, availability_needed, employer_name, employer_contact,
            source_url, status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT DO NOTHING RETURNING id""",
        (title, desc, ptype, iid, location, rmin, rmax, cur_curr, clearance,
         json.dumps(req_skills), json.dumps(pref_skills), exp_min, avail,
         employer, contact, url, "open"),
    )
    if cur.fetchone():
        count += 1
conn.commit()
cur.close()
conn.close()
print(f"Seeded {count} positions")
