import psycopg2
import json

conn = psycopg2.connect("postgres://postgres@127.0.0.1:5432/xmrt_suite")
cur = conn.cursor()

cur.execute("SELECT id, name FROM cupid.industries")
industry_map = {name: str(iid) for iid, name in cur.fetchall()}

candidates = [
    ("Alice Rivera", "alice.rivera@email.com", "555-0101", "Austin, TX", "jobseeker",
     industry_map["Technology"], ["Python", "PostgreSQL", "AWS", "Docker", "Kubernetes"],
     ["AWS Solutions Architect", "Certified Kubernetes Administrator"], None, 5.0, 130.0, "USD", "Full-time",
     "https://linkedin.com/in/alicerivera", None, "active"),
    ("Marcus Chen", "marcus.chen@email.com", "555-0102", "Remote", "jobseeker",
     industry_map["Technology"], ["TypeScript", "React", "Node.js", "GraphQL", "AWS"],
     ["AWS Developer"], None, 4.0, 145.0, "USD", "Contract",
     "https://linkedin.com/in/marcuschen", None, "active"),
    ("Sophia Kim", "sophia.kim@email.com", "555-0103", "Seattle, WA", "jobseeker",
     industry_map["Technology"], ["Python", "Machine Learning", "PyTorch", "Kubernetes", "AWS"],
     ["TensorFlow Developer"], "TS", 6.0, 165.0, "USD", "Full-time",
     "https://linkedin.com/in/sophiakim", None, "active"),
    ("Diego Mendez", "diego.mendez@email.com", "555-0104", "Dallas, TX", "contractor",
     industry_map["Technology"], ["Java", "Spring Boot", "Microservices", "SQL", "AWS"],
     ["Oracle Java SE 11"], "S", 8.0, 150.0, "USD", "Contract",
     "https://linkedin.com/in/diegomendez", None, "active"),
    ("Elena Volkova", "elena.volkova@email.com", "555-0105", "Remote", "contractor",
     industry_map["Technology"], ["Go", "Kubernetes", "Terraform", "AWS", "Python"],
     ["HashiCorp Terraform Associate"], "TS", 7.0, 160.0, "USD", "Contract",
     "https://linkedin.com/in/elenavolkova", None, "active"),
    ("Rachel Adams", "rachel.adams@email.com", "555-0106", "Chicago, IL", "jobseeker",
     industry_map["Healthcare"], ["Python", "SQL", "Tableau", "Healthcare Analytics", "HIPAA"],
     ["CPHIMS"], None, 3.0, 95.0, "USD", "Full-time",
     "https://linkedin.com/in/racheladams", None, "active"),
    ("James Wilson", "james.wilson@email.com", "555-0107", "Washington, DC", "jobseeker",
     industry_map["Government & Public Sector"], ["Python", "Project Management", "Policy Analysis", "SQL"],
     ["PMP"], "TS", 9.0, 140.0, "USD", "Full-time",
     "https://linkedin.com/in/jameswilson", None, "active"),
    ("Maria Garcia", "maria.garcia@email.com", "555-0108", "Miami, FL", "freelancer",
     industry_map["Professional Services"], ["Spanish", "English", "Legal Research", "Contract Drafting"],
     ["Notary Public"], None, 5.0, 85.0, "USD", "Part-time",
     "https://linkedin.com/in/mariagarcia", None, "active"),
    ("David Park", "david.park@email.com", "555-0109", "Denver, CO", "freelancer",
     industry_map["Energy & Utilities"], ["Python", "Data Analysis", "Renewable Energy", "GIS"],
     ["LEED Green Associate"], None, 4.0, 110.0, "USD", "Contract",
     "https://linkedin.com/in/davidpark", None, "active"),
]

count = 0
for (name, email, phone, location, ctype, iid, skills, certs, clearance,
     exp, rate, cur_curr, avail, linkedin, portfolio, status) in candidates:
    cur.execute(
        """INSERT INTO cupid.candidates
           (name, email, phone, location, candidate_type, industry_id, skills,
            certifications, clearance, experience_years, rate, rate_currency,
            availability, linkedin_url, portfolio_url, status)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT DO NOTHING RETURNING id""",
        (name, email, phone, location, ctype, iid, json.dumps(skills),
         json.dumps(certs), clearance, exp, rate, cur_curr, avail, linkedin, portfolio, status),
    )
    if cur.fetchone():
        count += 1
conn.commit()
cur.close()
conn.close()
print(f"Seeded {count} candidates")
