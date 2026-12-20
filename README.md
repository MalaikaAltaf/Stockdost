# StockDost — AI Investment Behavioral Coaching & Portfolio Simulation Platform

![Flutter](https://img.shields.io/badge/Mobile-Flutter%20%2B%20Riverpod-17565A?style=flat-square)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLAlchemy%202.0-17565A?style=flat-square)
![ML](https://img.shields.io/badge/ML%20Engine-LightGBM%20%2B%20TreeSHAP-166534?style=flat-square)
![AI Coach](https://img.shields.io/badge/AI%20Coach-Gemini%202.5%20Flash-237075?style=flat-square)
![Tests](https://img.shields.io/badge/Verification-17%2F17%20Backend%20%7C%204%2F4%20Flutter-166534?style=flat-square)

**StockDost** is a learning-first **Pakistan Stock Exchange (PSX)** paper-trading and **ML behavioral coaching** platform built for beginner retail investors. It pairs a calm **Ivory & Teal** bilingual (**English + Urdu RTL**) Flutter mobile app with an explainable **LightGBM + TreeSHAP** behavioral risk engine and a source-grounded **Gemini 2.5 Flash** coach.

> **Simulation & Safety Notice:** StockDost operates strictly in virtual PKR paper-trading and isolated historical replay modes. It does **not** connect to real brokerages, execute real-money trades, lock sell buttons, or provide personalized buy/sell investment directives or guaranteed returns.

---

## Key Features

- **Virtual PSX Paper Trading & Manual Tracking:** Atomic whole-share Buy/Sell execution with fixed-precision `NUMERIC(20,4)` accounting, `Idempotency-Key` protection, concurrency-safe cash guards, weighted-average cost tracking, and an isolated self-reported external holdings ledger.
- **Explainable ML Behavioral Risk Engine (`behavioral_lgbm_v1`):** Replaces rigid linear heuristics with a calibrated **LightGBM** classifier + **TreeSHAP** local explainer (`7.54 ms` CPU latency) that surfaces the **top 3 observable English & Urdu factors** behind every review score, wrapped inside deterministic safety overrides (coaching opt-out, stale-data suppression, major-news info-only mode, zero trade locks).
- **Source-Grounded Bilingual AI Coach:** Provider-neutral **Gemini 2.5 Flash** adapter with strict JSON schema validation, prompt-injection firewall, prohibited-directive & fabricated-source-ID rejection, and a context-aware deterministic English/Urdu fallback.
- **Historical Market Replay Engine:** Isolated step-by-step PSX crash-and-recovery simulator with a separate virtual clock (zero look-ahead leakage, reproducible numeric results, zero side effects on live portfolios).
- **Event-Driven & Operational Readiness:** Transactional outbox, attributed financial news ingestion with bilingual sentiment scoring, quiet-hours-aware deduplicated daily check-ins, authenticated user-scoped WebSockets, Alembic migrations, RBAC admin ops, immutable audit logs, and global AI/notification kill switches.
- **Ivory & Teal Mobile Design System:** Custom StockDost launcher icon & splash screen, 5-tab mobile navigation (`Home`, `Market`, `Portfolio`, `Replay`, `Coach`), privacy balance toggle, and full English ↔ Urdu RTL support.

---

## System Architecture

```mermaid
flowchart LR
    M["Flutter Mobile App\n(Ivory & Teal • EN/UR RTL • Riverpod • Dio)"] <-->|HTTPS JSON + WSS| API["FastAPI Modular Monolith\n(Auth • Market • Portfolio • Replay • Admin)"]
    API <--> DB["PostgreSQL / SQLite\n(SQLAlchemy 2.0 • Alembic • NUMERIC(20,4))"]
    API --> ML["ML Behavioral Engine\n(LightGBM + TreeSHAP + SRS Safety Gate)"]
    API --> AI["Grounded AI Coach\n(Gemini 2.5 Flash + Prompt Firewall + Fallback)"]
    API --> Q["Outbox & Async Workers\n(Redis + Celery Beat / Notification Inbox)"]
```

---

## Research-Backed ML Engine

StockDost's ML pipeline is grounded in peer-reviewed journals (**Impact Factor ≥ 2.0**, ranging from **3.8 to 29+**):

| Component | Base Research Reference | Journal (Impact Factor) |
|---|---|---|
| **Local Explainability** | Lundberg et al. (2020) — *TreeSHAP* | *Nature Machine Intelligence* (IF ~22–29) |
| **Disposition Effect (`PGR`/`PLR`)** | Odean (1998) — *Are Investors Reluctant to Realize Their Losses?* | *The Journal of Finance* (IF ~12.2) |
| **Risk-Tolerance Calibration** | Lippi, Calegari, & Rossi (2026) — *SCF ML Profiling* | *Int. J. of Bank Marketing* (IF ~6.0) |
| **Financial Sentiment** | Malo et al. (2014) — *Financial PhraseBank*; Huang et al. (2023) — *FinBERT* | *JASIST* (IF ~4.3–5.1); *CAR* (IF ~3.8–4.9) |
| **Urdu / Roman-Urdu NLP** | Qureshi et al. (2022) & Sehar et al. (2021) | *IEEE Access* (IF ~4.2) |

### Verified Strictly-Future Holdout Metrics (Zero Look-Ahead Bias)

| Model | ROC-AUC | PR-AUC | F1 | Precision | Brier Score (↓) |
|---|---:|---:|---:|---:|---:|
| **LightGBM (`behavioral_lgbm_v1`)** | **0.8611** | **0.7720** | 0.6560 | **0.7738** | **0.1234** |
| Logistic Regression (Linear Baseline) | 0.8571 | 0.7713 | 0.6628 | 0.7663 | 0.1237 |
| Deterministic Linear Rule Baseline | 0.8044 | 0.6759 | 0.4825 | 0.7675 | 0.1539 |

---

## Repository Structure

```text
Stockdost/
├── backend/
│   ├── app/
│   │   ├── core/            # Config, SQLAlchemy DB, Argon2id/JWT security, error envelope
│   │   ├── modules/         # auth, market, portfolio, behavior_ml, notify, coaching, replay, admin
│   │   ├── workers/         # Celery Beat & async worker tasks
│   │   └── main.py          # FastAPI application entrypoint
│   ├── ml_pipeline/         # Calibrated dataset generator, LightGBM+SHAP training, artifacts/
│   ├── fixtures/            # Versioned PSX OHLCV & attributed news fixtures
│   ├── migrations/          # Alembic database migrations
│   └── tests/               # Pytest suite (ML, Auth, T-01..T-10, 40-scenario EN/UR AI eval)
├── mobile/                  # Flutter app (Ivory & Teal theme, EN/UR RTL, Dio API client, widget tests)
├── docker-compose.yml       # PostgreSQL 16, Redis 7, and FastAPI container stack
├── .env.example             # Safe environment template (no secrets)
└── .github/workflows/ci.yml # CI pipeline for backend pytest & Flutter analyze/test
```

---

## Quickstart

### 1. Backend (FastAPI + ML Engine)
```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt -r requirements-api.txt
copy ..\.env.example .env
# Optional: add your GEMINI_API_KEY or PostgreSQL DATABASE_URL in backend\.env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
- Interactive OpenAPI Swagger Docs: `http://localhost:8000/docs`
- Health Probes: `/api/v1/health/live` & `/api/v1/health/ready`

### 2. Docker Compose (PostgreSQL 16 + Redis 7 + FastAPI)
```powershell
docker compose up --build
```

### 3. Flutter Mobile App
```powershell
cd mobile
flutter pub get
flutter run          # Android emulator (auto-targets http://10.0.2.2:8000/api/v1)
# or:
flutter run -d chrome # Web (auto-targets http://localhost:8000/api/v1)
```
To target a custom backend host (e.g., physical Android device on LAN):
```powershell
flutter run --dart-define=API_BASE_URL=http://<YOUR_PC_LAN_IP>:8000/api/v1
```

---

## Automated Verification

```powershell
# Backend: 17 tests (ML + TreeSHAP + T-01..T-10 + 40-scenario EN/UR AI safety gate)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Mobile: 4 widget tests (Auth, Home EN/UR RTL, Market/Portfolio, Coach/Journal, Replay)
cd mobile
flutter test
```

---

## Disclosures & Limitations
- `behavioral_lgbm_v1` is bootstrapped on a literature-calibrated synthetic behavioral dataset pending real user-confirmed `decisions` journal entries (`ml_v2` retraining); no clinical emotion detection or real-world loss-prevention guarantees are claimed.
- Curated PSX historical fixtures are bundled for deterministic offline development and replay; real-time/delayed exchange feeds require licensed provider access.
