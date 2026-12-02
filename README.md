# Cupid — AI-Driven Matchmaker Service

Cupid is an AI-powered matchmaker that intelligently connects:
- **Jobseekers** with **job vacancies**
- **Contractors** with **government RFPs** and contract opportunities
- **Freelancers** with project work across **all industries**

Cupid is primarily a feature of [jobbymcjobberson.com](https://jobbymcjobberson.com) but is designed to run as a **fully independent, standalone service** with its own API, database, and AI matching engine.

## Architecture

Cupid is built as a collection of independent microservices:

| Service | Port | Responsibility |
|---------|------|----------------|
| `api` | 8080 | REST gateway — unified entry point for all Cupid resources |
| `candidate-service` | 8081 | Jobseeker/contractor profile management |
| `position-service` | 8082 | Job vacancy, government RFP, contract opportunity management |
| `matching-engine` | 8083 | AI-powered match scoring across 7 dimensions |
| `matchmaker` | 8084 | Introduction pairing + outreach tracking |

### Data Model (PostgreSQL, `cupid` schema)

- **industries** — All industries Cupid serves (with NAICS codes)
- **positions** — Job vacancies, government RFPs, contract opportunities
- **candidates** — Jobseekers, contractors, freelancers
- **matches** — AI-computed match scores between candidates and positions
- **pairings** — Introductions made + outreach tracking to both sides
- **ai_model_registry** — Tracks which AI model produced each match

## Scoring Dimensions

The matching engine computes a weighted composite score:

| Dimension | Weight |
|-----------|--------|
| Skills overlap | 25% |
| Rate compatibility | 20% |
| Location compatibility | 15% |
| Availability alignment | 10% |
| Clearance match | 10% |
| Experience level | 10% |
| Industry alignment | 10% |

## Quick Start

### Prerequisites
- PostgreSQL 14+ with the `cupid` schema (see `scripts/create_schema.sql`)
- Python 3.10+

### Install
```bash
pip install -r requirements.txt
```

### Run Standalone Services
```bash
# Terminal 1 — API gateway
cd src/api && python main.py

# Terminal 2 — Candidate service
cd src/candidate-service && python service.py

# Terminal 3 — Position service
cd src/position-service && python service.py

# Terminal 4 — Matching engine
cd src/matching-engine && python service.py

# Terminal 5 — Matchmaker
cd src/matchmaker && python service.py
```

### Run All-in-One (API Gateway Only)
The API gateway at `src/api/main.py` includes all endpoints directly and can run standalone:
```bash
cd src/api && python main.py
```

## API Endpoints

### Industries
- `POST /industries` — Register an industry
- `GET /industries` — List all industries

### Positions (job vacancies, government RFPs, contracts)
- `POST /positions` — Create a position
- `GET /positions` — List positions (filter by type, industry, status, skill, location)
- `GET /positions/{id}` — Get a position

### Candidates (jobseekers, contractors, freelancers)
- `POST /candidates` — Create a candidate profile
- `GET /candidates` — List candidates (filter by type, industry, status, skill)
- `GET /candidates/{id}` — Get a candidate
- `PATCH /candidates/{id}` — Update a candidate
- `DELETE /candidates/{id}` — Delete a candidate

### Matches (AI scoring)
- `GET /matches` — List matches (filter by candidate, position, min score)
- `GET /matches/{id}` — Get a match
- `POST /matches/generate` — Trigger match generation

### Pairings (introductions + outreach)
- `POST /pairings` — Create a pairing from a match
- `GET /pairings` — List pairings (filter by status, outreach status)
- `GET /pairings/{id}` — Get a pairing
- `PATCH /pairings/{id}/outreach` — Update outreach status
- `POST /pairings/introduce` — Batch-create pairings from matches
- `DELETE /pairings/{id}` — Delete a pairing

### System
- `GET /health` — Health check
- `GET /stats` — Service statistics
- `POST /models` — Register an AI model
- `GET /models` — List AI models

## Deployment

### As a Jobby Feature
Cupid integrates with jobbymcjobberson.com as a matchmaker layer. Jobby's candidates and positions flow into Cupid's matching engine, and Cupid's pairings feed back into Jobby's outreach pipeline.

### Standalone
Each service runs independently with its own port and database connection. Services communicate via HTTP when deployed separately, or the API gateway can run monolithically.

### Docker
```bash
docker build -t cupid-api src/api/
docker run -p 8080:8080 cupid-api
```

## Repository

- Local: `Desktop/xmrtdao/Cupid` (Windows)
- GitHub: `github.com/xmrtdao/cupid`

## License

MIT
