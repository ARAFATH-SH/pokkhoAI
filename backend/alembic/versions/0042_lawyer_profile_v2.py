"""Lawyer profile v2: full professional profile, verification, client view of every assigned lawyer.

public.lawyer_profiles gains (all nullable): designation(+_other), bar_association, enrollment_date,
hcd_enrollment_date, ad_enrollment_date, location_district/city, languages_other, bio_bn/bio_en (<= 1,000; the
old 500-character `bio` is copied into the matching one), practice_areas_other, court_practice(+_other),
specializations_summary, chamber_district, chamber_map_url, chamber_phone and the repeatable lists as JSON arrays
validated by the API (education, experience, memberships, expertise, notable_cases, achievements) plus
availability (weekly slots in Asia/Dhaka, notes, unavailable dates). There is no win-rate or success field.

client_visible_fields: NULL now means the v2 defaults (photo, designation, firm, practice areas, courts,
languages, availability, verified badges, phone). Explicit lists gain the three new default-on sections
(designation, availability, verified_badges); nothing a lawyer turned off becomes visible.

public.lawyer_verifications / lawyer_verification_files: one row per submission (history kept) and its
evidence files (private storage, never shown to clients). A lawyer can only read their own rows and insert
PENDING submissions; there is no UPDATE grant. Only app.review_lawyer_verification (SECURITY DEFINER, active
platform admin, never their own submission) sets verified/rejected with the expiry date.

Client view (Rule 8), SECURITY DEFINER, only for a client member of an OPEN case and only for lawyers who are
active lead/team lawyers on it: app.client_case_lawyers(case) and app.client_case_lawyer_profile(case, lawyer)
(every field NULL unless the lawyer shows it; badges only for verified, unexpired items; never files).
app.client_case_lawyer_contact (the lead lawyer card) uses the new defaults and bio columns.

Revision ID: 0042_lawyer_profile_v2
Revises: 0041_client_summaries
Create Date: 2026-12-14
"""

from alembic import op

revision = "0042_lawyer_profile_v2"
down_revision = "0041_client_summaries"
branch_labels = None
depends_on = None

DEFAULTS = ("ARRAY['photo','designation','firm','practice_areas','courts','languages','availability',"
            "'verified_badges','phone']")
JSON_LISTS = {"education": 10, "experience": 20, "memberships": 15, "expertise": 15, "notable_cases": 20,
              "achievements": 30}
NEW_COLUMNS = ("designation", "designation_other", "bar_association", "enrollment_date", "hcd_enrollment_date",
               "ad_enrollment_date", "location_district", "location_city", "languages_other", "bio_bn", "bio_en",
               "practice_areas_other", "court_practice", "court_practice_other", "specializations_summary",
               "chamber_district", "chamber_map_url", "chamber_phone", "availability", *JSON_LISTS)
COURTS = "ARRAY['appellate_division','high_court_division','district_sessions','metropolitan','tribunal','other']"

