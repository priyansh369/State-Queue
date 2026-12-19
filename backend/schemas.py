from datetime import date, datetime, time
from typing import Literal, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class UserBase(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr

    @field_validator("name")
    @classmethod
    def sanitize_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Name is required")
        return cleaned


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=72)
    role: Literal["patient", "doctor", "receptionist", "admin"]

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        has_upper = any(ch.isupper() for ch in value)
        has_lower = any(ch.islower() for ch in value)
        has_digit = any(ch.isdigit() for ch in value)
        has_special = any(not ch.isalnum() for ch in value)
        if not (has_upper and has_lower and has_digit and has_special):
            raise ValueError(
                "Password must include uppercase, lowercase, number, and special character"
            )
        return value


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserOut(UserBase):
    id: int
    role: str
    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds until access_token expires
    user_id: int
    role: str
    name: str


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=3, max_length=200)


class ProfileOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    account_status: str = "active"
    is_available: bool
    created_at: datetime
    # Patient: visits booked. Doctor: patients seen. Others: actions in the audit log.
    activity_count: int
    activity_label: str
    active_sessions: int = 0


class ProfileUpdate(UserBase):
    # Required only when the email changes, so a borrowed session can't take over the account.
    current_password: Optional[str] = Field(default=None, max_length=72)


class RegistrationResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    account_status: str = "active"
    message: str = "Registration successful. You can log in now."


class EmailRequest(BaseModel):
    email: EmailStr


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        has_upper = any(ch.isupper() for ch in value)
        has_lower = any(ch.islower() for ch in value)
        has_digit = any(ch.isdigit() for ch in value)
        has_special = any(not ch.isalnum() for ch in value)
        if not (has_upper and has_lower and has_digit and has_special):
            raise ValueError(
                "Password must include uppercase, lowercase, number, and special character"
            )
        return value


def _check_password_strength(value: str) -> str:
    has_upper = any(ch.isupper() for ch in value)
    has_lower = any(ch.islower() for ch in value)
    has_digit = any(ch.isdigit() for ch in value)
    has_special = any(not ch.isalnum() for ch in value)
    if not (has_upper and has_lower and has_digit and has_special):
        raise ValueError(
            "Password must include uppercase, lowercase, number, and special character"
        )
    return value


class CodePasswordReset(BaseModel):
    """Reset with a one-time code issued by reception/admin (no email delivery)."""

    email: EmailStr
    code: str = Field(min_length=4, max_length=32)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return _check_password_strength(value)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return _check_password_strength(value)


class ResetCodeRequest(BaseModel):
    email: EmailStr


class ResetCodeOut(BaseModel):
    email: EmailStr
    name: str
    code: str
    expires_at: datetime


class PatientBase(BaseModel):
    name: str = Field(
        min_length=2,
        max_length=120,
        validation_alias=AliasChoices("name", "patient_name"),
    )
    age: int = Field(ge=0, le=130)
    gender: Literal["male", "female", "other"]
    contact_number: str = Field(
        min_length=10,
        max_length=16,
        validation_alias=AliasChoices("contact_number", "contact_no", "phone", "phone_number"),
    )
    symptoms: str = Field(min_length=2, max_length=800)
    priority: Literal["normal", "emergency"] = "normal"
    doctor_id: int = Field(gt=0)

    @field_validator("name", "symptoms")
    @classmethod
    def sanitize_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned

    @field_validator("contact_number")
    @classmethod
    def validate_contact_number(cls, value: str) -> str:
        cleaned = value.strip().replace(" ", "").replace("-", "")
        if cleaned.startswith("+"):
            digits = cleaned[1:]
        else:
            digits = cleaned
        if not digits.isdigit() or len(digits) < 10 or len(digits) > 15:
            raise ValueError("Contact number must be 10 to 15 digits")
        return cleaned


class PatientCreate(PatientBase):
    pass


class PatientOut(PatientBase):
    id: int
    status: str
    queue_number: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AppointmentBase(BaseModel):
    patient_id: int
    doctor_id: int
    appointment_date: datetime


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentOut(AppointmentBase):
    id: int
    status: str
    model_config = ConfigDict(from_attributes=True)


