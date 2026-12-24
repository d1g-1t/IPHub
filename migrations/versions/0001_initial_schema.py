from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_organizations")),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_audit_events_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index("ix_audit_events_org_created", "audit_events", ["org_id", "created_at"], unique=False)
    op.create_index(op.f("ix_audit_events_org_id"), "audit_events", ["org_id"], unique=False)
    op.create_table(
        "deadlines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("subject_type", sa.String(length=20), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("nominal_due", sa.Date(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("basis", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("completed_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_deadlines_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deadlines")),
        sa.UniqueConstraint("org_id", "key", name=op.f("uq_deadlines_org_id")),
    )
    op.create_index(op.f("ix_deadlines_due_on"), "deadlines", ["due_on"], unique=False)
    op.create_index(op.f("ix_deadlines_org_id"), "deadlines", ["org_id"], unique=False)
    op.create_index(op.f("ix_deadlines_status"), "deadlines", ["status"], unique=False)
    op.create_index(op.f("ix_deadlines_subject_id"), "deadlines", ["subject_id"], unique=False)
    op.create_table(
        "parties",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("commercial", sa.Boolean(), nullable=False),
        sa.Column("inn", sa.String(length=12), nullable=True),
        sa.Column("ogrn", sa.String(length=15), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_parties_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parties")),
    )
    op.create_index(op.f("ix_parties_org_id"), "parties", ["org_id"], unique=False)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=100), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_users_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(op.f("ix_users_org_id"), "users", ["org_id"], unique=False)
    op.create_table(
        "watch_feed_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("reference", sa.String(length=200), nullable=False),
        sa.Column("designation", sa.String(length=500), nullable=False),
        sa.Column("classes", sa.JSON(), nullable=False),
        sa.Column("applicant", sa.String(length=500), nullable=True),
        sa.Column("published_on", sa.Date(), nullable=False),
        sa.Column("processed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_watch_feed_entries_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_watch_feed_entries")),
        sa.UniqueConstraint("org_id", "source", "reference", name=op.f("uq_watch_feed_entries_org_id")),
    )
    op.create_index(op.f("ix_watch_feed_entries_org_id"), "watch_feed_entries", ["org_id"], unique=False)
    op.create_index(op.f("ix_watch_feed_entries_processed"), "watch_feed_entries", ["processed"], unique=False)
    op.create_table(
        "licenses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("licensor_id", sa.Uuid(), nullable=False),
        sa.Column("licensee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("findings", sa.JSON(), nullable=False),
        sa.Column("effective_end", sa.Date(), nullable=False),
        sa.Column("registration_number", sa.String(length=64), nullable=True),
        sa.Column("registered_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["licensee_id"], ["parties.id"], name=op.f("fk_licenses_licensee_id_parties")),
        sa.ForeignKeyConstraint(["licensor_id"], ["parties.id"], name=op.f("fk_licenses_licensor_id_parties")),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_licenses_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_licenses")),
    )
    op.create_index(op.f("ix_licenses_org_id"), "licenses", ["org_id"], unique=False)
    op.create_table(
        "patents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=1000), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("application_number", sa.String(length=32), nullable=True),
        sa.Column("patent_number", sa.String(length=32), nullable=True),
        sa.Column("filing_date", sa.Date(), nullable=False),
        sa.Column("grant_date", sa.Date(), nullable=True),
        sa.Column("design_renewals", sa.Integer(), nullable=False),
        sa.Column("extension_months", sa.Integer(), nullable=False),
        sa.Column("paid_through_year", sa.Integer(), nullable=False),
        sa.Column("open_license_published_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_patents_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["parties.id"], name=op.f("fk_patents_owner_id_parties")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patents")),
    )
    op.create_index(op.f("ix_patents_org_id"), "patents", ["org_id"], unique=False)
    op.create_table(
        "trademarks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("designation", sa.String(length=500), nullable=False),
        sa.Column("form", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("collective", sa.Boolean(), nullable=False),
        sa.Column("classes", sa.JSON(), nullable=False),
        sa.Column("application_number", sa.String(length=32), nullable=True),
        sa.Column("filing_date", sa.Date(), nullable=False),
        sa.Column("registration_number", sa.String(length=32), nullable=True),
        sa.Column("registration_date", sa.Date(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("renewals", sa.Integer(), nullable=False),
        sa.Column("last_use_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_trademarks_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["parties.id"], name=op.f("fk_trademarks_owner_id_parties")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trademarks")),
    )
    op.create_index(op.f("ix_trademarks_org_id"), "trademarks", ["org_id"], unique=False)
    op.create_index(op.f("ix_trademarks_status"), "trademarks", ["status"], unique=False)
    op.create_table(
        "alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("trademark_id", sa.Uuid(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.JSON(), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("case_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["entry_id"],
            ["watch_feed_entries.id"],
            name=op.f("fk_alerts_entry_id_watch_feed_entries"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_alerts_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["trademark_id"], ["trademarks.id"], name=op.f("fk_alerts_trademark_id_trademarks"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alerts")),
        sa.UniqueConstraint("trademark_id", "entry_id", name=op.f("uq_alerts_trademark_id")),
    )
    op.create_index(op.f("ix_alerts_org_id"), "alerts", ["org_id"], unique=False)
    op.create_index(op.f("ix_alerts_status"), "alerts", ["status"], unique=False)
    op.create_table(
        "enforcement_cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("trademark_id", sa.Uuid(), nullable=False),
        sa.Column("infringer_name", sa.String(length=500), nullable=False),
        sa.Column("infringer_kind", sa.String(length=20), nullable=False),
        sa.Column("forum", sa.String(length=20), nullable=False),
        sa.Column("remedies", sa.JSON(), nullable=False),
        sa.Column("stage", sa.String(length=20), nullable=False),
        sa.Column("claim_sent_on", sa.Date(), nullable=True),
        sa.Column("claim_answer_days", sa.Integer(), nullable=True),
        sa.Column("claim_refused", sa.Boolean(), nullable=False),
        sa.Column("compensation_claimed", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_enforcement_cases_org_id_organizations"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["trademark_id"], ["trademarks.id"], name=op.f("fk_enforcement_cases_trademark_id_trademarks")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_enforcement_cases")),
    )
    op.create_index(op.f("ix_enforcement_cases_org_id"), "enforcement_cases", ["org_id"], unique=False)
    op.create_index(op.f("ix_enforcement_cases_stage"), "enforcement_cases", ["stage"], unique=False)
    op.create_table(
        "license_objects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("license_id", sa.Uuid(), nullable=False),
        sa.Column("trademark_id", sa.Uuid(), nullable=True),
        sa.Column("patent_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["license_id"], ["licenses.id"], name=op.f("fk_license_objects_license_id_licenses"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["patent_id"], ["patents.id"], name=op.f("fk_license_objects_patent_id_patents")),
        sa.ForeignKeyConstraint(
            ["trademark_id"], ["trademarks.id"], name=op.f("fk_license_objects_trademark_id_trademarks")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_license_objects")),
    )
    op.create_index(op.f("ix_license_objects_license_id"), "license_objects", ["license_id"], unique=False)
    op.create_table(
        "office_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trademark_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("sent_on", sa.Date(), nullable=False),
        sa.Column("copies_requested_on", sa.Date(), nullable=True),
        sa.Column("copies_sent_on", sa.Date(), nullable=True),
        sa.Column("extension_months", sa.Integer(), nullable=False),
        sa.Column("response_due", sa.Date(), nullable=False),
        sa.Column("responded_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["trademark_id"],
            ["trademarks.id"],
            name=op.f("fk_office_actions_trademark_id_trademarks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_office_actions")),
    )
    op.create_index(op.f("ix_office_actions_trademark_id"), "office_actions", ["trademark_id"], unique=False)
    op.create_table(
        "patent_payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patent_id", sa.Uuid(), nullable=False),
        sa.Column("first_year", sa.Integer(), nullable=False),
        sa.Column("last_year", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("grace", sa.Boolean(), nullable=False),
        sa.Column("restoration", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["patent_id"], ["patents.id"], name=op.f("fk_patent_payments_patent_id_patents"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patent_payments")),
        sa.UniqueConstraint("patent_id", "first_year", name=op.f("uq_patent_payments_patent_id")),
    )
    op.create_index(op.f("ix_patent_payments_patent_id"), "patent_payments", ["patent_id"], unique=False)
    op.create_table(
        "use_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("trademark_id", sa.Uuid(), nullable=False),
        sa.Column("used_on", sa.Date(), nullable=False),
        sa.Column("nice_class", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["trademark_id"],
            ["trademarks.id"],
            name=op.f("fk_use_evidence_trademark_id_trademarks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_use_evidence")),
    )
    op.create_index(op.f("ix_use_evidence_trademark_id"), "use_evidence", ["trademark_id"], unique=False)
    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("captured_on", sa.Date(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["enforcement_cases.id"],
            name=op.f("fk_evidence_case_id_enforcement_cases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence")),
        sa.UniqueConstraint("case_id", "sha256", name=op.f("uq_evidence_case_id")),
    )
    op.create_index(op.f("ix_evidence_case_id"), "evidence", ["case_id"], unique=False)
    op.create_table(
        "takedowns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("sent_on", sa.Date(), nullable=False),
        sa.Column("resolved_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["enforcement_cases.id"],
            name=op.f("fk_takedowns_case_id_enforcement_cases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_takedowns")),
    )
    op.create_index(op.f("ix_takedowns_case_id"), "takedowns", ["case_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_takedowns_case_id"), table_name="takedowns")
    op.drop_table("takedowns")
    op.drop_index(op.f("ix_evidence_case_id"), table_name="evidence")
    op.drop_table("evidence")
    op.drop_index(op.f("ix_use_evidence_trademark_id"), table_name="use_evidence")
    op.drop_table("use_evidence")
    op.drop_index(op.f("ix_patent_payments_patent_id"), table_name="patent_payments")
    op.drop_table("patent_payments")
    op.drop_index(op.f("ix_office_actions_trademark_id"), table_name="office_actions")
    op.drop_table("office_actions")
    op.drop_index(op.f("ix_license_objects_license_id"), table_name="license_objects")
    op.drop_table("license_objects")
    op.drop_index(op.f("ix_enforcement_cases_stage"), table_name="enforcement_cases")
    op.drop_index(op.f("ix_enforcement_cases_org_id"), table_name="enforcement_cases")
    op.drop_table("enforcement_cases")
    op.drop_index(op.f("ix_alerts_status"), table_name="alerts")
    op.drop_index(op.f("ix_alerts_org_id"), table_name="alerts")
    op.drop_table("alerts")
    op.drop_index(op.f("ix_trademarks_status"), table_name="trademarks")
    op.drop_index(op.f("ix_trademarks_org_id"), table_name="trademarks")
    op.drop_table("trademarks")
    op.drop_index(op.f("ix_patents_org_id"), table_name="patents")
    op.drop_table("patents")
    op.drop_index(op.f("ix_licenses_org_id"), table_name="licenses")
    op.drop_table("licenses")
    op.drop_index(op.f("ix_watch_feed_entries_processed"), table_name="watch_feed_entries")
    op.drop_index(op.f("ix_watch_feed_entries_org_id"), table_name="watch_feed_entries")
    op.drop_table("watch_feed_entries")
    op.drop_index(op.f("ix_users_org_id"), table_name="users")
    op.drop_table("users")
    op.drop_index(op.f("ix_parties_org_id"), table_name="parties")
    op.drop_table("parties")
    op.drop_index(op.f("ix_deadlines_subject_id"), table_name="deadlines")
    op.drop_index(op.f("ix_deadlines_status"), table_name="deadlines")
    op.drop_index(op.f("ix_deadlines_org_id"), table_name="deadlines")
    op.drop_index(op.f("ix_deadlines_due_on"), table_name="deadlines")
    op.drop_table("deadlines")
    op.drop_index(op.f("ix_audit_events_org_id"), table_name="audit_events")
    op.drop_index("ix_audit_events_org_created", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("organizations")
