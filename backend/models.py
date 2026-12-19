class UserRoleEnum(str):
    PATIENT = "patient"
    DOCTOR = "doctor"
    RECEPTIONIST = "receptionist"
    ADMIN = "admin"


class AccountStatusEnum(str):
    ACTIVE = "active"
    PENDING = "pending"  # staff sign-up waiting for an admin
    DISABLED = "disabled"


STAFF_ROLES = (UserRoleEnum.DOCTOR, UserRoleEnum.RECEPTIONIST)


class PriorityEnum(str):
    NORMAL = "normal"
    EMERGENCY = "emergency"


class StatusEnum(str):
    WAITING = "waiting"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class OpdTokenStatusEnum(str):
    WAITING = "waiting"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
