from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, computed_field

from ip_hub.domain.enforcement import takedown_basis
from ip_hub.domain.enums import (
    AlertSeverity,
    CaseStage,
    CompensationMethod,
    FeedSource,
    FeeReduction,
    Forum,
    MarkForm,
    OfficeActionKind,
    PartyKind,
    PatentKind,
    Remedy,
    RoyaltyKind,
    TakedownStatus,
    TrademarkStatus,
    UserRole,
)

Text = Field(min_length=1, max_length=500)


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=200)
    role: UserRole


class UserOut(Orm):
    id: UUID
    org_id: UUID
    email: str
    role: UserRole
    is_active: bool


class NiceClassIn(BaseModel):
    number: int = Field(ge=1, le=45)
    items: int = Field(default=1, ge=1, le=1000)


class FeeLineOut(BaseModel):
    code: str
    title: str
    amount: int


class FeeQuoteOut(BaseModel):
    lines: list[FeeLineOut]
    total: int
    basis: list[str]


class TermOut(BaseModel):
    trigger: date
    nominal_end: date
    ends_on: date
    shifted: bool
    provisional: bool
    basis: list[str]


class PartyCreate(BaseModel):
    name: str = Text
    kind: PartyKind
    commercial: bool = True
    inn: str | None = Field(default=None, pattern=r"^\d{10}(\d{2})?$")
    ogrn: str | None = Field(default=None, pattern=r"^\d{13}(\d{2})?$")


class PartyOut(Orm):
    id: UUID
    name: str
    kind: PartyKind
    commercial: bool
    inn: str | None
    ogrn: str | None


class TrademarkCreate(BaseModel):
    owner_id: UUID
    designation: str = Text
    form: MarkForm = MarkForm.WORD
    classes: list[NiceClassIn] = Field(min_length=1, max_length=45)
    filing_date: date
    application_number: str | None = Field(default=None, max_length=32)
    collective: bool = False


class TrademarkOut(Orm):
    id: UUID
    owner_id: UUID
    designation: str
    form: MarkForm
    status: TrademarkStatus
    collective: bool
    classes: list[NiceClassIn]
    application_number: str | None
    filing_date: date
    registration_number: str | None
    registration_date: date | None
    publication_date: date | None
    expiry_date: date | None
    renewals: int
    last_use_date: date | None


class RegisterTrademark(BaseModel):
    registration_number: str = Field(min_length=1, max_length=32)
    registration_date: date
    publication_date: date | None = None


class StatusChange(BaseModel):
    status: TrademarkStatus
    reason: str = Text


class RenewalRequest(BaseModel):
    filed_on: date
    paper: bool = False


class RenewalOut(BaseModel):
    trademark: TrademarkOut
    phase: str
    fee: FeeQuoteOut


class OfficeActionCreate(BaseModel):
    kind: OfficeActionKind
    sent_on: date
    copies_requested_on: date | None = None
    copies_sent_on: date | None = None
    extension_months: int = Field(default=0, ge=0, le=6)


class OfficeActionOut(Orm):
    id: UUID
    kind: OfficeActionKind
    sent_on: date
    copies_requested_on: date | None
    copies_sent_on: date | None
    extension_months: int
    response_due: date
    responded_on: date | None


class OfficeActionAnswer(BaseModel):
    responded_on: date


class UseEvidenceCreate(BaseModel):
    used_on: date
    nice_class: int = Field(ge=1, le=45)
    description: str = Field(min_length=1, max_length=4000)


class UseEvidenceOut(Orm):
    id: UUID
    used_on: date
    nice_class: int
    description: str


class NonUseRiskOut(BaseModel):
    proposal_allowed_from: date
    vulnerable_from: date
    vulnerable_now: bool
    days_until_vulnerable: int
    classes_without_recent_use: list[int]
    basis: list[str]


class NonUseProposalIn(BaseModel):
    sent_on: date
    sender: str = Text


class NonUseProposalOut(BaseModel):
    reply_until: TermOut
    lawsuit_until: TermOut
    next_proposal_from: date
    deadline_id: UUID


class TimelineEvent(BaseModel):
    on: date
    event: str
    basis: list[str]


class PatentCreate(BaseModel):
    owner_id: UUID
    title: str = Field(min_length=1, max_length=1000)
    kind: PatentKind
    filing_date: date
    application_number: str | None = Field(default=None, max_length=32)
    patent_number: str | None = Field(default=None, max_length=32)
    grant_date: date | None = None
    paid_through_year: int = Field(default=5, ge=5, le=25)
    design_renewals: int = Field(default=0, ge=0, le=4)
    extension_months: int = Field(default=0, ge=0, le=60)
    open_license_published_on: date | None = None


