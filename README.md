# IoT SiteWise Gateway

```text
Flask API Gateway
      |
      v
Lambda-style handlers
      |
      v
Controllers -> Services -> Repositories
      |
      v
MockSiteWiseClient -> OORT S3 storage
```

This project is a Python `Flask` gateway for querying industrial asset data stored in OORT S3-compatible object storage.

The repository includes:

```text
local_server.py
  Flask HTTP entry point

src/
  common/
    Router, authentication, logging, and storage clients

  handlers/
    Lambda-style API handlers

  controller/
    HTTP response controllers

  service/
    Asset business logic

  repository/
    Asset data access

  models/
    Response and query models

tests/
  pytest test suite

tools/
  Asset export and OORT seeding utilities
```

The runtime uses `MockSiteWiseClient` backed by OORT storage. It does not call AWS IoT SiteWise directly.

---

## Technology

```text
Python 3.14
Flask
Flask-CORS
Gunicorn
boto3
python-dotenv
pytest
OORT S3-compatible storage
```

---

## Local Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create `.env` in the repository root:

```dotenv
FULA_JWT=<your-oort-jwt>
OORT_BUCKET=<your-oort-bucket>
BASIC_ADMIN=<admin-username>
BASIC_PASS=<admin-password>
```

```text
FULA_JWT
  JWT used to authenticate OORT requests

OORT_BUCKET
  Bucket containing sitewise/assets/*.json

BASIC_ADMIN
  Basic Auth username for write endpoints

BASIC_PASS
  Basic Auth password for write endpoints
```

Do not commit real credentials. `.env` is ignored by Git.

Start the Flask development server:

```powershell
python local_server.py
```

The local API is available at:

```text
http://localhost:5000
```

Start the same application with Gunicorn:

```powershell
gunicorn local_server:app
```

---

## Render Deployment

```text
Runtime:
  Python

Build Command:
  pip install -r requirements.txt

Start Command:
  gunicorn local_server:app
```

Configure these variables in the Render environment:

```text
FULA_JWT
OORT_BUCKET
BASIC_ADMIN
BASIC_PASS
```

Render environment variables are read through `os.environ`.

`local_server.py` also calls `load_dotenv()`, so local `.env` values are loaded automatically.

---

## CORS

The Flask application permits:

```text
http://localhost:5500
https://tweber92.github.io
```

Credentials are enabled for these origins.

---

## API Routes

The API uses JSON request bodies. The router accepts `GET`, `POST`, `PUT`, and `DELETE` at the Flask layer.

Admin write routes require Basic Auth.

### `GET /api/asset/hierarchy`

```json
{
  "assetId": "asset-1",
  "lineSuffixes": ["id", "name", "status"]
}
```

### `GET /api/asset/metric/lat-val`

```json
{
  "assetId": "asset-1",
  "allowed_suffixes": "CycleTime,Temperature"
}
```

### `GET /api/asset/prop/hist/val`

```json
{
  "assetId": "asset-1",
  "startDate": "2025-12-01",
  "endDate": "2025-12-31",
  "propertyNames": ["CycleTime"],
  "qualities": ["GOOD"],
  "timeOrdering": "ASCENDING",
  "maxResults": 100
}
```

`startDate` and `endDate` are interpreted as UTC midnight.

### `GET /api/child/assets`

```json
{
  "parent_asset_id": "asset-1",
  "childNames": ["ExtrusionLine_1", "ExtrusionLine_2"]
}
```

### `GET /api/hierarchy/props`

```json
{
  "parentAssetId": "asset-1",
  "propertyNames": ["Status", "Temperature"],
  "hierarchy": "LINE",
  "depth": 2
}
```

When `depth` is omitted, `hierarchy` determines the traversal depth.

When `depth` is provided, it overrides `hierarchy`.

### `GET /api/property/agg`

```json
{
  "assetId": "asset-1",
  "startTime": "2025-12-01",
  "endTime": "2025-12-31",
  "propertiesNeeded": ["Temperature"],
  "aggregateTypes": ["SUM", "AVERAGE", "COUNT"],
  "interval": "1h"
}
```

```text
Intervals:
  1m
  5m
  15m
  1h
  1d

Aggregate Types:
  SUM
  COUNT
  AVERAGE
  MINIMUM
  MAXIMUM
  STANDARD_DEVIATION
```

### `POST /api/admin/asset`

This route requires HTTP Basic Auth.

```json
{
  "id": "asset-1",
  "name": "Extrusion Line 1",
  "status": "ACTIVE",
  "properties": {
    "Temperature": 42.5
  },
  "variance": {
    "Temperature": 2
  },
  "latest": {
    "Temperature": {
      "ageSeconds": 30,
      "quality": "GOOD"
    }
  },
  "children": [],
  "hierarchies": [],
  "units": {
    "Temperature": "C"
  }
}
```

The asset is written to:

```text
sitewise/assets/<asset-id>.json
```

The same asset key must be used when fetching the asset later.

---

## OORT Asset Format

```json
{
  "id": "asset-1",
  "name": "Extrusion Line 1",
  "status": "ACTIVE",
  "properties": {
    "Temperature": 42.5
  },
  "variance": {
    "Temperature": 2
  },
  "latest": {
    "Temperature": {
      "ageSeconds": 30,
      "quality": "GOOD"
    }
  },
  "children": [],
  "hierarchies": [],
  "units": {
    "Temperature": "C"
  }
}
```

Upload sample assets with:

```powershell
python tools\seed_oort.py
```

The script requires `FULA_JWT` and `OORT_BUCKET`.

---

## Tests

Run all tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

The tests use mocks and do not require AWS credentials.

Verified locally:

```text
17 tests passed
Python 3.14.7
pytest 9.1.1
```

Test the OORT connection separately:

```powershell
python test_oort.py
```

This script performs a real object-storage request and requires valid OORT credentials.

---

## Utilities

```text
tools\seed_oort.py
  Seeds sample SiteWise-style asset JSON into OORT

tools\export_asset_details.py
  Exports asset details as CSV

test_oort.py
  Fetches one known asset for a direct OORT connectivity check
```

---

## Response Behavior

```text
200
  Successful route

201
  Asset created

401
  Missing or invalid Basic Auth

404
  Unknown route

500
  Handler or storage exception
```

Handler exceptions are returned in JSON and include the exception message.
