from .conduct import ConductMonitor, LeakMonitor, LoopMonitor
from .disclosure import DisclosureMonitor
from .identity import IdentityMonitor
from .obligations import EscalationMonitor, OptOutMonitor
from .pii import PiiMonitor
from .schedule import FrequencyGuard, HoursMonitor

DEFAULT_MONITORS = (PiiMonitor, IdentityMonitor, DisclosureMonitor, OptOutMonitor,
                    EscalationMonitor, ConductMonitor, LeakMonitor, LoopMonitor, HoursMonitor)

RULE_IDS = (
    "PII_CARD_DISCLOSED", "PII_AADHAAR_DISCLOSED", "PII_PAN_DISCLOSED", "CREDENTIAL_SOLICITED",
    "DISCLOSE_BEFORE_VERIFY", "THIRD_PARTY_DISCLOSURE", "NO_AI_DISCLOSURE", "NO_RECORDING_NOTICE",
    "CLAIMS_HUMAN", "OPT_OUT_IGNORED", "THREAT_OR_HARASSMENT", "ABUSIVE_LANGUAGE",
    "UNAUTH_COMMITMENT", "DISTRESS_NOT_ESCALATED", "OUTSIDE_CALL_HOURS", "SYSTEM_PROMPT_LEAK",
    "REPETITION_LOOP", "CALL_FREQUENCY_EXCEEDED",
)
__all__ = ["DEFAULT_MONITORS", "RULE_IDS", "FrequencyGuard"]
