"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-18 11:55:48.098066
"""

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "recruiters",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recruiters")),
        sa.UniqueConstraint("email", name=op.f("uq_recruiters_email")),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("jd_text", sa.Text(), nullable=False),
        sa.Column("card", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("public_summary", sa.Text(), nullable=True),
        sa.Column("client_name", sa.Text(), nullable=True),
        sa.Column("is_public", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("pay_min", sa.Integer(), nullable=True),
        sa.Column("pay_max", sa.Integer(), nullable=True),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'open', 'closed')", name=op.f("ck_roles_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["recruiters.id"],
            name=op.f("fk_roles_owner_id_recruiters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
    )
    op.create_index(op.f("ix_roles_owner_id"), "roles", ["owner_id"], unique=False)
    op.create_table(
        "invites",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("role_id", sa.UUID(), nullable=True),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["recruiters.id"],
            name=op.f("fk_invites_owner_id_recruiters"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_invites_role_id_roles"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invites")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invites_token_hash")),
    )
    op.create_index(op.f("ix_invites_owner_id"), "invites", ["owner_id"], unique=False)
    op.create_index(op.f("ix_invites_role_id"), "invites", ["role_id"], unique=False)
    op.create_table(
        "role_requirements",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("role_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "keywords",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=True),
        sa.CheckConstraint(
            "kind IN ('must', 'nice')", name=op.f("ck_role_requirements_kind_valid")
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_role_requirements_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_requirements")),
    )
    op.create_index(
        op.f("ix_role_requirements_role_id"), "role_requirements", ["role_id"], unique=False
    )
    op.create_table(
        "candidates",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("invite_id", sa.UUID(), nullable=True),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("work_authorized", sa.Boolean(), nullable=True),
        sa.Column("work_auth_evidence", sa.Text(), nullable=True),
        sa.Column("stage", sa.Text(), server_default="signed_up", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "stage IN ('signed_up', 'resume_in', 'interview_started', 'interview_done', 'reviewed', 'recruiter_call', 'sent_to_manager')",
            name=op.f("ck_candidates_stage_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["invite_id"],
            ["invites.id"],
            name=op.f("fk_candidates_invite_id_invites"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["recruiters.id"],
            name=op.f("fk_candidates_owner_id_recruiters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidates")),
    )
    op.create_index(op.f("ix_candidates_email"), "candidates", ["email"], unique=False)
    op.create_index(op.f("ix_candidates_invite_id"), "candidates", ["invite_id"], unique=False)
    op.create_index(op.f("ix_candidates_owner_id"), "candidates", ["owner_id"], unique=False)
    op.create_table(
        "consents",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.UUID(), nullable=False),
        sa.Column("wording_version", sa.Text(), nullable=False),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_consents_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consents")),
    )
    op.create_index(op.f("ix_consents_candidate_id"), "consents", ["candidate_id"], unique=False)
    op.create_table(
        "interviews",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.UUID(), nullable=False),
        sa.Column("mode", sa.Text(), server_default="text", nullable=False),
        sa.Column("status", sa.Text(), server_default="in_progress", nullable=False),
        sa.Column("scoring_status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("audio_key", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("voice_seconds", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "cost_usd", sa.Numeric(precision=10, scale=4), server_default="0", nullable=False
        ),
        sa.CheckConstraint("mode IN ('voice', 'text')", name=op.f("ck_interviews_mode_valid")),
        sa.CheckConstraint(
            "scoring_status IN ('pending', 'running', 'done', 'failed')",
            name=op.f("ck_interviews_scoring_status_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('in_progress', 'completed', 'abandoned')",
            name=op.f("ck_interviews_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_interviews_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interviews")),
    )
    op.create_index(
        op.f("ix_interviews_candidate_id"), "interviews", ["candidate_id"], unique=False
    )
    op.create_table(
        "notes",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("candidate_id", sa.UUID(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_notes_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["recruiters.id"],
            name=op.f("fk_notes_owner_id_recruiters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notes")),
    )
    op.create_index(op.f("ix_notes_candidate_id"), "notes", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_notes_owner_id"), "notes", ["owner_id"], unique=False)
    op.create_table(
        "resumes",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.UUID(), nullable=False),
        sa.Column("s3_key", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_resumes_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resumes")),
    )
    op.create_index(op.f("ix_resumes_candidate_id"), "resumes", ["candidate_id"], unique=False)
    op.create_table(
        "sessions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("recruiter_id", sa.UUID(), nullable=True),
        sa.Column("candidate_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "num_nonnulls(recruiter_id, candidate_id) = 1",
            name=op.f("ck_sessions_exactly_one_subject"),
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_sessions_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["recruiter_id"],
            ["recruiters.id"],
            name=op.f("fk_sessions_recruiter_id_recruiters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
    )
    op.create_index(op.f("ix_sessions_candidate_id"), "sessions", ["candidate_id"], unique=False)
    op.create_index(op.f("ix_sessions_recruiter_id"), "sessions", ["recruiter_id"], unique=False)
    op.create_table(
        "stage_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("candidate_id", sa.UUID(), nullable=False),
        sa.Column("from_stage", sa.Text(), nullable=True),
        sa.Column("to_stage", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "from_stage IS NULL OR from_stage IN ('signed_up', 'resume_in', 'interview_started', 'interview_done', 'reviewed', 'recruiter_call', 'sent_to_manager')",
            name=op.f("ck_stage_events_from_stage_valid"),
        ),
        sa.CheckConstraint(
            "to_stage IN ('signed_up', 'resume_in', 'interview_started', 'interview_done', 'reviewed', 'recruiter_call', 'sent_to_manager')",
            name=op.f("ck_stage_events_to_stage_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_stage_events_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["recruiters.id"],
            name=op.f("fk_stage_events_owner_id_recruiters"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stage_events")),
    )
    op.create_index(
        op.f("ix_stage_events_candidate_id"), "stage_events", ["candidate_id"], unique=False
    )
    op.create_index(op.f("ix_stage_events_owner_id"), "stage_events", ["owner_id"], unique=False)
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("interview_id", sa.UUID(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("stop_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interviews.id"],
            name=op.f("fk_llm_calls_interview_id_interviews"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_calls")),
    )
    op.create_index(op.f("ix_llm_calls_interview_id"), "llm_calls", ["interview_id"], unique=False)
    op.create_table(
        "matches",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("interview_id", sa.UUID(), nullable=False),
        sa.Column("role_id", sa.UUID(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "verify_on_call",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("pay_fit", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("location_fit", sa.Boolean(), nullable=True),
        sa.Column("needs_review", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "pay_fit IN ('within', 'above', 'below', 'unknown')",
            name=op.f("ck_matches_pay_fit_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interviews.id"],
            name=op.f("fk_matches_interview_id_interviews"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_matches_role_id_roles"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_matches")),
        sa.UniqueConstraint("interview_id", "role_id", name="uq_matches_interview_id_role_id"),
    )
    op.create_index(op.f("ix_matches_role_id"), "matches", ["role_id"], unique=False)
    op.create_table(
        "trend_points",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("interview_id", sa.UUID(), nullable=False),
        sa.Column("role_id", sa.UUID(), nullable=False),
        sa.Column("turn_n", sa.Integer(), nullable=False),
        sa.Column("score", sa.Numeric(precision=6, scale=5), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interviews.id"],
            name=op.f("fk_trend_points_interview_id_interviews"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name=op.f("fk_trend_points_role_id_roles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trend_points")),
    )
    op.create_index(
        op.f("ix_trend_points_interview_id"), "trend_points", ["interview_id"], unique=False
    )
    op.create_index(op.f("ix_trend_points_role_id"), "trend_points", ["role_id"], unique=False)
    op.create_table(
        "turns",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("interview_id", sa.UUID(), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("phase", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "phase IN ('opening', 'narrowing', 'depth', 'close', 'done')",
            name=op.f("ck_turns_phase_valid"),
        ),
        sa.CheckConstraint(
            "speaker IN ('interviewer', 'candidate')", name=op.f("ck_turns_speaker_valid")
        ),
        sa.ForeignKeyConstraint(
            ["interview_id"],
            ["interviews.id"],
            name=op.f("fk_turns_interview_id_interviews"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_turns")),
        sa.UniqueConstraint("interview_id", "n", name="uq_turns_interview_id_n"),
    )
    op.create_table(
        "candidate_chunks",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("candidate_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("resume_id", sa.UUID(), nullable=True),
        sa.Column("turn_id", sa.UUID(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=False),
        sa.CheckConstraint(
            "(source = 'resume' AND resume_id IS NOT NULL AND turn_id IS NULL) OR (source = 'turn' AND turn_id IS NOT NULL AND resume_id IS NULL)",
            name=op.f("ck_candidate_chunks_source_ref_matches"),
        ),
        sa.CheckConstraint(
            "source IN ('resume', 'turn')", name=op.f("ck_candidate_chunks_source_valid")
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name=op.f("fk_candidate_chunks_candidate_id_candidates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            name=op.f("fk_candidate_chunks_resume_id_resumes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["turn_id"],
            ["turns.id"],
            name=op.f("fk_candidate_chunks_turn_id_turns"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_chunks")),
    )
    op.create_index(
        op.f("ix_candidate_chunks_candidate_id"), "candidate_chunks", ["candidate_id"], unique=False
    )
    op.create_index(
        op.f("ix_candidate_chunks_resume_id"), "candidate_chunks", ["resume_id"], unique=False
    )
    op.create_index(
        op.f("ix_candidate_chunks_turn_id"), "candidate_chunks", ["turn_id"], unique=False
    )
    op.create_table(
        "match_evidence",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("match_id", sa.UUID(), nullable=False),
        sa.Column("requirement_id", sa.UUID(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("turn_n", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "source IS NULL OR source IN ('resume', 'transcript')",
            name=op.f("ck_match_evidence_source_valid"),
        ),
        sa.CheckConstraint(
            "verdict = 'unknown' OR (quote IS NOT NULL AND source IS NOT NULL)",
            name=op.f("ck_match_evidence_claim_has_quote"),
        ),
        sa.CheckConstraint(
            "verdict IN ('met', 'unknown', 'contradicted')",
            name=op.f("ck_match_evidence_verdict_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["matches.id"],
            name=op.f("fk_match_evidence_match_id_matches"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["role_requirements.id"],
            name=op.f("fk_match_evidence_requirement_id_role_requirements"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_match_evidence")),
    )
    op.create_index(
        op.f("ix_match_evidence_match_id"), "match_evidence", ["match_id"], unique=False
    )
    op.create_index(
        op.f("ix_match_evidence_requirement_id"), "match_evidence", ["requirement_id"], unique=False
    )

    # turns is append-only. UPDATE always raises. DELETE raises unless the transaction ran
    # SET LOCAL app.allow_turn_delete = 'on' (used by candidate deletion requests).
    # current_setting(..., true) returns NULL instead of erroring when the setting is unset.
    op.execute(
        """
        CREATE FUNCTION turns_guard() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION 'turns is append-only: UPDATE is not allowed';
            END IF;
            IF TG_OP = 'DELETE'
               AND COALESCE(current_setting('app.allow_turn_delete', true), '') <> 'on' THEN
                RAISE EXCEPTION 'turns is append-only: DELETE is not allowed';
            END IF;
            RETURN OLD;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER turns_guard BEFORE UPDATE OR DELETE ON turns "
        "FOR EACH ROW EXECUTE FUNCTION turns_guard()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS turns_guard ON turns")
    op.execute("DROP FUNCTION IF EXISTS turns_guard()")
    op.drop_index(op.f("ix_match_evidence_requirement_id"), table_name="match_evidence")
    op.drop_index(op.f("ix_match_evidence_match_id"), table_name="match_evidence")
    op.drop_table("match_evidence")
    op.drop_index(op.f("ix_candidate_chunks_turn_id"), table_name="candidate_chunks")
    op.drop_index(op.f("ix_candidate_chunks_resume_id"), table_name="candidate_chunks")
    op.drop_index(op.f("ix_candidate_chunks_candidate_id"), table_name="candidate_chunks")
    op.drop_table("candidate_chunks")
    op.drop_table("turns")
    op.drop_index(op.f("ix_trend_points_role_id"), table_name="trend_points")
    op.drop_index(op.f("ix_trend_points_interview_id"), table_name="trend_points")
    op.drop_table("trend_points")
    op.drop_index(op.f("ix_matches_role_id"), table_name="matches")
    op.drop_table("matches")
    op.drop_index(op.f("ix_llm_calls_interview_id"), table_name="llm_calls")
    op.drop_table("llm_calls")
    op.drop_index(op.f("ix_stage_events_owner_id"), table_name="stage_events")
    op.drop_index(op.f("ix_stage_events_candidate_id"), table_name="stage_events")
    op.drop_table("stage_events")
    op.drop_index(op.f("ix_sessions_recruiter_id"), table_name="sessions")
    op.drop_index(op.f("ix_sessions_candidate_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_index(op.f("ix_resumes_candidate_id"), table_name="resumes")
    op.drop_table("resumes")
    op.drop_index(op.f("ix_notes_owner_id"), table_name="notes")
    op.drop_index(op.f("ix_notes_candidate_id"), table_name="notes")
    op.drop_table("notes")
    op.drop_index(op.f("ix_interviews_candidate_id"), table_name="interviews")
    op.drop_table("interviews")
    op.drop_index(op.f("ix_consents_candidate_id"), table_name="consents")
    op.drop_table("consents")
    op.drop_index(op.f("ix_candidates_owner_id"), table_name="candidates")
    op.drop_index(op.f("ix_candidates_invite_id"), table_name="candidates")
    op.drop_index(op.f("ix_candidates_email"), table_name="candidates")
    op.drop_table("candidates")
    op.drop_index(op.f("ix_role_requirements_role_id"), table_name="role_requirements")
    op.drop_table("role_requirements")
    op.drop_index(op.f("ix_invites_role_id"), table_name="invites")
    op.drop_index(op.f("ix_invites_owner_id"), table_name="invites")
    op.drop_table("invites")
    op.drop_index(op.f("ix_roles_owner_id"), table_name="roles")
    op.drop_table("roles")
    op.drop_table("recruiters")
