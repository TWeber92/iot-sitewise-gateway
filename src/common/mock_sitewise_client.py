from src.common.logger import Logger
import time
import hashlib
import time

# Deliberately small so the repository's loop must follow nextToken.
# The real service returns much larger pages (up to 20,000 items).
MOCK_PAGE_SIZE = 3
STEP = 300  # 5-minute points
RETENTION = 30 * 86400
RESOLUTION_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "1d": 86400,
}


class MockSiteWiseClient:
    def __init__(self, oort_client):
        self.oort = oort_client
        self._cache = {}

    def put_asset(self, asset_id, data):
        self.oort.put_json(f"sitewise/assets/{asset_id}.json", data)
        self._cache.pop(asset_id, None)

    def _load_asset(self, asset_id):
        # Helper to load the asset file from OORT (cached per client instance)
        if asset_id in self._cache:
            return self._cache[asset_id]
        try:
            data = self.oort.get_json(f"sitewise/assets/{asset_id}.json")
        except Exception:
            Logger.emit(
                "error",
                {"source": "MockSiteWise", "message": f"Asset {asset_id} not found"},
            )
            raise
        self._cache[asset_id] = data
        return data

    @staticmethod
    def _noise(prop, ts):  # -1..1, identical for identical inputs
        h = hashlib.sha256(f"{prop}:{ts}".encode()).digest()
        return int.from_bytes(h[:4], "big") / 2**31 - 1

    def _point(self, prop, base, variance, ts, is_int):
        val = max(0, base + self._noise(prop, ts) * variance)  # never negative
        return {
            "timestamp": {"timeInSeconds": ts, "offsetInNanos": 0},
            "value": (
                {"integerValue": int(val)} if is_int else {"doubleValue": round(val, 2)}
            ),
            "quality": "BAD" if (ts // STEP) % 10 == 9 else "GOOD",
        }

    def _series(self, data, prop_name, start, end):
        base = data["properties"].get(prop_name)
        variance = data.get("variance", {}).get(prop_name)
        if variance is None:
            return []
        age = data.get("latest", {}).get(prop_name, {}).get("ageSeconds", 0)
        now = (
            int(time.time()) - age
        )  # a stale property's history ends when it went stale
        lo = now - RETENTION
        start = lo if start is None else max(start, lo)
        end = now if end is None else min(end, now)
        first = (start // STEP + 1) * STEP  # startDate exclusive
        return [
            self._point(prop_name, base, variance, t, isinstance(base, int))
            for t in range(first, end + 1, STEP)
        ]

    @staticmethod
    def _to_epoch(d):
        """Accept datetime objects or epoch seconds, like boto3 does."""
        if d is None:
            return None
        return int(d.timestamp()) if hasattr(d, "timestamp") else int(d)

    @staticmethod
    def _extract_numeric_value(entry):
        val = entry.get("value", {})
        if "doubleValue" in val:
            return float(val["doubleValue"])
        if "integerValue" in val:
            return float(val["integerValue"])
        return None

    @staticmethod
    def _compute_stat(values, agg_type):
        agg = agg_type.upper()
        if agg == "AVERAGE":
            return round(sum(values) / len(values), 4)
        if agg == "SUM":
            return round(sum(values), 4)
        if agg == "COUNT":
            return len(values)
        if agg == "MINIMUM":
            return min(values)
        if agg == "MAXIMUM":
            return max(values)
        if agg == "STANDARD_DEVIATION":
            mean = sum(values) / len(values)
            variance = sum((x - mean) ** 2 for x in values) / len(values)
            return round(variance**0.5, 4)
        raise ValueError(f"Unsupported aggregate type: {agg_type}")

    @staticmethod
    def _data_type(value):
        if isinstance(value, bool):  # bool before int: True is an int in Python
            return "BOOLEAN"
        if isinstance(value, int):
            return "INTEGER"
        if isinstance(value, float):
            return "DOUBLE"
        return "STRING"

    @staticmethod
    def _value_union(value):
        if isinstance(value, bool):
            return {"booleanValue": value}
        if isinstance(value, int):
            return {"integerValue": value}
        if isinstance(value, float):
            return {"doubleValue": value}
        return {"stringValue": str(value)}

    def describe_asset(self, assetId):
        data = self._load_asset(assetId)
        units = data.get("units", {})
        return {
            "assetId": data["id"],
            "assetName": data["name"],
            "assetStatus": {"state": data.get("status", "ACTIVE")},
            "assetProperties": [
                {
                    "id": f"{name}-id",
                    "name": name,
                    "dataType": self._data_type(value),
                    # real SiteWise omits "unit" when none is defined
                    **({"unit": units[name]} if name in units else {}),
                }
                for name, value in data["properties"].items()
            ],
            "assetHierarchies": data.get("hierarchies", []),
        }

    def list_associated_assets(
        self, assetId, hierarchyId, traversalDirection, maxResults
    ):
        data = self._load_asset(assetId)
        # In the mock, we just return the children defined in the parent's file
        return {"assetSummaries": data.get("children", [])}

    def get_asset_property_value(self, assetId, propertyId):
        prop_name = propertyId.replace("-id", "")
        data = self._load_asset(assetId)
        latest_value = data["properties"].get(prop_name)
        if latest_value is None:
            return {}

        meta = data.get("latest", {}).get(prop_name, {})
        now = int(time.time())

        # last hour of generated points, newest GOOD one wins (like the chart's latest)
        recent = self._series(
            data, prop_name, now - meta.get("ageSeconds", 0) - 3600, None
        )
        good = [p for p in recent if p["quality"] == "GOOD"]

        if good:
            value, ts = good[-1]["value"], good[-1]["timestamp"]
        else:  # no series for this property (strings, flags, no variance entry)
            value = self._value_union(latest_value)
            ts = {"timeInSeconds": now - meta.get("ageSeconds", 5), "offsetInNanos": 0}

        return {
            "propertyValue": {
                "value": value,
                "timestamp": ts,
                "quality": meta.get(
                    "quality", "GOOD"
                ),  # seed overrides like UNCERTAIN still apply
            }
        }

    def get_asset_property_value_history(
        self,
        assetId,
        propertyId,
        startDate=None,
        endDate=None,
        qualities=None,
        timeOrdering="ASCENDING",
        maxResults=100,
        nextToken=None,
    ):
        prop_name = propertyId.replace("-id", "")
        data = self._load_asset(assetId)
        start = self._to_epoch(startDate)
        end = self._to_epoch(endDate)
        items = self._series(data, prop_name, start, end)

        # Filter and sort first, then slice into pages (the real service
        # paginates last). Boundaries: startDate exclusive, endDate inclusive
        # (verify against the GetAssetPropertyValueHistory API reference).
        if start is not None:
            items = [v for v in items if v["timestamp"]["timeInSeconds"] > start]
        if end is not None:
            items = [v for v in items if v["timestamp"]["timeInSeconds"] <= end]
        if qualities:
            items = [v for v in items if v.get("quality", "GOOD") in qualities]
        items.sort(
            key=lambda v: v["timestamp"]["timeInSeconds"],
            reverse=(timeOrdering == "DESCENDING"),
        )

        # nextToken is opaque to callers; here it is just a string offset.
        offset = int(nextToken) if nextToken else 0
        size = min(maxResults, MOCK_PAGE_SIZE)
        page = items[offset : offset + size]

        response = {"assetPropertyValueHistory": page}
        if offset + size < len(items):
            response["nextToken"] = str(offset + size)
        return response

    def get_asset_property_aggregates(
        self,
        assetId,
        propertyId,
        aggregateTypes,
        resolution="1h",
        startDate=None,
        endDate=None,
        maxResults=100,
        qualities=None,
    ):
        prop_name = propertyId.replace("-id", "")
        data = self._load_asset(assetId)
        start = self._to_epoch(startDate)
        end = self._to_epoch(endDate)
        history_items = self._series(data, prop_name, start, end)
        bucket_seconds = RESOLUTION_SECONDS.get(resolution)
        if bucket_seconds is None:
            raise ValueError(f"Unsupported resolution/interval: {resolution}")

        allowed_qualities = set(qualities) if qualities else {"GOOD"}

        # Filter by time bounds and quality, matching history filtering semantics
        filtered = []
        for item in history_items:
            ts = item["timestamp"]["timeInSeconds"]
            if start is not None and ts <= start:
                continue
            if end is not None and ts > end:
                continue
            if item.get("quality", "GOOD") not in allowed_qualities:
                continue
            num = self._extract_numeric_value(item)
            if num is not None:
                filtered.append((ts, num))

        filtered.sort(key=lambda pair: pair[0])

        # Group points into fixed-width interval buckets
        buckets = {}
        for ts, num in filtered:
            bucket_start = (ts // bucket_seconds) * bucket_seconds
            buckets.setdefault(bucket_start, []).append(num)

        aggregated_values = []
        for bucket_start in sorted(buckets.keys()):
            vals = buckets[bucket_start]
            agg_map = {}
            for agg_type in aggregateTypes or ["AVERAGE"]:
                agg_map[agg_type] = self._compute_stat(vals, agg_type)

            aggregated_values.append(
                {
                    "timestamp": {"timeInSeconds": bucket_start, "offsetInNanos": 0},
                    "value": agg_map,
                }
            )

        if maxResults is not None:
            aggregated_values = aggregated_values[:maxResults]

        return {"aggregatedValues": aggregated_values}