CONTACT = "app.client_case_lawyer_contact(uuid)"
CONTACT_SQL = """
CREATE FUNCTION app.client_case_lawyer_contact(p_case uuid)
RETURNS TABLE (lawyer_user_id uuid, full_name text, avatar_id uuid, firm text, phone text, email text,
               bar_enrollment_no text, courts text[], practice_areas text[], years_experience smallint,
               office_address text, languages text[], bio text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  WITH lead AS (
    SELECT u.id AS lawyer_user_id, u.full_name, u.phone AS account_phone, o.name AS organization_name, lp.*,
           COALESCE(lp.client_visible_fields, %(defaults)s) AS visible
    FROM public.cases c
    JOIN public.case_members m
      ON m.case_id = c.id AND m.role = 'lead_lawyer' AND m.status = 'active'
    JOIN public.users u ON u.id = m.user_id
    JOIN public.organizations o ON o.id = c.organization_id
    LEFT JOIN public.lawyer_profiles lp ON lp.user_id = u.id
    WHERE c.id = p_case
      AND c.status = 'open'
      AND app.is_client_member(p_case)
    LIMIT 1
  )
  SELECT lawyer_user_id, full_name,
         CASE WHEN 'photo' = ANY (visible) THEN avatar_id END,
         CASE WHEN 'firm' = ANY (visible)
              THEN COALESCE(NULLIF(btrim(chamber_name), ''), NULLIF(btrim(organization_name), '')) END,
         CASE WHEN 'phone' = ANY (visible)
              THEN COALESCE(NULLIF(btrim(public_phone), ''), NULLIF(btrim(account_phone), '')) END,
         CASE WHEN 'email' = ANY (visible) THEN NULLIF(btrim(public_email), '') END,
         CASE WHEN 'bar_enrollment_no' = ANY (visible) THEN NULLIF(btrim(bar_enrollment_no), '') END,
         CASE WHEN 'courts' = ANY (visible) THEN courts END,
         CASE WHEN 'practice_areas' = ANY (visible) THEN practice_areas END,
         CASE WHEN 'years_experience' = ANY (visible)
              THEN COALESCE((extract(year FROM now() AT TIME ZONE 'Asia/Dhaka')
                             - extract(year FROM enrollment_date))::smallint, years_experience) END,
         CASE WHEN 'office_address' = ANY (visible) THEN NULLIF(btrim(office_address), '') END,
         CASE WHEN 'languages' = ANY (visible) THEN languages END,
         CASE WHEN 'bio' = ANY (visible)
              THEN COALESCE(NULLIF(btrim(bio_bn), ''), NULLIF(btrim(bio_en), ''), NULLIF(btrim(bio), '')) END
  FROM lead
$$
""" % {"defaults": DEFAULTS}

OLD_CONTACT_SQL = CONTACT_SQL.replace(DEFAULTS, "ARRAY['photo', 'firm', 'phone']").replace(
    """COALESCE((extract(year FROM now() AT TIME ZONE 'Asia/Dhaka')
                             - extract(year FROM enrollment_date))::smallint, years_experience)""",
    "years_experience").replace(
    "COALESCE(NULLIF(btrim(bio_bn), ''), NULLIF(btrim(bio_en), ''), NULLIF(btrim(bio), ''))",
    "NULLIF(btrim(bio), '')")

VERIFIED_ITEMS = """
CREATE FUNCTION app.lawyer_verified_items(p_user uuid) RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  SELECT COALESCE(array_agg(item_type ORDER BY item_type), '{}')
  FROM (SELECT DISTINCT ON (item_type) item_type, status, expires_at
        FROM public.lawyer_verifications WHERE user_id = p_user
        ORDER BY item_type, submitted_at DESC, id) latest
  WHERE status = 'verified' AND (expires_at IS NULL OR expires_at > now())
$$
"""

CLIENT_LAWYERS = """
CREATE FUNCTION app.client_case_lawyers(p_case uuid)
RETURNS TABLE (lawyer_id uuid, full_name text, case_role text, avatar_id uuid, designation text,
               verified_lawyer boolean)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  SELECT u.id, u.full_name, m.role,
         CASE WHEN 'photo' = ANY (v.visible) THEN lp.avatar_id END,
         CASE WHEN 'designation' = ANY (v.visible) THEN lp.designation END,
         CASE WHEN 'verified_badges' = ANY (v.visible)
              THEN app.lawyer_verified_items(u.id) @> ARRAY['bar_enrollment', 'identity'] ELSE false END
  FROM public.cases c
  JOIN public.case_members m ON m.case_id = c.id AND m.status = 'active'
                            AND m.role IN ('lead_lawyer', 'team_lawyer')
  JOIN public.users u ON u.id = m.user_id AND u.status = 'active' AND u.role = 'lawyer'
  LEFT JOIN public.lawyer_profiles lp ON lp.user_id = u.id
  CROSS JOIN LATERAL (SELECT COALESCE(lp.client_visible_fields, %(defaults)s) AS visible) v
  WHERE c.id = p_case AND c.status = 'open' AND app.is_client_member(p_case)
  ORDER BY (m.role = 'lead_lawyer') DESC, u.full_name
$$
""" % {"defaults": DEFAULTS}

