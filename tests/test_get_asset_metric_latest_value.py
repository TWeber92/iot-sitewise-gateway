from src.repository.asset_repository import AssetRepository
from src.service.asset_service import AssetService
from src.controller.asset_controller import AssetController


def test_filters_properties_by_suffix(mock_client):
    mock_client.describe_asset.return_value = {
        "assetId": "asset-1",
        "assetProperties": [
            {"id": "p1", "name": "CycleTime", "dataType": "DOUBLE", "unit": "s"},
            {"id": "p2", "name": "Throughput", "dataType": "DOUBLE", "unit": "kg/h"},
            {"id": "p3", "name": "Temperature", "dataType": "DOUBLE", "unit": "°F"},
        ],
    }

    mock_client.get_asset_property_value.return_value = {
        "propertyValue": {
            "value": {"doubleValue": 12.345},
            "timestamp": {"timeInSeconds": 1735732800, "offsetInNanos": 0},
            "quality": "GOOD",
        }
    }

    repo = AssetRepository(mock_client)
    service = AssetService(repo)
    controller = AssetController(service)

    event = {
        "body": {
            "assetId": "asset-1",
            "allowed_suffixes": "CycleTime,Throughput",
        }
    }

    # act
    response = controller.get_asset_metric_latest_value(event)

    # assert
    assert response["statusCode"] == 200
    assert response["data"] == {
        "CycleTime": {
            "value": 12.35,
            "unit": "s",
            "dataType": "DOUBLE",
            "quality": "GOOD",
            "timestamp": 1735732800,
        },
        "Throughput": {
            "value": 12.35,
            "unit": "kg/h",
            "dataType": "DOUBLE",
            "quality": "GOOD",
            "timestamp": 1735732800,
        },
    }


def test_skips_property_with_no_reported_value(mock_client):
    mock_client.describe_asset.return_value = {
        "assetProperties": [{"id": "p1", "name": "CycleTime"}],
    }
    mock_client.get_asset_property_value.return_value = {}  # nothing reported yet

    controller = AssetController(AssetService(AssetRepository(mock_client)))
    event = {"body": {"assetId": "asset-1", "allowed_suffixes": "CycleTime"}}

    response = controller.get_asset_metric_latest_value(event)

    assert response["statusCode"] == 200
    assert response["data"] == {}


def test_string_values_are_not_rounded(mock_client):
    mock_client.describe_asset.return_value = {
        "assetProperties": [{"id": "p1", "name": "lineName", "dataType": "STRING"}],
    }
    mock_client.get_asset_property_value.return_value = {
        "propertyValue": {
            "value": {"stringValue": "Extrusion Line 1"},
            "timestamp": {"timeInSeconds": 1735732800, "offsetInNanos": 0},
            "quality": "GOOD",
        }
    }

    controller = AssetController(AssetService(AssetRepository(mock_client)))
    event = {"body": {"assetId": "asset-1", "allowed_suffixes": "lineName"}}

    response = controller.get_asset_metric_latest_value(event)

    assert response["data"]["lineName"]["value"] == "Extrusion Line 1"
    assert response["data"]["lineName"]["unit"] is None
