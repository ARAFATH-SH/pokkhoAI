"""Schema contract: the queries that read client_profiles.client_id run on a migrated DB.

Production once ran code that selected cp.client_id before migration 0029 was applied.
These tests fail on any database that is behind head, so that drift shows up in CI.
All data is SAMPLE_DATA_NOT_REAL_LAW.
"""

import re
from uuid import UUID


from tests.test_client_password import (
    _create_case,
    _create_client,
    _register_login,
)
from tests.step_c_helpers import sql_as


def test_client_profiles_has_required_client_id_column(api_client, local_app_user_database_url) -> None:
    _, lawyer_id = _register_login(api_client)
    rows = sql_as(
        local_app_user_database_url,
        UUID(lawyer_id),
        """
        SELECT is_nullable FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'client_profiles'
          AND column_name = 'client_id'
        """,
    )
    assert rows == [("NO",)], "client_profiles.client_id missing or nullable: run alembic upgrade head"


def test_clients_list_and_case_members_return_client_codes(api_client) -> None:
    _register_login(api_client)
    case_id = _create_case(api_client)
    created = _create_client(api_client, case_id=case_id)
    assert re.fullmatch(r"CL-\d{4,}", created["client_id"])

    listed = api_client.get("/api/v1/clients")
    assert listed.status_code == 200
    assert created["client_id"] in {row["client_id"] for row in listed.json()}

    members = api_client.get(f"/api/v1/cases/{case_id}/members")
    assert members.status_code == 200
    client_member = next(m for m in members.json() if m["role"] == "client")
    assert client_member["client_id"] == created["client_id"]


def test_client_codes_are_unique_and_sequential(api_client) -> None:
    _register_login(api_client)
    first = _create_client(api_client)["client_id"]
    second = _create_client(api_client)["client_id"]
    assert first != second
    assert int(second[3:]) > int(first[3:])
