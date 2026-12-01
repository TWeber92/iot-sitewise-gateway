import os
import json

import boto3
from botocore.client import Config
from dotenv import load_dotenv


# ---------------------------------------------------------
# 1. THE LINE ASSETS (Parent)
# ---------------------------------------------------------
def make_line(asset_id, name, status, speed, downtime, children):
    return {
        "id": asset_id,
        "name": name,
        "status": status,
        "properties": {
            "lineName": name,
            "lineId": asset_id,
            "lineStatus": 1 if status == "ACTIVE" else 0,
            "speed": speed,
            "maintenance": "scheduled" if status == "MAINTENANCE" else "ok",
            "schedule": "24/7",
            "machineDowntime": downtime,
        },
        "units": {"speed": "m/min", "machineDowntime": "min"},
        "variance": {
            "machineDowntime": 2,
            **({"speed": 5} if speed > 0 else {}),  # a stopped line has no speed series
        },
        "latest": {},
        "hierarchies": [{"id": f"{asset_id}-hierarchy", "name": "Contains Machines"}],
        "children": children,
    }


# ---------------------------------------------------------
# 2. THE MACHINE ASSETS (Children)
# ---------------------------------------------------------
def make_machine(asset_id, name, status, base_temp, base_torque):
    # Authentic property names based on your assetMeasurements list
    props = {
        "X1 Servo Motor Temperature": base_temp,
        "X1 Positioning Average Torque": base_torque,
        "X1 Insulation Resistance": 500.0,
    }

    return {
        "id": asset_id,
        "name": name,
        "status": status,
        "properties": props,
        "units": {
            "X1 Servo Motor Temperature": "°F",
            "X1 Positioning Average Torque": "N·m",
            "X1 Insulation Resistance": "MΩ",
        },
        "variance": {
            "X1 Servo Motor Temperature": 2.5,
            "X1 Positioning Average Torque": 0.5,
        },
        "latest": {},  # empty = GOOD and about 5 seconds old
        "hierarchies": [],
        "children": [],
    }


# ---------------------------------------------------------
# 3. BUILD THE TREE
# ---------------------------------------------------------
# Authentic UUIDs from actual Hannover project format
LINE_1_ID = "057bdfea-2dc4-4d21-8d0f-c54ffec0e36c"
LINE_2_ID = "b6b0ca76-56d2-4df1-985b-45bdd70672ff"
EXTRUDER_A_ID = "0d53c0b9-a190-4e44-a023-fe941b99f0d7"
EXTRUDER_B_ID = "98ecadb1-7ec7-446f-9fb8-6bc611beba54"
EXTRUDER_C_ID = "e7de3d56-e300-498a-a890-bac851b75468"


def build_assets():
    line_1 = make_line(
        LINE_1_ID,
        "Extrusion Line 1",
        "ACTIVE",
        120,
        0,
        children=[
            {"id": EXTRUDER_A_ID, "name": "Extruder A"},
            {"id": EXTRUDER_B_ID, "name": "Extruder B"},
        ],
    )

    line_2 = make_line(
        LINE_2_ID,
        "Extrusion Line 2",
        "MAINTENANCE",
        0,
        45,
        children=[
            {"id": EXTRUDER_C_ID, "name": "Extruder C"},
        ],
    )
    line_2["latest"] = {
        "speed": {"quality": "GOOD", "ageSeconds": 5400},  # stale: line is down
        "machineDowntime": {"quality": "GOOD", "ageSeconds": 5},  # still reporting
    }

    extruder_a = make_machine(
        EXTRUDER_A_ID, "Extruder A", "ACTIVE", base_temp=215.4, base_torque=12.3
    )
    extruder_b = make_machine(
        EXTRUDER_B_ID, "Extruder B", "ACTIVE", base_temp=218.1, base_torque=12.1
    )
    extruder_c = make_machine(
        EXTRUDER_C_ID, "Extruder C", "MAINTENANCE", base_temp=180.0, base_torque=8.5
    )
    # Test the non-GOOD tile states on Extruder C
    extruder_c["latest"] = {
        "X1 Servo Motor Temperature": {"quality": "UNCERTAIN", "ageSeconds": 5},
        "X1 Positioning Average Torque": {
            "quality": "GOOD",
            "ageSeconds": 7200,
        },  # stale
    }

    return [line_1, line_2, extruder_a, extruder_b, extruder_c]


# ---------------------------------------------------------
# 4. UPLOAD
# ---------------------------------------------------------
def main():
    load_dotenv()

    client = boto3.client(
        "s3",
        endpoint_url="https://s3.cloud.fx.land",
        aws_access_key_id=f"JWT:{os.environ['FULA_JWT']}",
        aws_secret_access_key="not-used",
        region_name="us-east-1",
        config=Config(
            signature_version="s3v4",
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )
    bucket = os.environ["OORT_BUCKET"]

    for asset in build_assets():
        key = f"sitewise/assets/{asset['id']}.json"
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=json.dumps(asset),
            ContentType="application/json",
        )
        print(f"Uploaded: {key}")

    print("Seed complete. Real-world extrusion data is now in OORT.")


if __name__ == "__main__":
    main()
