"""Lawyer profile v2: professional sections, conduct wording, client visibility, verification, evidence files.

All profile and case content is SAMPLE_DATA_NOT_REAL_LAW.
"""

import io
import os
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from PIL import Image

from tests.step_c_helpers import ORIGIN, lawyer_with_case, new_client, sample_pdf, sql_as
from tests.test_document_delete_and_team import second_lawyer
from tests.test_huge_documents import make_admin
from tests.test_large_documents import db_as_postgres
from tests.test_lawyer_profile import image_bytes, put_photo
from tests.test_phase2_exit import create_case, register_login
from tests.test_ui_bug_fixes import _client_with_login

PROFILE = "/api/v1/lawyer/profile"
VERIFY = "/api/v1/lawyer/profile/verifications"
ADMIN = "/api/v1/admin/lawyer-verifications"

FULL = {
    "designation": "advocate",
    "bar_association": "SAMPLE Dhaka Bar Association",
    "bar_enrollment_no": "SAMPLE-BC-1001",
    "enrollment_date": "2012-03-01",
    "hcd_enrollment_date": "2016-05-10",
    "chamber_name": "SAMPLE Chamber",
    "location_district": "Dhaka",
    "location_city": "Motijheel",
    "languages": ["bn", "en"],
    "bio_bn": "SAMPLE_DATA_NOT_REAL_LAW দেওয়ানি ও চেক ডিসঅনার মামলায় অভিজ্ঞ।",
    "bio_en": "SAMPLE_DATA_NOT_REAL_LAW civil and cheque dishonour practice.",
    "practice_areas": ["civil", "cheque_ni_act", "other"],
    "practice_areas_other": "SAMPLE banking",
    "court_practice": ["high_court_division", "district_sessions"],
    "education": [{"degree": "llb", "university": "SAMPLE University", "year": 2010},
                  {"degree": "other", "degree_other": "SAMPLE diploma", "university": "SAMPLE Institute"}],
    "experience": [{"organization": "SAMPLE Chamber", "role": "Associate", "from_year": 2012, "to_year": 2018},
                   {"organization": "SAMPLE Chamber", "role": "Partner", "from_year": 2018}],
    "memberships": [{"name": "SAMPLE Lawyers Association", "member_since": 2013}],
    "expertise": [{"tag": "Cheque dishonour", "description": "SAMPLE: notices and complaints under s.138."}],
    "notable_cases": [{"kind": "reported", "title": "SAMPLE_DATA_NOT_REAL_LAW v. SAMPLE (reported)",
                       "court": "High Court Division", "year": 2020, "role": "Junior counsel"}],
    "achievements": [{"type": "publication", "title": "SAMPLE article", "venue": "SAMPLE Law Journal",
                      "year": 2021, "link": "https://example.com/sample%20article"}],
    "specializations_summary": "SAMPLE summary of civil practice.",
    "availability": {"slots": [{"day": "sun", "start": "10:00", "end": "13:00"}], "notes": "By appointment",
                     "unavailable": [{"from": "2031-01-01", "to": "2031-01-07", "note": "SAMPLE leave"}]},
    "office_address": "SAMPLE House 1, Road 2",
    "chamber_district": "Dhaka",
    "chamber_map_url": "https://maps.example.com/?q=sample",
    "chamber_phone": "02-9551234",
    "public_email": "sample-public@example.com",
}


def patch(client, body):
    return client.patch(PROFILE, headers=ORIGIN, json=body)


def submit(client, item_type, files=None, note=None):
    files = files or [("files", ("enrollment.pdf", sample_pdf(["SAMPLE_DATA_NOT_REAL_LAW certificate"]),
                                 "application/pdf"))]
    return client.post(f"{VERIFY}/{item_type}", headers=ORIGIN, files=files,
                       data={"note": note} if note else None)


def admin_client(api_client):
    admin = new_client(api_client, 0)
    admin.__enter__()
    make_admin(UUID(register_login(admin, "verify-admin")))
    return admin


