# StockDost — ML Base Research Papers & Usable Dataset Blueprint (IF 2+)

This document curates **6 verified, peer-reviewed base research papers** published in journals with **Journal Impact Factor (JIF) ≥ 2.0** (ranging from **3.8 to 29.8**), selected specifically because **both their methodology AND their datasets/artifacts can be directly utilized** in StockDost's ML Behavioral Engine and Bilingual Financial NLP pipeline.

---

## 1. Summary Matrix of Selected Base Papers (All IF ≥ 2.0)

| # | StockDost ML Module | Base Paper (Author, Year) | Journal & Verified Impact Factor | Usable Dataset / Public Artifact | How StockDost Utilizes It |
|---|---|---|---|---|---|
| **P1** | **Explainable Behavioral Risk Scoring** | Lundberg, Erion, Chen, et al. (2020) — *"From local explanations to global understanding with explainable AI for trees"* | *Nature Machine Intelligence* (**IF ~22–29**, Q1) | `shap` (TreeSHAP) + LightGBM/XGBoost open-source stack | Generates exact local feature attributions (top-3 observable reasons) for every ML behavioral risk score (SRS FR-20). |
| **P2** | **Disposition Effect & Trading Bias Features** | Odean (1998) — *"Are Investors Reluctant to Realize Their Losses?"* | *The Journal of Finance* (**IF ~12.2**, Q1) | PGR/PLR formula + open-source `dispositionEffect` (`DEanalysis`) sample trade logs (GitHub) | Computes real-time `PGR`, `PLR`, and `pgr_plr_spread` from each user's trade ledger as core ML features. |
| **P3** | **Investor Risk Tolerance & Persona Calibration** | Lippi, Calegari, & Rossi (2026) — *"Determinants of subjective risk tolerance: ordinal regression meets machine learning"* | *International Journal of Bank Marketing* (**IF ~6.0**, Q1) | **Federal Reserve Survey of Consumer Finances (SCF)** — 100% public (`federalreserve.gov`) | Trains/calibrates baseline investor risk-profile classifier (FR-02) and grounds synthetic behavioral personas in real empirical distributions instead of arbitrary weights. |
| **P4** | **English Financial Sentiment Benchmark** | Malo, Sinha, Takala, Korhonen, & Wallenius (2014) — *"Good Debt or Bad Debt: Detecting Semantic Orientations in Economic Texts"* | *JASIST* (**IF ~4.3–5.1**, Q1/Q2) | **Financial PhraseBank** (~4,840 expert-labeled financial sentences — HuggingFace & Kaggle) | Benchmarks and validates StockDost's news sentiment polarity pipeline (`Positive / Neutral / Negative`). |
| **P5** | **Financial News Transformer (FinBERT)** | Huang, Wang, & Yang (2023) — *"FinBERT: A Large Language Model for Extracting Information from Financial Text"* | *Contemporary Accounting Research* (**IF ~3.8–4.9**, FT50, Q1) | Pre-trained `yiyanghkust/finbert-tone` & `ProsusAI/finbert` (HuggingFace, free) | Runs in Celery news ingestion worker to compute `news_sentiment_score` (-1 to +1) for every PSX English news item. |
| **P6** | **Urdu & Roman Urdu Sentiment NLP** | Qureshi et al. (2022) — *"Sentiment Analysis of Reviews in Natural Language: Roman Urdu as a Case Study"* & Sehar et al. (2021) | *IEEE Access* (**IF ~4.2**, Q2) | **RUSAD** (UCI/Kaggle), **Urdu Sentiment Corpus v1.0** (GitHub), & 24k Roman Urdu corpus | Powers/evaluates lightweight local Urdu & Roman-Urdu reflection/news sentiment classification alongside Gemini `2.5-flash`. |

> [!NOTE]
> **Supplementary Behavioral Feature Reference (Non-Public Dataset):** Elkind, Kaminski, Lo, Siah, & Wong (2022), *"When Do Investors Freak Out? Machine Learning Predictions of Panic Selling"* (*The Journal of Financial Data Science*, MIT Sloan), is referenced **strictly for feature engineering definitions** (drawdown velocity, volatility spikes, turnover, self-reported expertise). Because its 650,455-account brokerage dataset is proprietary/NDA-restricted, it is **not** counted among the 6 usable-dataset base papers above.

---

## 2. How the Datasets Combine Into StockDost's End-to-End ML Pipeline

