from datetime import datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class FonioCallContext(BaseModel):
    """The context object we send with the outbound call and Fonio echoes back.

    We seed it with our own `recovery_call_id` when placing the call; Fonio echoes
    it back on the result webhook, which is how we find the exact row to update.
    The appointment / customer ids are kept as a correlation fallback.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    recovery_call_id: int | None = Field(
        default=None,
        validation_alias=AliasChoices("recovery_call_id", "recoveryCallId"),
    )
    appointment_id: int | None = None
    customer_id: int | None = None
    offered_appointment_id: int | None = None
    phone_number: str | None = None


class FonioExtractionData(BaseModel):
    """Structured outcome the agent extracts after the call (`extractionData`).

    `result` is the call outcome string ("accepted" / "denied" / ...); the free
    text learnings double as a summary when no separate one is provided.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    result: str | None = None
    agent_learnings: str | None = Field(
        default=None,
        validation_alias=AliasChoices("agent_learnings", "AgentLearnings"),
    )


class FonioCallResult(BaseModel):
    """Inbound Fonio webhook payload describing a finished call.

    Fonio's field names are not strictly documented, so we accept the common
    variants via aliases and tolerate unknown extra fields.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    call_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("call_id", "callId", "id"),
    )
    # Raw status string from Fonio, e.g. "completed", "no-answer", "voicemail".
    status: str | None = Field(
        default=None,
        validation_alias=AliasChoices("status", "result", "callStatus", "outcome"),
    )
    direction: str | None = Field(
        default=None,
        validation_alias=AliasChoices("direction", "callDirection"),
    )
    # Fonio sends the human-readable transcript as `formatted(Plain)Transcript`
    # strings and the raw turns under `transcript` (a list). Prefer the strings;
    # fall back to a plain `transcript` string (used by some callers / tests).
    transcript: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "formattedPlainTranscript",
            "formattedTranscript",
            "transcript",
            "transcription",
        ),
    )
    # Free-text recap of the conversation, stored and shown separately from the
    # full transcript.
    summary: str | None = Field(
        default=None,
        validation_alias=AliasChoices("summary", "call_summary", "callSummary"),
    )
    started_at: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "started_at", "startedAt", "start_time", "startTime", "startTimestamp"
        ),
    )
    ended_at: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "ended_at", "endedAt", "end_time", "endTime", "endTimestamp"
        ),
    )
    # Did the patient take the earlier slot? Set by the agent if it sends a
    # structured outcome; otherwise we fall back to the status string.
    accepted: bool | None = Field(
        default=None,
        validation_alias=AliasChoices("accepted", "appointmentAccepted", "didAccept"),
    )

    # The patient's phone number — this is how Fonio identifies the call, and our
    # primary key for correlating the result back to a customer + appointment.
    phone_number: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "phone_number",
            "phoneNumber",
            "toNumber",
            "to_number",
            "to",
            "customerNumber",
        ),
    )

    # Structured post-call outcome ({"result": ..., "AgentLearnings": ...}).
    extraction_data: FonioExtractionData = Field(
        default_factory=FonioExtractionData,
        validation_alias=AliasChoices("extraction_data", "extractionData"),
    )

    # Correlation ids may arrive nested in context or flattened at the top level.
    context: FonioCallContext = Field(default_factory=FonioCallContext)
    appointment_id: int | None = None
    customer_id: int | None = None

    def resolved_appointment_id(self) -> int | None:
        return self.appointment_id or self.context.appointment_id

    def resolved_customer_id(self) -> int | None:
        return self.customer_id or self.context.customer_id

    def resolved_phone_number(self) -> str | None:
        return self.phone_number or self.context.phone_number

    def resolved_status(self) -> str | None:
        """Outcome string, preferring the structured extraction result."""
        return self.extraction_data.result or self.status

    def resolved_summary(self) -> str | None:
        """Recap text, falling back to the agent's extracted learnings."""
        return self.summary or self.extraction_data.agent_learnings


class OutboundCallRequest(BaseModel):
    """Trigger an outbound recovery call.

    `appointment_id` is the patient's current (later) appointment we're trying to
    recover; `offered_appointment_id` is the freed earlier slot we want to offer.
    Set `dry_run=True` to assemble and return the Fonio payload without placing a
    real call — handy for testing without spending minutes.
    """

    appointment_id: int
    offered_appointment_id: int
    to_number: str | None = None
    dry_run: bool = False