# ------------------------------------------------------------------ fields and repeatable entries
def test_full_profile_round_trip_years_from_enrollment_and_completeness(api_client):
    register_login(api_client, "profile-v2")
    saved = patch(api_client, FULL)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert [e["degree"] for e in body["education"]] == ["llb", "other"]
    assert body["experience"][1]["to_year"] is None  # current position
    assert body["availability"]["timezone"] == "Asia/Dhaka"
    assert body["availability"]["unavailable"][0] == {"from": "2031-01-01", "to": "2031-01-07", "note": "SAMPLE leave"}
    assert body["chamber_phone"] == "+88029551234"
    assert body["experience_source"] == "enrollment" and body["experience_years"] == date.today().year - 2012
    assert body["completeness"]["percent"] < 100  # photo and verification still missing
    assert {"photo", "bar_enrollment_verified", "identity_verified"} <= set(body["completeness"]["missing"])
    assert "education" not in body["completeness"]["missing"]

    # Lists replace the stored list; the manual number is used only without an enrollment date.
    body = patch(api_client, {"education": [], "enrollment_date": None, "years_experience": 7}).json()
    assert body["education"] == [] and (body["experience_years"], body["experience_source"]) == (7, "manual")
    assert "education" in body["completeness"]["missing"]


@pytest.mark.parametrize("bad", [
    {"designation": "judge"},
    {"designation": "other"},  # must be named
    {"education": [{"degree": "llb"}]},  # university required
    {"education": [{"degree": "llb", "university": "X", "year": 1850}]},
    {"experience": [{"organization": "X", "role": "Y", "from_year": 2020, "to_year": 2010}]},
    {"achievements": [{"type": "award", "title": "X", "link": "javascript:alert(1)"}]},
    {"availability": {"slots": [{"day": "sun", "start": "14:00", "end": "10:00"}]}},
    {"availability": {"slots": [{"day": "someday", "start": "10:00", "end": "11:00"}]}},
    {"availability": {"unavailable": [{"from": "2031-02-01", "to": "2031-01-01"}]}},
    {"court_practice": ["moon_court"]},
    {"enrollment_date": "2999-01-01"},
    {"bio_en": "x" * 1001},
    {"chamber_phone": "12"},
    {"chamber_map_url": "ftp://example.com"},
    {"notable_cases": [{"kind": "secret", "title": "X"}]},
    {"expertise": [{"tag": "t"}] * 16},  # too many entries
    {"win_rate": 90},  # no such field, ever
    {"success_percentage": 90},
])
def test_profile_field_validation(api_client, bad):
    register_login(api_client, "profile-v2-bad")
    assert patch(api_client, bad).status_code == 422, bad


@pytest.mark.parametrize("claim", [
    {"bio_en": "SAMPLE: 95% of my cases end in my client's favour."},
    {"bio_en": "SAMPLE: guaranteed results in every bail matter."},
    {"bio_bn": "SAMPLE: শতভাগ নিশ্চিত জয়।"},
    {"specializations_summary": "SAMPLE: success rate above ninety."},
    {"expertise": [{"tag": "Bail", "description": "SAMPLE: ৯০ শতাংশ জামিন।"}]},
    {"notable_cases": [{"kind": "anonymized", "title": "SAMPLE: never lost a cheque case"}]},
    {"availability": {"notes": "SAMPLE: win rate 80"}},
])
def test_percentages_and_guarantees_are_never_accepted_silently(api_client, claim):
    register_login(api_client, "profile-v2-conduct")
    refused = patch(api_client, claim)
    assert refused.status_code == 422 and refused.json()["code"] == "PROFILE_CONDUCT_WORDING", refused.text
    assert refused.json()["params"]["phrases"]  # the lawyer is told what to remove
    assert "আইনজীবী" in refused.json()["detail"] and "may not promise" in refused.json()["detail"]


def test_percent_signs_in_links_are_not_claims(api_client):
    register_login(api_client, "profile-v2-link")
    assert patch(api_client, {"achievements": FULL["achievements"]}).status_code == 200