```mermaid
flowchart TD
    subgraph Public_Datasets ["Public Research Datasets (100% Usable)"]
        D1["SCF Dataset (P3)\nInvestor Demographics & Risk Tolerance"]
        D2["PSX Historical OHLCV (Kaggle/DPS)\nReal KSE-100 & Stock Volatility/Drawdowns"]
        D3["Financial PhraseBank (P4) +\nFinBERT Pretrained (P5)"]
        D4["RUSAD & Urdu Sentiment Corpus (P6)\nUrdu / Roman-Urdu Text"]
    end

    subgraph Feature_Engineering ["Research-Backed Feature & Model Pipeline"]
        F1["Empirical Investor Persona Generator\n(Calibrated via P3 SCF + P2 Odean PGR/PLR)"]
        F2["PSX Market Regime & Drawdown Replay\n(Drawdown Velocity, Volatility, ATR)"]
        F3["News & Reflection Sentiment Scorer\n(P5 FinBERT + P6 Urdu/Gemini)"]
    end

    D1 --> F1
    D2 --> F2
    D3 --> F3
    D4 --> F3

    F1 --> M["LightGBM Behavioral Risk Classifier (ml_v1)\n+ P1 TreeSHAP Local Explainer"]
    F2 --> M
    F3 --> M

    M --> G["SRS Safety Gate\n(Opt-out / Stale Data / Major News Info-Only)"]
    G --> U["StockDost App: Explainable Review Score\n+ Gemini 2.5 Flash Bilingual Coach"]
    U --> L["User-Confirmed Decision Journal (FR-22)\n-> Online Retraining Loop (ml_v2)"]
```

---

## 3. Concrete Utilization Plan Per Paper

### P1 — Lundberg et al. (2020), *Nature Machine Intelligence* (IF ~22–29)
- **What we take:** Exact **TreeSHAP** (`shap.TreeExplainer`) on our **LightGBM** behavioral risk classifier.
- **Why it fits StockDost:** Converts raw ML risk probabilities (`0.0–1.0` scaled to `0–100`) into additive, human-readable explanations (e.g., *`drawdown_velocity`: +24 pts, `sell_concentration`: +16 pts, `pgr_plr_spread`: +9 pts*). Directly satisfies SRS FR-20 (*"explain observable factors, not inferred mental state"*).

### P2 — Odean (1998), *The Journal of Finance* (IF ~12.2)
- **What we take:** Real-time calculation of **Proportion of Gains Realized (PGR)** and **Proportion of Losses Realized (PLR)**:
  $$\text{PGR} = \frac{\text{Realized Gains}}{\text{Realized Gains} + \text{Paper Gains}}, \quad \text{PLR} = \frac{\text{Realized Losses}}{\text{Realized Losses} + \text{Paper Losses}}$$
- **Dataset utilization:** Use the open-source `dispositionEffect` (`DEanalysis`) portfolio transaction logs on GitHub to unit-test our PGR/PLR feature extractor before connecting it to StockDost's PostgreSQL `trades` and `positions` tables.

### P3 — Lippi, Calegari, & Rossi (2026), *International Journal of Bank Marketing* (IF ~6.0)
- **What we take:** ML classification of **subjective financial risk tolerance** using gradient boosting / random forest on demographic & financial-horizon attributes.
- **Dataset utilization:** Download the **Federal Reserve Survey of Consumer Finances (SCF)** public microdata (`federalreserve.gov/econres/scfindex.htm`). Train a baseline risk-tolerance calibration model and sample realistic investor risk/horizon profiles to seed our synthetic behavioral training simulator (`ml_v1`)—eliminating arbitrary hand-tuned assumptions.

### P4 & P5 — Malo et al. (2014), *JASIST* (IF ~4.3–5.1) & Huang, Wang, & Yang (2023), *Contemporary Accounting Research* (IF ~3.8–4.9)
- **What we take:** Domain-specific financial transformer (**FinBERT**, `yiyanghkust/finbert-tone` / `ProsusAI/finbert`) benchmarked on **Financial PhraseBank** (`takala/financial_phrasebank`).
- **Dataset utilization:**
  1. Run an automated benchmark script on Financial PhraseBank (`sentences_allagree` / `sentences_75agree`) to log baseline accuracy/F1 in our evaluation report.
  2. Deploy FinBERT in StockDost's Celery news ingestion worker to score incoming English PSX corporate/macro news headlines (`news_sentiment_score` $\in [-1, +1]$), which feeds directly into the LightGBM behavioral model and major-news context.

### P6 — Qureshi et al. (2022) & Sehar et al. (2021), *IEEE Access* (IF ~4.2)
- **What we take:** Multilingual / Roman-Urdu text preprocessing (spelling normalization, stopword handling) and lightweight sentiment classification pipeline.
- **Dataset utilization:** Utilize **RUSAD** (UCI/Kaggle) and **Urdu Sentiment Corpus v1.0** (GitHub) to benchmark/train a fast fallback sentiment classifier for user-written Urdu / Roman-Urdu reflections in the Decision Journal (FR-22), complementing **Gemini 2.5 Flash** when offline or rate-limited (FR-27).

---

## 4. Academic & Engineering Integrity Statement
- **No fabricated claims:** Because real individual brokerage panic-selling logs are private/NDA-restricted, `ml_v1` combines **real public datasets** (SCF empirical investor profiles + real PSX historical OHLCV drawdowns/volatility + Financial PhraseBank/FinBERT news sentiment + RUSAD/USC Urdu text) with **literature-grounded behavioral simulation** (Odean PGR/PLR + Elkind & Lo drawdown velocity).
- **Continuous real-data transition:** Every user-confirmed entry in StockDost's `decisions` table (FR-22) is stored with its exact feature snapshot (`ml_feature_vector`), enabling periodic supervised retraining (`ml_v2`) with rolling-window time-series validation to prevent look-ahead bias.
