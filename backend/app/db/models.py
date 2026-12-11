"""Platform metadata models. Every organization-owned table carries organization_id."""
from datetime import datetime
import enum
import uuid

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin, utcnow


class Role(str, enum.Enum):
    admin = "admin"
    manager = "manager"


class ConnectorType(str, enum.Enum):
    postgres = "postgres"
    mongodb = "mongodb"
    rest_api = "rest_api"


class ConnectorStatus(str, enum.Enum):
    not_configured = "not_configured"
    untested = "untested"
    connected = "connected"
    failed = "failed"


class Organization(IdMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    workspace_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    users: Mapped[list["User"]] = relationship(back_populates="organization")


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="uq_users_email"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[Role] = mapped_column(Enum(Role, name="user_role", native_enum=False, length=20), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Brute-force protection: consecutive failed sign-ins and the time the lock lifts.
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="users")


class ConnectorConfig(IdMixin, TimestampMixin, Base):
    __tablename__ = "connector_configs"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_connector_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[ConnectorType] = mapped_column(
        Enum(ConnectorType, name="connector_type", native_enum=False, length=20), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Non-secret settings only (host, database, base URL...). Secrets live in encrypted_secret.
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    encrypted_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ConnectorStatus] = mapped_column(
        Enum(ConnectorStatus, name="connector_status", native_enum=False, length=20),
        nullable=False,
        default=ConnectorStatus.not_configured,
    )
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(IdMixin, Base):
    """Append-only. There is no update or delete path in the application."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_org_created", "organization_id", "created_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_label: Mapped[str] = mapped_column(String(320), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="success")
    run_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# v0.2: schema registry, source records, ontology and semantic mappings
# ---------------------------------------------------------------------------


class ValidationStatus(str, enum.Enum):
    valid = "valid"
    invalid = "invalid"


class NormalizationStatus(str, enum.Enum):
    normalized = "normalized"    # every mapped property converted, required properties present
    incomplete = "incomplete"    # mapped, but a required property is missing or could not be converted
    unmapped = "unmapped"        # no approved mappings for this dataset yet
    skipped = "skipped"          # record failed schema validation, so it is not normalized


class MappingStatus(str, enum.Enum):
    suggested = "suggested"
    approved = "approved"
    rejected = "rejected"


class SourceSchema(IdMixin, Base):
    """One version of a dataset's schema (a table, collection or API endpoint)."""

    __tablename__ = "source_schemas"
    __table_args__ = (
        UniqueConstraint("connector_id", "dataset", "version", name="uq_schema_dataset_version"),
        Index("ix_schema_org_connector", "organization_id", "connector_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    connector_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("connector_configs.id", ondelete="CASCADE"), nullable=False
    )
    dataset: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # table | collection | endpoint
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    key_fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    json_schema: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    origin: Mapped[str] = mapped_column(String(20), nullable=False, default="discovered")  # discovered | edited
    created_by: Mapped[str] = mapped_column(String(320), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SourceRecord(IdMixin, Base):
    """A record pulled from a source. The original payload is kept unchanged for traceability."""

    __tablename__ = "source_records"
    __table_args__ = (
        UniqueConstraint("connector_id", "dataset", "source_key", name="uq_record_source_key"),
        Index("ix_record_org_dataset", "organization_id", "connector_id", "dataset"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    connector_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("connector_configs.id", ondelete="CASCADE"), nullable=False
    )
    schema_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("source_schemas.id", ondelete="CASCADE"), nullable=False
    )
    dataset: Mapped[str] = mapped_column(String(200), nullable=False)
    source_key: Mapped[str] = mapped_column(String(300), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    validation_status: Mapped[ValidationStatus] = mapped_column(
        Enum(ValidationStatus, name="validation_status", native_enum=False, length=20), nullable=False
    )
    validation_errors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    normalization_status: Mapped[NormalizationStatus] = mapped_column(
        Enum(NormalizationStatus, name="normalization_status", native_enum=False, length=20),
        nullable=False, default=NormalizationStatus.unmapped,
    )
    normalized: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    normalization_issues: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OntologyConcept(IdMixin, TimestampMixin, Base):
    __tablename__ = "ontology_concepts"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_concept_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    aliases: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # [{"name": "customer_id", "type": "identifier", "description": "", "required": true, "is_key": true}]
    properties: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    position_x: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    position_y: Mapped[float] = mapped_column(Float, nullable=False, default=0)


class OntologyRelationship(IdMixin, TimestampMixin, Base):
    __tablename__ = "ontology_relationships"
    __table_args__ = (
        UniqueConstraint("organization_id", "source_concept_id", "target_concept_id", "name", name="uq_relationship"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_concept_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ontology_concepts.id", ondelete="CASCADE"), nullable=False
    )
    target_concept_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ontology_concepts.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    cardinality: Mapped[str] = mapped_column(String(20), nullable=False, default="one_to_many")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # How the two concepts join: source.<source_property> = target.<target_property>
    source_property: Mapped[str | None] = mapped_column(String(120), nullable=True)
    target_property: Mapped[str | None] = mapped_column(String(120), nullable=True)


class SemanticMapping(IdMixin, TimestampMixin, Base):
    """Maps one source field to one ontology concept property. Only approved mappings are used."""

    __tablename__ = "semantic_mappings"
    __table_args__ = (
        UniqueConstraint("connector_id", "dataset", "source_field", name="uq_mapping_source_field"),
        Index("ix_mapping_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    connector_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("connector_configs.id", ondelete="CASCADE"), nullable=False
    )
    dataset: Mapped[str] = mapped_column(String(200), nullable=False)
    source_field: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    concept_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ontology_concepts.id", ondelete="CASCADE"), nullable=False
    )
    property_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[MappingStatus] = mapped_column(
        Enum(MappingStatus, name="mapping_status", native_enum=False, length=20),
        nullable=False, default=MappingStatus.suggested,
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    suggested_by: Mapped[str] = mapped_column(String(320), nullable=False, default="system")
    reviewed_by: Mapped[str | None] = mapped_column(String(320), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)


# ---------------------------------------------------------------------------
# v0.3: AI agent runs, MCP tool invocations, conversations and workflows
# ---------------------------------------------------------------------------


class RunStatus(str, enum.Enum):
    running = "running"
    succeeded = "succeeded"   # every source needed answered and the answer is grounded
    partial = "partial"       # answered, but a source failed or records had to be excluded
    failed = "failed"         # the agent could not produce an answer


class Conversation(IdMixin, TimestampMixin, Base):
    """A chat thread. Each question in it is one AgentRun."""

    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversation_org_user", "organization_id", "user_id", "updated_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)


class Workflow(IdMixin, TimestampMixin, Base):
    """A reusable, parameterised question the agent answers the same way every time."""

    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("organization_id", "key", name="uq_workflow_org_key"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    intent: Mapped[str] = mapped_column(String(80), nullable=False)
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AgentRun(IdMixin, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_run_org_started", "organization_id", "started_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_label: Mapped[str] = mapped_column(String(320), nullable=False)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("workflows.id", ondelete="SET NULL"), nullable=True, index=True
    )
    trigger: Mapped[str] = mapped_column(String(20), nullable=False, default="chat")  # chat | workflow
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, name="run_status", native_enum=False, length=20), nullable=False, default=RunStatus.running
    )
    intent: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    steps: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_source: Mapped[str | None] = mapped_column(String(20), nullable=True)  # llm | template
    result: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sources: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_provider: Mapped[str] = mapped_column(String(40), nullable=False)
    llm_model: Mapped[str] = mapped_column(String(80), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ToolInvocation(IdMixin, Base):
    """One MCP tool call, from the agent or from an external MCP client. Append-only."""

    __tablename__ = "tool_invocations"
    __table_args__ = (Index("ix_tool_invocation_org_created", "organization_id", "created_at"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_label: Mapped[str] = mapped_column(String(320), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="agent")  # agent | mcp_http
    tool_name: Mapped[str] = mapped_column(String(80), nullable=False)
    arguments: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # success | error | denied
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sources: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuthSession(IdMixin, Base):
    """One signed-in browser or client. Access tokens name it (sid); revoking it cuts them off.

    The refresh token is stored only as a SHA-256 hash and rotates on every use. Presenting
    an old refresh token again revokes the session (token theft detection).
    """
    __tablename__ = "auth_sessions"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    refresh_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    previous_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    user_agent: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)


class ToolPolicy(IdMixin, TimestampMixin, Base):
    """Whether a role may call an MCP tool in an organization. No row = the tool's default."""
    __tablename__ = "tool_policies"
    __table_args__ = (UniqueConstraint("organization_id", "tool_name", "role", name="uq_tool_policy"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tool_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[Role] = mapped_column(Enum(Role, name="tool_policy_role", native_enum=False, length=20), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