# ------------------------------------------------------------------ client visibility
def test_clients_see_only_enabled_sections_of_lawyers_assigned_to_their_case(api_client):
    _, case_id = lawyer_with_case(api_client, "profile-v2-visible")
    assert patch(api_client, FULL).status_code == 200
    photo_id = put_photo(api_client, image_bytes("PNG")).json()["photo_id"]
    second_lawyer(api_client, case_id, {"can_run_ai": False})
    client = new_client(api_client, 0)
    with client:
        _client_with_login(api_client, client, case_id)
        team_id = next(l["lawyer_id"] for l in client.get(f"/api/v1/client/cases/{case_id}/lawyers").json()
                       if l["case_role"] == "team_lawyer")
        # (The helper's team lawyer belongs to two organizations, so the profile API refuses it: set it directly.)
        db_as_postgres(f"INSERT INTO lawyer_profiles (user_id, designation, bio_en) VALUES ('{team_id}', "
                       "'barrister', 'SAMPLE team bio') ON CONFLICT (user_id) DO UPDATE SET designation = "
                       "EXCLUDED.designation, bio_en = EXCLUDED.bio_en")
        lawyers = client.get(f"/api/v1/client/cases/{case_id}/lawyers").json()
        assert [(l["case_role"], l["designation"]) for l in lawyers] == [("lead_lawyer", "advocate"),
                                                                         ("team_lawyer", "barrister")]
        lead_id, team_id = lawyers[0]["lawyer_id"], lawyers[1]["lawyer_id"]
        base = f"/api/v1/client/cases/{case_id}/lawyers"
        profile = client.get(f"{base}/{lead_id}/profile").json()
        # Default ON: name, photo, designation, chamber, practice areas, courts, languages, availability, phone.
        assert (profile["photo_id"], profile["designation"], profile["firm"]) == (photo_id, "advocate",
                                                                                 "SAMPLE Chamber")
        assert profile["court_practice"] == ["high_court_division", "district_sessions"]
        assert profile["availability"]["notes"] == "By appointment" and profile["languages"] == ["bn", "en"]
        # Default OFF until the lawyer enables them.
        for hidden in ("email", "bio_bn", "bio_en", "education", "experience", "notable_cases", "achievements",
                       "bar_enrollment_no", "enrollment_date", "office_address", "chamber_phone", "location_city",
                       "years_experience", "memberships", "expertise", "specializations_summary"):
            assert profile[hidden] is None, hidden
        assert "files" not in str(profile) and "storage" not in str(profile)
        assert client.get(f"{base}/{lead_id}/photo").status_code == 200
        assert client.get(f"{base}/{team_id}/profile").json()["bio_en"] is None  # hidden by default

        assert patch(api_client, {"client_visible_fields": ["education", "bio", "office_address"]}).status_code == 200
        profile = client.get(f"{base}/{lead_id}/profile").json()
        assert profile["education"][0]["university"] == "SAMPLE University" and profile["bio_en"]
        assert profile["office_address"] == "SAMPLE House 1, Road 2" and profile["chamber_phone"] == "+88029551234"
        assert profile["photo_id"] is None and profile["designation"] is None and profile["phone"] is None
        assert client.get(f"{base}/{lead_id}/photo").status_code == 404

        # Nobody else: a lawyer not on the case, a random id.
        outsider = new_client(api_client, 0)
        with outsider:
            outsider_id = register_login(outsider, "profile-v2-outsider")
        assert client.get(f"{base}/{outsider_id}/profile").status_code == 404
        assert client.get(f"{base}/{uuid4()}/profile").status_code == 404
        assert client.get(f"{base}/{outsider_id}/photo").status_code == 404

    other_case = create_case(api_client, "SAMPLE-profile-v2-other")
    other_client = new_client(api_client, 0)
    with other_client:
        _client_with_login(api_client, other_client, other_case)
        assert other_client.get(f"/api/v1/client/cases/{case_id}/lawyers/{lead_id}/profile").status_code == 404
        assert other_client.get(f"/api/v1/client/cases/{case_id}/lawyers").json() == []
        assert other_client.get(f"/api/v1/client/cases/{case_id}/lawyers/{lead_id}/photo").status_code == 404
        assert other_client.get(PROFILE).status_code == 403  # clients never use lawyer routes


