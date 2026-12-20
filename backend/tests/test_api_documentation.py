from rest_framework.test import APIClient


def test_openapi_schema_endpoint_is_public_and_returns_openapi_document():
    response = APIClient().get("/api/v1/schema/")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/vnd.oai.openapi")
    assert response.data["openapi"].startswith("3.")
    assert "The Software Society - Digital Credentials API" in response.data["info"]["title"]


def test_swagger_ui_endpoint_is_available():
    response = APIClient().get("/api/v1/docs/")

    assert response.status_code == 200
    assert b"swagger-ui" in response.content.lower()


def test_redoc_endpoint_is_available():
    response = APIClient().get("/api/v1/redoc/")

    assert response.status_code == 200
    assert b"redoc" in response.content.lower()