class PatentOut(Orm):
    id: UUID
    owner_id: UUID
    title: str
    kind: PatentKind
    application_number: str | None
    patent_number: str | None
    filing_date: date
    grant_date: date | None
    paid_through_year: int
    design_renewals: int
    extension_months: int
    open_license_published_on: date | None


class PeriodOut(BaseModel):
    first_year: int
    last_year: int
    opens_on: date
    due: TermOut
    grace: TermOut
    fee: FeeQuoteOut
    grace_fee: FeeQuoteOut
    paid: bool


class PatentStateOut(BaseModel):
    status: str
    expires_on: date
    next_period: PeriodOut | None
    restoration_until: TermOut | None
    basis: list[str]


class ScheduleOut(BaseModel):
    state: PatentStateOut
    periods: list[PeriodOut]


class PaymentCreate(BaseModel):
    first_year: int = Field(ge=6, le=21)
    paid_on: date
    restoration: bool = False


class PaymentOut(Orm):
    id: UUID
    first_year: int
    last_year: int
    amount: int
    paid_on: date
    grace: bool
    restoration: bool


class PaymentResultOut(BaseModel):
    payment: PaymentOut
    fee: FeeQuoteOut
    state: PatentStateOut


class LicenseCreate(BaseModel):
    licensor_id: UUID
    licensee_id: UUID
    trademark_ids: list[UUID] = Field(default_factory=list, max_length=50)
    patent_ids: list[UUID] = Field(default_factory=list, max_length=50)
    concluded_on: date
    written: bool = True
    exclusive: bool = False
    territory: str | None = Field(default=None, max_length=500)
    worldwide: bool = False
    ends_on: date | None = None
    royalty: RoyaltyKind = RoyaltyKind.FIXED
    royalty_terms_specified: bool = True
    methods_of_use: list[str] = Field(default_factory=list, max_length=30)
    licensed_classes: list[int] = Field(default_factory=list, max_length=45)
    quality_control: bool = False


class FindingOut(BaseModel):
    severity: str
    code: str
    message: str
    basis: str


class LicenseReviewOut(BaseModel):
    concluded: bool
    findings: list[FindingOut]
    effective_territory: str
    effective_end: date
    registration_fee: FeeQuoteOut


class LicenseOut(Orm):
    id: UUID
    licensor_id: UUID
    licensee_id: UUID
    status: str
    terms: dict[str, Any]
    findings: list[FindingOut]
    effective_end: date
    registration_number: str | None
    registered_on: date | None


class LicenseCreated(BaseModel):
    license: LicenseOut
    review: LicenseReviewOut


class LicenseRegister(BaseModel):
    registration_number: str = Field(min_length=1, max_length=64)
    registered_on: date


class Reason(BaseModel):
    reason: str = Text


class DeadlineOut(Orm):
    id: UUID
    kind: str
    subject_type: str
    subject_id: UUID
    title: str
    nominal_due: date
    due_on: date
    basis: list[str]
    status: str
    completed_on: date | None


class DeadlineClose(BaseModel):
    waive: bool = False
    note: str | None = Field(default=None, max_length=2000)


class FeedItemIn(BaseModel):
    source: FeedSource
    reference: str = Field(min_length=1, max_length=200)
    designation: str = Text
    classes: list[int] = Field(default_factory=list, max_length=45)
    applicant: str | None = Field(default=None, max_length=500)
    published_on: date


class FeedImport(BaseModel):
    items: list[FeedItemIn] = Field(min_length=1, max_length=1000)
    run_matching: bool = True


class WatchRunOut(BaseModel):
    imported: int
    skipped: int
    processed: int
    alerts: int


class AlertOut(BaseModel):
    id: UUID
    trademark_id: UUID
    severity: AlertSeverity
    status: str
    score: dict[str, Any]
    note: str | None
    case_id: UUID | None
    entry: FeedItemIn


class AlertDismiss(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


class CaseCreate(BaseModel):
    trademark_id: UUID
    infringer_name: str = Text
    infringer_kind: PartyKind
    forum: Forum
    remedies: list[Remedy] = Field(min_length=1)


class CaseOut(Orm):
    id: UUID
    trademark_id: UUID
    infringer_name: str
    infringer_kind: PartyKind
    forum: Forum
    remedies: list[Remedy]
    stage: CaseStage
    claim_sent_on: date | None
    claim_answer_days: int | None
    claim_refused: bool
    compensation_claimed: Decimal | None


class ClaimSend(BaseModel):
    sent_on: date
    contract_days: int | None = Field(default=None, ge=1, le=365)


class ClaimRequirementOut(BaseModel):
    required: bool
    answer_term: TermOut | None
    earliest_suit: date | None
    basis: list[str]


class CaseWithRequirement(BaseModel):
    case: CaseOut
    requirement: ClaimRequirementOut


class ClaimRefusal(BaseModel):
    received_on: date


class StageChange(BaseModel):
    stage: CaseStage
    compensation_claimed: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)