class QueuePatient(BaseModel):
    id: int
    name: str
    doctor_id: int
    priority: str
    priority_rank: int
    status: str
    queue_number: int
    symptoms: str
    estimated_wait_minutes: int
    estimated_time: str
    waiting_minutes: int = 0
    waiting_seconds: int = 0
    escalation_required: bool = False
    arrived: bool = False
    model_config = ConfigDict(from_attributes=True)


class DashboardStats(BaseModel):
    total_patients: int
    waiting: int
    emergency: int
    completed: int
    total_patients_today: int
    average_wait_minutes: int
    emergency_percentage: float
    completion_rate: float
    overdue_emergencies: int = 0


class ReceptionRegisterPatient(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    age: int = Field(ge=0, le=130)
    gender: Literal["male", "female", "other"]
    contact_number: str = Field(
        min_length=10,
        max_length=16,
        validation_alias=AliasChoices("contact_number", "contact_no", "phone", "phone_number"),
    )
    symptoms: str = Field(min_length=2, max_length=800)
    priority: Literal["normal", "emergency"] = "normal"
    doctor_id: int = Field(gt=0)

    @field_validator("name", "symptoms")
    @classmethod
    def sanitize_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned

    @field_validator("contact_number")
    @classmethod
    def validate_contact_number(cls, value: str) -> str:
        cleaned = value.strip().replace(" ", "").replace("-", "")
        if cleaned.startswith("+"):
            digits = cleaned[1:]
        else:
            digits = cleaned
        if not digits.isdigit() or len(digits) < 10 or len(digits) > 15:
            raise ValueError("Contact number must be 10 to 15 digits")
        return cleaned


class UpdatePriority(BaseModel):
    priority: Literal["normal", "emergency"]


class TransferPatient(BaseModel):
    doctor_id: int = Field(gt=0)


class DoctorOut(BaseModel):
    id: int
    name: str
    is_available: bool
    # Whether a booking can be made right now (working hours, leave, paused).
    bookable: bool = True
    availability_state: str = "open"
    availability_label: str = ""
    availability_message: str = ""
    has_schedule: bool = False
    closes_at: Optional[str] = None
    queue_wait_minutes: Optional[int] = None
    runs_past_closing: bool = False
    model_config = ConfigDict(from_attributes=True)


class WorkingHours(BaseModel):
    weekday: int = Field(ge=0, le=6)  # 0 = Monday
    start: time
    end: time

    @model_validator(mode="after")
    def _ordered(self):
        if self.start >= self.end:
            raise ValueError("The end time must be after the start time")
        return self


class ScheduleUpdate(BaseModel):
    hours: list[WorkingHours] = Field(default_factory=list, max_length=7)

    @model_validator(mode="after")
    def _one_per_day(self):
        days = [h.weekday for h in self.hours]
        if len(days) != len(set(days)):
            raise ValueError("Each day can only have one set of hours")
        return self


class LeaveCreate(BaseModel):
    day: date
    reason: Optional[str] = Field(default=None, max_length=120)


class LeaveOut(BaseModel):
    id: int
    day: date
    reason: Optional[str] = None


class ScheduleOut(BaseModel):
    doctor_id: int
    doctor_name: str
    timezone: str
    hours: list[WorkingHours]
    leave: list[LeaveOut]
    availability: DoctorOut


class UpdateDoctorAvailability(BaseModel):
    is_available: bool


class CurrentVisit(BaseModel):
    patient_id: Optional[int] = None


class LiveQueueStatus(BaseModel):
    patient: QueuePatient
    current_token_id: Optional[int]
    current_token_queue_number: Optional[int]
    waiting_count: int
    doctor_average_service_minutes: int
    # The patient's own OPD token number: what the waiting-room TV calls out.
    token_number: Optional[int] = None
    token_status: Optional[str] = None
    # Token the doctor is seeing right now, as shown on the TV.
    now_serving_token_number: Optional[int] = None
    doctor_name: Optional[str] = None


class AuditLogOut(BaseModel):
    id: int
    user_id: int
    action: str
    patient_id: Optional[int]
    timestamp: datetime
    model_config = ConfigDict(from_attributes=True)


class CreateTokenRequest(BaseModel):
    patient_id: int = Field(gt=0)
    doctor_id: int = Field(gt=0)


class OpdTokenOut(BaseModel):
    id: int
    token_number: int
    patient_id: int
    doctor_id: int
    status: Literal["waiting", "in_progress", "completed", "cancelled"]
    created_at: datetime
    called_at: Optional[datetime]
    completed_at: Optional[datetime]
    patient_name: Optional[str] = None
    doctor_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class PublicToken(BaseModel):
    """A token as the public waiting-room TV may show it: no full name, no ids."""

    token_number: int
    display_name: str
    status: str
    priority: str = "normal"
    estimated_wait_minutes: Optional[int] = None


class WaitingScreenSummary(BaseModel):
    doctor_id: int
    doctor_name: str
    now_serving: Optional[PublicToken]
    next_token: Optional[PublicToken]
    upcoming_tokens: list[PublicToken]
    waiting_count: int = 0
    average_service_minutes: int = 0
    # Working hours: whether new patients are being booked, and if not, why.
    accepting_bookings: bool = True
    availability_label: str = ""
    closed_message: Optional[str] = None
    refreshed_at: datetime


class AdminUserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    account_status: str
    is_available: bool
    created_at: datetime
    locked_until: Optional[datetime] = None


def _clean_block(value: Optional[str]) -> Optional[str]:
    """Trim a free-text field, keep its line breaks, and store blanks as None."""
    if value is None:
        return None
    lines = [line.rstrip() for line in value.strip().splitlines()]
    cleaned = "\n".join(lines).strip()
    return cleaned or None


class VisitNoteIn(BaseModel):
    diagnosis: Optional[str] = Field(default=None, max_length=200)
    prescription: Optional[str] = Field(default=None, max_length=4000)
    advice: Optional[str] = Field(default=None, max_length=2000)
    follow_up_date: Optional[date] = None
    private_notes: Optional[str] = Field(default=None, max_length=4000)

    @field_validator("diagnosis")
    @classmethod
    def clean_line(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return " ".join(value.split()) or None

    @field_validator("prescription", "advice", "private_notes")
    @classmethod
    def clean_blocks(cls, value: Optional[str]) -> Optional[str]:
        return _clean_block(value)


class VisitNoteOut(BaseModel):
    diagnosis: Optional[str] = None
    prescription: Optional[str] = None
    advice: Optional[str] = None
    follow_up_date: Optional[date] = None
    # Only sent to the doctor who wrote it.
    private_notes: Optional[str] = None
    written_by: Optional[str] = None
    updated_at: Optional[datetime] = None


class VisitSummary(BaseModel):
    """One visit in a history list."""

    id: int
    visit_date: datetime
    status: str
    doctor_id: int
    doctor_name: str
    patient_name: str
    age: Optional[int] = None
    gender: Optional[str] = None
    symptoms: str
    priority: str
    completed_at: Optional[datetime] = None
    note: Optional[VisitNoteOut] = None
    can_edit_note: bool = False


class VisitDetail(BaseModel):
    """A visit plus the same person's other visits, for the doctor's notes screen."""

    visit: VisitSummary
    history: list[VisitSummary]


class CheckInPoster(BaseModel):
    code: str
    path: str  # app path the QR code opens, e.g. /check-in/AB12CD34EF
    valid_on: date
    valid_label: str


class CheckedInVisit(BaseModel):
    id: int
    doctor_name: str
    token_number: Optional[int] = None
    people_ahead: int = 0


class CheckInResult(BaseModel):
    already_checked_in: bool
    visits: list[CheckedInVisit]


class ReportTotals(BaseModel):
    visits: int
    completed: int
    cancelled: int
    still_waiting: int
    emergencies: int
    online_bookings: int
    walk_ins: int
    average_wait_minutes: Optional[float] = None
    median_wait_minutes: Optional[float] = None
    average_consult_minutes: Optional[float] = None
    completion_rate: Optional[float] = None
    check_in_rate: Optional[float] = None


class ReportDay(BaseModel):
    date: date
    visits: int
    completed: int
    cancelled: int
    average_wait_minutes: Optional[float] = None


class ReportHour(BaseModel):
    hour: int
    visits: int


class ReportDoctor(BaseModel):
    doctor_id: int
    doctor_name: str
    visits: int
    completed: int
    cancelled: int
    emergencies: int
    average_wait_minutes: Optional[float] = None
    average_consult_minutes: Optional[float] = None


class ReportSummary(BaseModel):
    start: date
    end: date
    doctor_id: Optional[int] = None
    timezone: str
    totals: ReportTotals
    days: list[ReportDay]
    hours: list[ReportHour]
    doctors: list[ReportDoctor]