CLIENT_PROFILE = """
CREATE FUNCTION app.client_case_lawyer_profile(p_case uuid, p_lawyer uuid) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
  SELECT jsonb_build_object(
    'lawyer_id', u.id, 'full_name', u.full_name, 'case_role', m.role,
    'photo_id', CASE WHEN ('photo' = ANY (v.visible)) THEN lp.avatar_id END,
    'designation', CASE WHEN ('designation' = ANY (v.visible)) THEN lp.designation END,
    'designation_other', CASE WHEN ('designation' = ANY (v.visible)) THEN lp.designation_other END,
    'firm', CASE WHEN ('firm' = ANY (v.visible)) THEN COALESCE(NULLIF(btrim(lp.chamber_name), ''), NULLIF(btrim(o.name), '')) END,
    'location_district', CASE WHEN ('location' = ANY (v.visible)) THEN lp.location_district END,
    'location_city', CASE WHEN ('location' = ANY (v.visible)) THEN lp.location_city END,
    'languages', CASE WHEN ('languages' = ANY (v.visible)) THEN to_jsonb(lp.languages) END,
    'languages_other', CASE WHEN ('languages' = ANY (v.visible)) THEN lp.languages_other END,
    'phone', CASE WHEN ('phone' = ANY (v.visible)) THEN COALESCE(NULLIF(btrim(lp.public_phone), ''),
                         CASE WHEN m.role = 'lead_lawyer' THEN NULLIF(btrim(u.phone), '') END) END,
    'email', CASE WHEN ('email' = ANY (v.visible)) THEN NULLIF(btrim(lp.public_email), '') END,
    'bar_association', CASE WHEN ('bar_association' = ANY (v.visible)) THEN lp.bar_association END,
    'bar_enrollment_no', CASE WHEN ('bar_enrollment_no' = ANY (v.visible)) THEN NULLIF(btrim(lp.bar_enrollment_no), '') END,
    'enrollment_date', CASE WHEN ('bar_enrollment_no' = ANY (v.visible)) THEN lp.enrollment_date END,
    'hcd_enrollment_date', CASE WHEN ('bar_enrollment_no' = ANY (v.visible)) THEN lp.hcd_enrollment_date END,
    'ad_enrollment_date', CASE WHEN ('bar_enrollment_no' = ANY (v.visible)) THEN lp.ad_enrollment_date END,
    'years_experience', CASE WHEN ('years_experience' = ANY (v.visible))
        THEN COALESCE((extract(year FROM now() AT TIME ZONE 'Asia/Dhaka') - extract(year FROM lp.enrollment_date))::int,
                      lp.years_experience) END,
    'bio_bn', CASE WHEN ('bio' = ANY (v.visible)) THEN COALESCE(lp.bio_bn, CASE WHEN lp.bio_en IS NULL THEN lp.bio END) END,
    'bio_en', CASE WHEN ('bio' = ANY (v.visible)) THEN lp.bio_en END,
    'practice_areas', CASE WHEN ('practice_areas' = ANY (v.visible)) THEN to_jsonb(lp.practice_areas) END,
    'practice_areas_other', CASE WHEN ('practice_areas' = ANY (v.visible)) THEN lp.practice_areas_other END,
    'court_practice', CASE WHEN ('courts' = ANY (v.visible)) THEN to_jsonb(lp.court_practice) END,
    'court_practice_other', CASE WHEN ('courts' = ANY (v.visible)) THEN lp.court_practice_other END,
    'courts', CASE WHEN ('courts' = ANY (v.visible)) THEN to_jsonb(lp.courts) END,
    'education', CASE WHEN ('education' = ANY (v.visible)) THEN lp.education END,
    'experience', CASE WHEN ('experience' = ANY (v.visible)) THEN lp.experience END,
    'memberships', CASE WHEN ('memberships' = ANY (v.visible)) THEN lp.memberships END,
    'expertise', CASE WHEN ('expertise' = ANY (v.visible)) THEN lp.expertise END,
    'notable_cases', CASE WHEN ('notable_cases' = ANY (v.visible)) THEN lp.notable_cases END,
    'specializations_summary', CASE WHEN ('specializations' = ANY (v.visible)) THEN lp.specializations_summary END,
    'achievements', CASE WHEN ('achievements' = ANY (v.visible)) THEN lp.achievements END,
    'availability', CASE WHEN ('availability' = ANY (v.visible)) THEN lp.availability END,
    'office_address', CASE WHEN ('office_address' = ANY (v.visible)) THEN NULLIF(btrim(lp.office_address), '') END,
    'chamber_district', CASE WHEN ('office_address' = ANY (v.visible)) THEN lp.chamber_district END,
    'chamber_map_url', CASE WHEN ('office_address' = ANY (v.visible)) THEN lp.chamber_map_url END,
    'chamber_phone', CASE WHEN ('office_address' = ANY (v.visible)) THEN lp.chamber_phone END,
    'verified_items', CASE WHEN ('verified_badges' = ANY (v.visible)) THEN to_jsonb(app.lawyer_verified_items(u.id))
                           ELSE '[]'::jsonb END)
  FROM public.cases c
  JOIN public.case_members m ON m.case_id = c.id AND m.user_id = p_lawyer AND m.status = 'active'
                            AND m.role IN ('lead_lawyer', 'team_lawyer')
  JOIN public.users u ON u.id = m.user_id AND u.status = 'active' AND u.role = 'lawyer'
  JOIN public.organizations o ON o.id = c.organization_id
  LEFT JOIN public.lawyer_profiles lp ON lp.user_id = u.id
  CROSS JOIN LATERAL (SELECT COALESCE(lp.client_visible_fields, %(defaults)s) AS visible) v
  WHERE c.id = p_case AND c.status = 'open' AND app.is_client_member(p_case)
$$
""" % {"defaults": DEFAULTS}