# ------------------------------------------------------------------ verification
def test_the_lawyer_cannot_verify_themself(api_client, local_app_user_database_url):
    user_id = UUID(register_login(api_client, "profile-v2-self"))
    pending = submit(api_client, "bar_enrollment")
    assert pending.status_code == 201, pending.text
    item = next(i for i in pending.json()["items"] if i["item_type"] == "bar_enrollment")
    assert item["status"] == "pending" and len(item["files"]) == 1
    assert submit(api_client, "bar_enrollment").status_code == 409  # one pending submission at a time
    # No API for it: the admin route refuses a lawyer, and the profile has no status field.
    assert api_client.post(f"{ADMIN}/{item['verification_id']}/review", headers=ORIGIN,
                           json={"decision": "verified"}).status_code == 403
    assert patch(api_client, {"verification_status": "verified"}).status_code == 422
    # Not in the database either: no UPDATE grant, and RLS allows only pending inserts.
    with pytest.raises(Exception):
        sql_as(local_app_user_database_url, user_id,
               "UPDATE public.lawyer_verifications SET status = 'verified' WHERE user_id = :u", u=user_id)
    with pytest.raises(Exception):
        sql_as(local_app_user_database_url, user_id,
               "INSERT INTO public.lawyer_verifications (user_id, item_type, status, verified_at, expires_at) "
               "VALUES (:u, 'identity', 'verified', now(), now() + interval '1 year')", u=user_id)
    with pytest.raises(Exception):
        sql_as(local_app_user_database_url, user_id,
               "SELECT * FROM app.review_lawyer_verification(:i, 'verified', NULL, 12)", i=item["verification_id"])
    assert api_client.get(VERIFY).json()["badges"] == []


def test_admin_approves_and_rejects_badges_follow_and_expire(api_client):
    _, case_id = lawyer_with_case(api_client, "profile-v2-admin")
    admin = admin_client(api_client)
    try:
        assert admin.get(VERIFY).status_code == 403  # an admin is not a lawyer
        bar = submit(api_client, "bar_enrollment", note="SAMPLE certificate")
        identity = submit(api_client, "identity")
        ids = {i["item_type"]: i["verification_id"] for i in identity.json()["items"] if i["verification_id"]}
        queue = admin.get(ADMIN).json()
        assert {q["id"] for q in queue} >= set(ids.values()) and all(q["status"] == "pending" for q in queue)
        assert admin.post(f"{ADMIN}/{ids['identity']}/review", headers=ORIGIN,
                          json={"decision": "rejected"}).status_code == 422  # a reason is required
        approved = admin.post(f"{ADMIN}/{ids['bar_enrollment']}/review", headers=ORIGIN,
                              json={"decision": "verified", "note": "SAMPLE checked"})
        assert approved.status_code == 200 and approved.json()["status"] == "verified"
        assert approved.json()["expires_at"][:4] == str(date.today().year + 1)  # 12 months by default
        assert admin.post(f"{ADMIN}/{ids['bar_enrollment']}/review", headers=ORIGIN,
                          json={"decision": "rejected", "note": "x"}).status_code == 409  # decided once
        mine = api_client.get(VERIFY).json()
        assert mine["badges"] == ["bar_enrollment"] and mine["verified_lawyer"] is False  # identity still pending

        rejected = admin.post(f"{ADMIN}/{ids['identity']}/review", headers=ORIGIN,
                              json={"decision": "rejected", "note": "SAMPLE: photo unreadable"})
        assert rejected.json()["status"] == "rejected"
        item = next(i for i in api_client.get(VERIFY).json()["items"] if i["item_type"] == "identity")
        assert (item["status"], item["review_note"]) == ("rejected", "SAMPLE: photo unreadable")
        again = submit(api_client, "identity")  # resubmit after a rejection
        new_id = next(i for i in again.json()["items"] if i["item_type"] == "identity")["verification_id"]
        admin.post(f"{ADMIN}/{new_id}/review", headers=ORIGIN, json={"decision": "verified"})
        mine = api_client.get(VERIFY).json()
        assert sorted(mine["badges"]) == ["bar_enrollment", "identity"] and mine["verified_lawyer"] is True

        client = new_client(api_client, 0)
        with client:
            _client_with_login(api_client, client, case_id)
            lawyer = client.get(f"/api/v1/client/cases/{case_id}/lawyers").json()[0]
            assert lawyer["verified_lawyer"] is True
            profile = client.get(f"/api/v1/client/cases/{case_id}/lawyers/{lawyer['lawyer_id']}/profile").json()
            assert sorted(profile["badges"]) == ["bar_enrollment", "identity"] and profile["verified_lawyer"]
            # Expiry: past the re-verification date the badge disappears everywhere.
            db_as_postgres(f"UPDATE lawyer_verifications SET expires_at = now() - interval '1 day' "
                           f"WHERE id = '{new_id}'")
            profile = client.get(f"/api/v1/client/cases/{case_id}/lawyers/{lawyer['lawyer_id']}/profile").json()
            assert profile["badges"] == ["bar_enrollment"] and profile["verified_lawyer"] is False
        item = next(i for i in api_client.get(VERIFY).json()["items"] if i["item_type"] == "identity")
        assert item["status"] == "expired" and api_client.get(VERIFY).json()["verified_lawyer"] is False
        assert "identity_verified" in api_client.get(PROFILE).json()["completeness"]["missing"]
    finally:
        admin.__exit__(None, None, None)


