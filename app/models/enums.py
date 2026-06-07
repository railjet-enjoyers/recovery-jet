import enum


class RecoveryResult(str, enum.Enum):
    not_answered = "not_answered"
    hung_up = "hung_up"
    accepted = "accepted"
    denied = "denied"
    voicemail = "voicemail"


class CallDirection(str, enum.Enum):
    incoming = "incoming"
    outgoing = "outgoing"