QUEUE = """
CREATE FUNCTION app.lawyer_verification_queue(p_status text)
RETURNS TABLE (id uuid, user_id uuid, full_name text, email text, item_type text, status text,
               submitted_at timestamptz, reviewed_at timestamptz, review_note text, verified_at timestamptz,
               expires_at timestamptz, file_count bigint)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  PERFORM app.require_active_admin();
  RETURN QUERY
    SELECT v.id, v.user_id, u.full_name, u.email::text, v.item_type, v.status, v.submitted_at, v.reviewed_at,
           v.review_note, v.verified_at, v.expires_at,
           (SELECT count(*) FROM public.lawyer_verification_files f WHERE f.verification_id = v.id)
    FROM public.lawyer_verifications v JOIN public.users u ON u.id = v.user_id
    WHERE p_status IS NULL OR v.status = p_status
    ORDER BY v.submitted_at
    LIMIT 500;
END
$$
"""

ADMIN_FILE = """
CREATE FUNCTION app.lawyer_verification_file_for_admin(p_verification uuid, p_file uuid)
RETURNS TABLE (storage_key text, filename text, content_type text)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  PERFORM app.require_active_admin();
  RETURN QUERY SELECT f.storage_key, f.filename, f.content_type FROM public.lawyer_verification_files f
               WHERE f.id = p_file AND f.verification_id = p_verification;
END
$$
"""

ADMIN_FILES = """
CREATE FUNCTION app.lawyer_verification_files_for_admin(p_verification uuid)
RETURNS TABLE (id uuid, filename text, content_type text, size_bytes bigint, created_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  PERFORM app.require_active_admin();
  RETURN QUERY SELECT f.id, f.filename, f.content_type, f.size_bytes, f.created_at
               FROM public.lawyer_verification_files f WHERE f.verification_id = p_verification
               ORDER BY f.created_at;
END
$$
"""

