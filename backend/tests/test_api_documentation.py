from rest_framework.test import APIClient


def test_openapi_schema_endpoint_is_public_and_returns_openapi_document():
    response = APIClient().get("/api/v1/schema/")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/vnd.oai.openapi")
    assert response.data["openapi"].startswith("3.")
    assert "The Software Society - Digital Credentials API" in response.data["info"]["title"]


def test_openapi_schema_documents_badge_payment_and_team_workflows():
    response = APIClient().get("/api/v1/schema/")

    assert response.status_code == 200
    paths = response.data["paths"]

    assert "post" in paths[
        "/api/v1/events/{event_slug}/badges/{event_badge_id}/awards/"
    ]
    assert "post" in paths[
        "/api/v1/events/{event_slug}/badges/{event_badge_id}/credentials/issue-manual/"
    ]
    assert "post" in paths[
        "/api/v1/payments/{payment_id}/submissions/"
    ]
    assert "get" in paths["/api/v1/payments/review-queue/"]
    assert "post" in paths["/api/v1/teams/{id}/invite/"]
    assert "post" in paths["/api/v1/credentials/{credential_id}/replace/"]
    assert "post" in paths["/api/v1/auth/register/"]
    assert "post" in paths["/api/v1/auth/password-reset/"]
    assert "post" in paths["/api/v1/auth/password-reset/confirm/"]
    assert "post" in paths["/api/v1/auth/verify-email/"]
    assert "post" in paths["/api/v1/auth/resend-verification/"]
    assert "post" in paths["/api/v1/auth/login/"]
    assert "post" in paths["/api/v1/auth/google/"]
    assert "post" in paths["/api/v1/auth/token/refresh/"]
    assert "post" in paths["/api/v1/auth/logout/"]
    assert "get" in paths["/api/v1/auth/users/"]
    assert "post" in paths["/api/v1/auth/users/{user_id}/role/"]
    assert "get" in paths["/api/v1/auth/role-changes/"]


def test_swagger_ui_endpoint_is_available():
    response = APIClient().get("/api/v1/docs/")

    assert response.status_code == 200
    assert b"swagger-ui" in response.content.lower()


def test_redoc_endpoint_is_available():
    response = APIClient().get("/api/v1/redoc/")

    assert response.status_code == 200
    assert b"redoc" in response.content.lower()



def test_collection_endpoints_document_standard_pagination_parameters():
    response = APIClient().get("/api/v1/schema/")

    assert response.status_code == 200
    event_list = response.data["paths"]["/api/v1/events/"]["get"]
    registration_list = response.data["paths"]["/api/v1/registrations/"]["get"]

    for operation in (event_list, registration_list):
        parameter_names = {
            parameter["name"] for parameter in operation.get("parameters", [])
        }
        assert {"page", "page_size"}.issubset(parameter_names)

def test_payment_and_badge_award_lists_document_paginated_response_envelopes():
    response = APIClient().get("/api/v1/schema/")

    assert response.status_code == 200
    paths = response.data["paths"]
    collection_paths = (
        "/api/v1/payments/mine/",
        "/api/v1/payments/review-queue/",
        "/api/v1/events/{event_slug}/badges/{event_badge_id}/awards/",
    )

    for path in collection_paths:
        operation = paths[path]["get"]
        parameter_names = {
            parameter["name"] for parameter in operation.get("parameters", [])
        }
        assert {"page", "page_size"}.issubset(parameter_names)

        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        if "$ref" in schema:
            component_name = schema["$ref"].rsplit("/", 1)[-1]
            schema = response.data["components"]["schemas"][component_name]

        assert schema["type"] == "object"
        assert {"count", "next", "previous", "results"}.issubset(
            schema["properties"]
        )