class EvidenceOut(Orm):
    id: UUID
    filename: str
    content_type: str
    sha256: str
    size: int
    description: str | None
    captured_on: date
    created_at: datetime


class TakedownCreate(BaseModel):
    platform: str = Text
    url: HttpUrl
    sent_on: date


class TakedownResolve(BaseModel):
    status: TakedownStatus
    resolved_on: date


class TakedownOut(Orm):
    id: UUID
    platform: str
    url: str
    status: TakedownStatus
    sent_on: date
    resolved_on: date | None

    @computed_field
    @property
    def basis(self) -> list[str]:
        return takedown_basis(self.sent_on)


class AuditOut(Orm):
    id: int
    actor_id: UUID | None
    event_type: str
    entity_id: UUID | None
    payload: dict[str, Any]
    created_at: datetime


class TrademarkFeeRequest(BaseModel):
    classes: list[NiceClassIn] = Field(min_length=1, max_length=45)
    collective: bool = False
    paper: bool = False
    additional_term: bool = False


class TrademarkFeeOut(BaseModel):
    filing: FeeQuoteOut
    registration: FeeQuoteOut
    total: int


class RenewalCalcRequest(BaseModel):
    expiry: date
    filed_on: date
    classes: list[NiceClassIn] = Field(min_length=1, max_length=45)
    collective: bool = False
    paper: bool = False


class RenewalCalcOut(BaseModel):
    opens_on: date
    regular: TermOut
    grace: TermOut
    phase: str
    renewed_expiry: date | None
    fee: FeeQuoteOut | None


class PatentFeeRequest(BaseModel):
    kind: PatentKind
    claims: int = Field(default=1, ge=1, le=1000)
    independent_claims: int = Field(default=1, ge=1, le=100)
    designs: int = Field(default=1, ge=1, le=100)
    reduction: FeeReduction = FeeReduction.NONE
    paper: bool = False


class PatentFeeOut(BaseModel):
    filing: FeeQuoteOut
    grant: FeeQuoteOut
    total: int


class MaintenanceCalcRequest(BaseModel):
    kind: PatentKind
    filing_date: date
    paid_through_year: int = Field(default=5, ge=5, le=25)
    design_renewals: int = Field(default=0, ge=0, le=4)
    extension_months: int = Field(default=0, ge=0, le=60)
    open_license_published_on: date | None = None
    on: date | None = None


class CompensationRequest(BaseModel):
    method: CompensationMethod
    infringement_on: date
    base_value: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=2)
    objects_in_one_item: int = Field(default=1, ge=1, le=100)
    good_faith_entrepreneur: bool = False
    objects: int = Field(default=1, ge=1, le=100)
    methods_of_use: int = Field(default=1, ge=1, le=20)


class CompensationOut(BaseModel):
    method: CompensationMethod
    minimum: Decimal
    maximum: Decimal
    minimum_exclusive: bool
    infringements: int
    basis: list[str]
    warnings: list[str]


class ClaimCheckRequest(BaseModel):
    holder: PartyKind
    infringer: PartyKind
    forum: Forum
    remedies: list[Remedy] = Field(min_length=1)
    claim_sent_on: date | None = None
    contract_days: int | None = Field(default=None, ge=1, le=365)


class OfficeActionCalc(BaseModel):
    kind: OfficeActionKind
    sent_on: date
    copies_requested_on: date | None = None
    copies_sent_on: date | None = None
    extension_months: int = Field(default=0, ge=0, le=6)


class OfficeActionCalcOut(BaseModel):
    response: TermOut
    max_extension_months: int
    extension_fee: FeeQuoteOut | None


class NonUseCalc(BaseModel):
    registration_date: date
    last_use: date | None = None
    on: date


class SimilarityRequest(BaseModel):
    mark: str = Text
    candidate: str = Text
    mark_classes: list[int] = Field(default_factory=list, max_length=45)
    candidate_classes: list[int] = Field(default_factory=list, max_length=45)


class SimilarityOut(BaseModel):
    textual: float
    phonetic: float
    classes: float
    score: float
    severity: AlertSeverity
    notice: str


class CalendarOut(BaseModel):
    year: int
    non_working_days: list[date]
    provisional: bool
    basis: list[str]


class ForecastOut(BaseModel):
    due_on: date
    subject: str
    action: str
    amount: int
    codes: list[str]