REQUIRE_ADMIN = """
CREATE FUNCTION app.require_active_admin() RETURNS void
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM public.users u WHERE u.id = app.current_user_id() AND u.role = 'admin'
                                                AND u.status = 'active') THEN
    RAISE EXCEPTION 'admin only' USING ERRCODE = '42501';
  END IF;
END
$$
"""

REVIEW = """
CREATE FUNCTION app.review_lawyer_verification(p_id uuid, p_decision text, p_note text, p_valid_months int)
RETURNS TABLE (user_id uuid, item_type text, status text, verified_at timestamptz, expires_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
  v public.lawyer_verifications%%ROWTYPE;
BEGIN
  PERFORM app.require_active_admin();
  IF p_decision NOT IN ('verified', 'rejected', 'revoked') THEN
    RAISE EXCEPTION 'invalid decision' USING ERRCODE = '22023';
  END IF;
  IF p_valid_months IS NULL OR p_valid_months < 1 OR p_valid_months > 120 THEN
    RAISE EXCEPTION 'invalid validity' USING ERRCODE = '22023';
  END IF;
  SELECT * INTO v FROM public.lawyer_verifications lv WHERE lv.id = p_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'not found' USING ERRCODE = 'P0002';
  END IF;
  IF v.user_id = app.current_user_id() THEN
    RAISE EXCEPTION 'cannot review own submission' USING ERRCODE = '42501';
  END IF;
  IF (p_decision = 'revoked' AND v.status <> 'verified') OR (p_decision <> 'revoked' AND v.status <> 'pending') THEN
    RAISE EXCEPTION 'already reviewed' USING ERRCODE = '55000';
  END IF;
  IF p_decision = 'revoked' THEN
    -- Withdraw a verification (e.g. fraud found later): rejected at once; verified_at stays as history.
    IF NULLIF(btrim(p_note), '') IS NULL THEN
      RAISE EXCEPTION 'a reason is required' USING ERRCODE = '22023';
    END IF;
    UPDATE public.lawyer_verifications lv
       SET status = 'rejected', reviewed_by = app.current_user_id(), reviewed_at = now(),
           review_note = btrim(p_note), expires_at = now()
     WHERE lv.id = p_id;
    RETURN QUERY SELECT lv.user_id, lv.item_type, lv.status, lv.verified_at, lv.expires_at
                 FROM public.lawyer_verifications lv WHERE lv.id = p_id;
    RETURN;
  END IF;
  UPDATE public.lawyer_verifications lv
     SET status = p_decision, reviewed_by = app.current_user_id(), reviewed_at = now(),
         review_note = NULLIF(btrim(p_note), ''),
         verified_at = CASE WHEN p_decision = 'verified' THEN now() END,
         expires_at = CASE WHEN p_decision = 'verified' THEN now() + make_interval(months => p_valid_months) END
   WHERE lv.id = p_id;
  RETURN QUERY SELECT lv.user_id, lv.item_type, lv.status, lv.verified_at, lv.expires_at
               FROM public.lawyer_verifications lv WHERE lv.id = p_id;
END
$$
"""

FUNCTIONS = {
    "app.require_active_admin()": REQUIRE_ADMIN,
    "app.lawyer_verified_items(uuid)": VERIFIED_ITEMS,
    "app.client_case_lawyers(uuid)": CLIENT_LAWYERS,
    "app.client_case_lawyer_profile(uuid, uuid)": CLIENT_PROFILE,
    "app.lawyer_verification_queue(text)": QUEUE,
    "app.lawyer_verification_files_for_admin(uuid)": ADMIN_FILES,
    "app.lawyer_verification_file_for_admin(uuid, uuid)": ADMIN_FILE,
    "app.review_lawyer_verification(uuid, text, text, int)": REVIEW.replace("%%", "%"),
}
# Internal helpers that app_user may not call directly.
INTERNAL = {"app.lawyer_verified_items(uuid)"}


