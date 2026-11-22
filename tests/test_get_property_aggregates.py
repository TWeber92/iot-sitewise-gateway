from src.repository.property_repository import PropertyRepository
from src.service.property_service import PropertyService
from src.controller.property_controller import PropertyController


def test_returns_aggregates_for_matching_properties(mock_client):
    mock_client.describe_asset.return_value = {
        "assetId": "asset-1",
        "assetProperties": [
            {"id": "p1", "name": "Runtime"},
            {"id": "p2", "name": "Downtime"},
            {"id": "p3", "name": "Temperature"},
        ],
    }

    mock_client.get_asset_property_value.return_value = {
        "propertyValue": {"value": {"doubleValue": 100.0}}
    }

    def get_aggregates(
        assetId,
        propertyId,
        aggregateTypes,
        resolution,
        startDate,
        endDate,
        maxResults,
        qualities=None,
    ):
        agg_type = aggregateTypes[0]
        return {
            "aggregatedValues": [
                {
                    "timestamp": {"timeInSeconds": 1677628800, "offsetInNanos": 0},
                    "value": {agg_type: 42.5},
                },
                {
                    "timestamp": {"timeInSeconds": 1677628860, "offsetInNanos": 0},
                    "value": {agg_type: 45.0},
                },
            ]
        }

    mock_client.get_asset_property_aggregates.side_effect = get_aggregates

    repo = PropertyRepository(mock_client)
    service = PropertyService(repo)
    controller = PropertyController(service)

    event = {
        "body": {
            "assetId": "asset-1",
            "startTime": "2023-03-01",
            "endTime": "2023-03-03",
            "interval": "1m",
            "aggregateTypes": ["SUM"],
            "propertiesNeeded": ["Runtime", "Downtime"],
        }
    }

    # Act
    response = controller.get_property_aggregates(event)

    # Assert
    expected_buckets = [
        {"timestamp": 1677628800, "values": {"SUM": 42.5}},
        {"timestamp": 1677628860, "values": {"SUM": 45.0}},
    ]
    assert response["statusCode"] == 200
    assert response["data"] == {
        "Runtime": expected_buckets,
        "Downtime": expected_buckets,
    }
    assert "Temperature" not in response["data"]
    assert mock_client.get_asset_property_aggregates.call_count == 2
