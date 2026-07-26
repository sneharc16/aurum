# AURUM API

The FastAPI service is a read-only application boundary over pre-materialized
serving documents. It never accrues entitlements, matches redemptions, trains a
model, or computes a ledger balance during a request.

## Endpoints

| Method | Path | Persona |
|---|---|---|
| GET | `/v1/members/{id}/value-summary` | Member |
| GET | `/v1/members/{id}/unclaimed` | Member |
| GET | `/v1/members/{id}/nudges/next-best` | Member |
| POST | `/v1/members/{id}/simulate` | Member |
| GET | `/v1/portfolio/breakage` | Issuer |
| GET | `/v1/portfolio/churn-risk` | Issuer |
| GET | `/v1/campaigns/{id}/uplift-report` | Issuer |
| POST | `/v1/simulate/roi` | Issuer |
| GET | `/healthz` | Operations |

Every successful business response carries a provenance object declaring that
the demo data is synthetic. Every failure follows:

```json
{
  "error": {
    "code": "MEMBER_NOT_FOUND",
    "message": "No serving snapshot exists for member UNKNOWN.",
    "request_id": "..."
  }
}
```

## Run locally

```bash
python -m pip install -e ".[api,dev]"
uvicorn api.app:app --host 0.0.0.0 --port 8080
```

OpenAPI is available at `http://localhost:8080/docs`. The default repository is
the deterministic credential-free JSON store and the showcase identifiers are:

- member: `M00000427` (Priya, explicitly synthetic);
- campaign: `CMP-202606-DINING`.

## BigQuery mode

First create the decision tables and materialize API documents:

```bash
bq query --use_legacy_sql=false < warehouse/sql/02_decision_tables.sql
aurum-materialize-api --project YOUR_PROJECT --dataset aurum
```

Then set:

```bash
export AURUM_REPOSITORY=bigquery
export GOOGLE_CLOUD_PROJECT=YOUR_PROJECT
export AURUM_BIGQUERY_DATASET=aurum
```

The BigQuery repository uses `asyncio.to_thread` around the official client,
parameterized document keys, and a mandatory bounded `as_of_date` partition
predicate. Portfolio responses use an async TTL cache. Middleware emits
structured request logs plus `X-Request-ID` and `X-Response-Time-Ms` headers.

The built-in JSON repository is for synthetic demonstrations only. A production
deployment should use Cloud Run IAM or an API gateway and must not expose
member-facing routes without authentication and authorization.