def test_evidence_is_served_only_to_its_owner_and_admins(api_client):
    _, case_id = lawyer_with_case(api_client, "profile-v2-files")
    png = image_bytes("PNG")
    created = submit(api_client, "credentials", files=[
        ("files", ("degree.png", png, "image/png")),
        ("files", ("../../etc/passwd.pdf", sample_pdf(["SAMPLE"]), "application/pdf"))])
    assert created.status_code == 201, created.text
    item = next(i for i in created.json()["items"] if i["item_type"] == "credentials")
    file_id = item["files"][0]["id"]
    assert [f["filename"] for f in item["files"]] == ["degree.png", "passwd.pdf"]  # no path in the name
    own = api_client.get(f"{VERIFY}/files/{file_id}")
    assert own.status_code == 200 and own.content == png and "no-store" in own.headers["cache-control"]

    other = new_client(api_client, 0)
    with other:
        register_login(other, "profile-v2-other-lawyer")
        assert other.get(f"{VERIFY}/files/{file_id}").status_code == 404
        assert other.get(f"{ADMIN}/{item['verification_id']}/files/{file_id}").status_code == 403
    client = new_client(api_client, 0)
    with client:
        _client_with_login(api_client, client, case_id)
        assert client.get(f"{VERIFY}/files/{file_id}").status_code == 403
        assert client.get(f"{ADMIN}/{item['verification_id']}/files").status_code == 403
    admin = admin_client(api_client)
    try:
        listed = admin.get(f"{ADMIN}/{item['verification_id']}/files").json()
        assert [f["id"] for f in listed] == [f["id"] for f in item["files"]]
        assert admin.get(f"{ADMIN}/{item['verification_id']}/files/{file_id}").content == png
        assert admin.get(f"{ADMIN}/{uuid4()}/files/{file_id}").status_code == 404
    finally:
        admin.__exit__(None, None, None)

    bad = submit(api_client, "chamber", files=[("files", ("x.txt", b"plain text", "text/plain"))])
    assert bad.status_code == 415
    too_many = submit(api_client, "chamber", files=[("files", (f"{i}.png", png, "image/png")) for i in range(6)])
    assert too_many.status_code == 422


# ------------------------------------------------------------------ hardening (security review follow-ups)
def test_migration_adds_owner_policies_for_neon():
    """On Neon app_owner has no BYPASSRLS: without its policy the definer functions would see no rows."""
    source = (Path(__file__).parents[1] / "alembic/versions/0042_lawyer_profile_v2.py").read_text()
    upgrade = source.split("def upgrade()")[1].split("def downgrade()")[0]
    assert 'SELECT app.ensure_owner_policies()' in upgrade


def test_admin_functions_and_other_lawyers_rows_are_closed_to_lawyers(api_client, local_app_user_database_url):
    owner = UUID(register_login(api_client, "profile-v2-owner"))
    verification_id = next(i for i in submit(api_client, "identity").json()["items"]
                           if i["item_type"] == "identity")["verification_id"]
    intruder = new_client(api_client, 0)
    with intruder:
        intruder_id = UUID(register_login(intruder, "profile-v2-intruder"))
    for query in ("SELECT * FROM app.lawyer_verification_queue(NULL)",
                  "SELECT * FROM app.lawyer_verification_files_for_admin(:v)",
                  "SELECT * FROM app.lawyer_verified_items(:o)"):
        with pytest.raises(Exception):
            sql_as(local_app_user_database_url, intruder_id, query, v=verification_id, o=owner)
    with pytest.raises(Exception):  # no file in someone else's submission
        sql_as(local_app_user_database_url, intruder_id,
               "INSERT INTO public.lawyer_verification_files (verification_id, user_id, storage_key, filename, "
               "content_type, size_bytes, sha256, scan_status) VALUES (:v, :u, 'x/y', 'x.pdf', 'application/pdf', 1, "
               "repeat('a', 64), 'not_configured')", v=verification_id, u=intruder_id)
    with pytest.raises(Exception):  # no back-dating or pinning a submission time
        sql_as(local_app_user_database_url, owner,
               "INSERT INTO public.lawyer_verifications (user_id, item_type, submitted_at) "
               "VALUES (:u, 'chamber', now() + interval '10 years')", u=owner)
    assert sql_as(local_app_user_database_url, intruder_id,
                  "SELECT count(*) FROM public.lawyer_verifications WHERE id = :v", v=verification_id) in (0, [(0,)])


