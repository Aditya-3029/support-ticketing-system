"""Response-time targets approved for the four priorities.

The clock is 24/7 wall time. Business-hours policies are out of scope.
"""

SLA_TARGET_SECONDS = {
    "urgent": 60 * 60,
    "high": 4 * 60 * 60,
    "normal": 8 * 60 * 60,
    "low": 24 * 60 * 60,
}