def _json_list(name: str, limit: int) -> str:
    return (f"ADD COLUMN {name} jsonb CHECK ({name} IS NULL OR (jsonb_typeof({name}) = 'array' "
            f"AND jsonb_array_length({name}) <= {limit}))")


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute(
        f"""
        ALTER TABLE public.lawyer_profiles
          ADD COLUMN designation text CHECK (designation IN ('advocate','senior_advocate','barrister','other')),
          ADD COLUMN designation_other text CHECK (char_length(designation_other) <= 100),
          ADD COLUMN bar_association text CHECK (char_length(bar_association) <= 200),
          ADD COLUMN enrollment_date date CHECK (enrollment_date >= DATE '1940-01-01'),
          ADD COLUMN hcd_enrollment_date date CHECK (hcd_enrollment_date >= DATE '1940-01-01'),
          ADD COLUMN ad_enrollment_date date CHECK (ad_enrollment_date >= DATE '1940-01-01'),
          ADD COLUMN location_district text CHECK (char_length(location_district) <= 100),
          ADD COLUMN location_city text CHECK (char_length(location_city) <= 100),
          ADD COLUMN languages_other text CHECK (char_length(languages_other) <= 100),
          ADD COLUMN bio_bn text CHECK (char_length(bio_bn) <= 1000),
          ADD COLUMN bio_en text CHECK (char_length(bio_en) <= 1000),
          ADD COLUMN practice_areas_other text CHECK (char_length(practice_areas_other) <= 200),
          ADD COLUMN court_practice text[] CHECK (court_practice <@ {COURTS}),
          ADD COLUMN court_practice_other text CHECK (char_length(court_practice_other) <= 200),
          ADD COLUMN specializations_summary text CHECK (char_length(specializations_summary) <= 1000),
          ADD COLUMN chamber_district text CHECK (char_length(chamber_district) <= 100),
          ADD COLUMN chamber_map_url text CHECK (chamber_map_url ~ '^https?://' AND char_length(chamber_map_url) <= 500),
          ADD COLUMN chamber_phone text CHECK (chamber_phone ~ '^\\+880[0-9]{{7,10}}$'),
          ADD COLUMN availability jsonb CHECK (availability IS NULL OR jsonb_typeof(availability) = 'object'),
          {", ".join(_json_list(name, limit) for name, limit in JSON_LISTS.items())}
        """
    )
    # The old 500-character bio goes to the language it is written in.
    op.execute("UPDATE public.lawyer_profiles SET bio_bn = bio WHERE bio ~ '[ঀ-৿]' AND bio_bn IS NULL")
    op.execute("UPDATE public.lawyer_profiles SET bio_en = bio WHERE bio IS NOT NULL AND bio !~ '[ঀ-৿]' "
               "AND bio_en IS NULL")
    op.execute(
        "UPDATE public.lawyer_profiles SET client_visible_fields = ARRAY(SELECT DISTINCT unnest("
        "client_visible_fields || ARRAY['designation','availability','verified_badges'])) "
        "WHERE client_visible_fields IS NOT NULL"
    )
    op.execute(f"GRANT UPDATE ({', '.join(NEW_COLUMNS)}) ON public.lawyer_profiles TO app_user")

    op.execute(
        """
        CREATE TABLE public.lawyer_verifications (
          id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id       uuid NOT NULL REFERENCES public.users(id),
          item_type     text NOT NULL CHECK (item_type IN ('bar_enrollment','identity','credentials','chamber')),
          status        text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','verified','rejected')),
          lawyer_note   text CHECK (char_length(lawyer_note) <= 500),
          submitted_at  timestamptz NOT NULL DEFAULT now(),
          reviewed_by   uuid REFERENCES public.users(id),
          reviewed_at   timestamptz,
          review_note   text CHECK (char_length(review_note) <= 500),
          verified_at   timestamptz,
          expires_at    timestamptz,
          CHECK (status <> 'verified' OR (verified_at IS NOT NULL AND expires_at IS NOT NULL)),
          CHECK (reviewed_by IS NULL OR reviewed_by <> user_id)
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX lawyer_verifications_one_pending ON public.lawyer_verifications (user_id, item_type) "
               "WHERE status = 'pending'")
    op.execute("CREATE INDEX lawyer_verifications_user ON public.lawyer_verifications (user_id, item_type, submitted_at DESC)")
    op.execute(
        """
        CREATE TABLE public.lawyer_verification_files (
          id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          verification_id uuid NOT NULL REFERENCES public.lawyer_verifications(id),
          user_id         uuid NOT NULL REFERENCES public.users(id),
          storage_key     text NOT NULL UNIQUE,
          filename        text NOT NULL CHECK (char_length(filename) BETWEEN 1 AND 200),
          content_type    text NOT NULL CHECK (content_type IN ('application/pdf','image/png','image/jpeg')),
          size_bytes      bigint NOT NULL CHECK (size_bytes > 0),
          sha256          text NOT NULL CHECK (length(sha256) = 64),
          scan_status     text NOT NULL,
          created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    for table in ("lawyer_verifications", "lawyer_verification_files"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_own_read ON public.{table} FOR SELECT TO app_user "
                   "USING (user_id = app.current_user_id())")
        op.execute(f"GRANT SELECT ON public.{table} TO app_user")
    # Column grants: a lawyer cannot choose the submission time, status or review columns at all.
    op.execute("GRANT INSERT (id, user_id, item_type, lawyer_note) ON public.lawyer_verifications TO app_user")
    op.execute("GRANT INSERT (id, verification_id, user_id, storage_key, filename, content_type, size_bytes, "
               "sha256, scan_status) ON public.lawyer_verification_files TO app_user")
    # A lawyer may only create a PENDING, unreviewed submission of their own; they can never set a status.
    op.execute("CREATE POLICY lawyer_verifications_own_insert ON public.lawyer_verifications FOR INSERT TO app_user "
               "WITH CHECK (user_id = app.current_user_id() AND status = 'pending' AND submitted_at <= now() "
               "AND reviewed_by IS NULL "
               "AND reviewed_at IS NULL AND verified_at IS NULL AND expires_at IS NULL AND review_note IS NULL)")
    op.execute("CREATE POLICY lawyer_verification_files_own_insert ON public.lawyer_verification_files FOR INSERT "
               "TO app_user WITH CHECK (user_id = app.current_user_id() AND EXISTS (SELECT 1 FROM "
               "public.lawyer_verifications v WHERE v.id = verification_id AND v.user_id = app.current_user_id() "
               "AND v.status = 'pending'))")

    op.execute(f"DROP FUNCTION {CONTACT}")
    op.execute(CONTACT_SQL)
    for signature, sql in FUNCTIONS.items():
        op.execute(sql)
    for signature in (CONTACT, *FUNCTIONS):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        if signature not in INTERNAL:
            op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO app_user")
    op.execute("SELECT app.ensure_owner_policies()")  # app_owner without BYPASSRLS (Neon; 0019)
    op.execute("RESET ROLE")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    for signature in reversed(list(FUNCTIONS)):
        op.execute(f"DROP FUNCTION {signature}")
    op.execute(f"DROP FUNCTION {CONTACT}")
    op.execute(OLD_CONTACT_SQL)
    op.execute(f"REVOKE ALL ON FUNCTION {CONTACT} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {CONTACT} TO app_user")
    op.execute("DROP TABLE public.lawyer_verification_files")
    op.execute("DROP TABLE public.lawyer_verifications")
    op.execute("ALTER TABLE public.lawyer_profiles " + ", ".join(f"DROP COLUMN {c}" for c in NEW_COLUMNS))
    op.execute("RESET ROLE")