def test_admin_cannot_review_own_submission_and_can_revoke(api_client):
    register_login(api_client, "profile-v2-revoke")
    admin = admin_client(api_client)
    try:
        admin_id = admin.get("/api/v1/me").json()["id"]
        own = db_as_postgres(f"INSERT INTO lawyer_verifications (user_id, item_type) VALUES ('{admin_id}', "
                             "'identity') RETURNING id")[0][0]
        assert admin.post(f"{ADMIN}/{own}/review", headers=ORIGIN, json={"decision": "verified"}).status_code == 403
        vid = next(i for i in submit(api_client, "bar_enrollment").json()["items"]
                   if i["item_type"] == "bar_enrollment")["verification_id"]
        assert admin.post(f"{ADMIN}/{vid}/review", headers=ORIGIN,
                          json={"decision": "revoked", "note": "x"}).status_code == 409  # only a verified item
        admin.post(f"{ADMIN}/{vid}/review", headers=ORIGIN, json={"decision": "verified"})
        assert api_client.get(VERIFY).json()["badges"] == ["bar_enrollment"]
        assert admin.post(f"{ADMIN}/{vid}/review", headers=ORIGIN,
                          json={"decision": "revoked"}).status_code == 422  # a reason is required
        revoked = admin.post(f"{ADMIN}/{vid}/review", headers=ORIGIN,
                             json={"decision": "revoked", "note": "SAMPLE: certificate withdrawn"})
        assert revoked.status_code == 200 and revoked.json()["status"] == "rejected"
        mine = api_client.get(VERIFY).json()
        item = next(i for i in mine["items"] if i["item_type"] == "bar_enrollment")
        assert mine["badges"] == [] and item["status"] == "rejected" and item["verified_at"]  # history kept
    finally:
        admin.__exit__(None, None, None)


def test_team_lawyers_account_phone_is_not_shown_and_inactive_lawyers_are_hidden(api_client):
    _, case_id = lawyer_with_case(api_client, "profile-v2-team-phone")
    second_lawyer(api_client, case_id, {"can_run_ai": False})
    client = new_client(api_client, 0)
    with client:
        _client_with_login(api_client, client, case_id)
        base = f"/api/v1/client/cases/{case_id}/lawyers"
        team_id = next(l["lawyer_id"] for l in client.get(base).json() if l["case_role"] == "team_lawyer")
        db_as_postgres(f"UPDATE users SET phone = '+8801711111111' WHERE id = '{team_id}'")
        assert client.get(f"{base}/{team_id}/profile").json()["phone"] is None  # login phone stays private
        db_as_postgres(f"UPDATE users SET status = 'deactivated' WHERE id = '{team_id}'")
        assert client.get(f"{base}/{team_id}/profile").status_code == 404
        assert [l["case_role"] for l in client.get(base).json()] == ["lead_lawyer"]


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "JAVASCRIPT:alert(1)", "//evil"])
def test_map_link_must_be_http(api_client, url):
    register_login(api_client, "profile-v2-map")
    assert patch(api_client, {"chamber_map_url": url}).status_code == 422


def test_evidence_files_up_to_10_mb_are_accepted(api_client):
    register_login(api_client, "profile-v2-big")
    buffer = io.BytesIO()
    Image.frombytes("RGB", (1100, 1100), os.urandom(1100 * 1100 * 3)).save(buffer, "PNG", compress_level=0)
    big = buffer.getvalue()
    assert 3 * 1024 * 1024 < len(big) < 10 * 1024 * 1024
    created = submit(api_client, "chamber", files=[("files", ("scan.png", big, "image/png"))])
    assert created.status_code == 201, created.text[:300]
