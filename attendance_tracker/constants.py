import re

DEFAULT_TOTAL_WEEKS = 16
MIN_WEEKS = 1
MAX_WEEKS = 52
CONFIG_FILENAME = "attendance_config.json"

REQUIRED_CSV_COLUMNS = [
    "Student ID",
    "First Name",
    "Last Name",
    "Gender",
    "Class",
]

CSV_COLUMNS = [
    *REQUIRED_CSV_COLUMNS,
    *[f"Week {i}" for i in range(1, DEFAULT_TOTAL_WEEKS + 1)],
    "Total (16 Max)",
    "Average (10pt)",
]

WEEK_COLUMN_PATTERN = re.compile(r"^week\s*(\d+)$", re.IGNORECASE)
SUMMARY_COLUMN_PATTERN = re.compile(r"^(total|average|score)\s*\(.*\)$", re.IGNORECASE)

LEGACY_WEIGHT_TO_NAME = {
    1.0: "Present",
    0.5: "Permission",
    0.75: "Late",
    0.0: "Absent",
}

STATUS_ALIASES = {
    "p": "Present",
    "present": "Present",
    "a": "Absent",
    "absent": "Absent",
    "l": "Late",
    "late": "Late",
    "e": "Permission",
    "perm": "Permission",
    "permission": "Permission",
}

CALCULATION_MODES = {
    "all_weeks": "All Weeks (Full Term)",
    "up_to_week": "Up to Current Week",
    "recorded_weeks": "Marked Weeks Only",
}


def get_scoring_presets() -> dict[str, dict]:
    """Return built-in scoring configuration presets."""
    default_statuses = [
        {"name": "Present", "weight": 1.0, "color": "#4CAF50"},
        {"name": "Permission", "weight": 0.5, "color": "#FF9800"},
        {"name": "Absent", "weight": 0.0, "color": "#F44336"},
        {"name": "Late", "weight": 0.75, "color": "#9C27B0"},
    ]
    strict_statuses = [
        {"name": "Present", "weight": 1.0, "color": "#4CAF50"},
        {"name": "Permission", "weight": 0.5, "color": "#FF9800"},
        {"name": "Absent", "weight": 0.0, "color": "#F44336"},
        {"name": "Late", "weight": 0.5, "color": "#9C27B0"},
    ]
    return {
        "Standard ITE (10pt)": {
            "total_weeks": 16,
            "target_scale": 10.0,
            "calculation_mode": "all_weeks",
            "decimal_places": 2,
            "cap_at_scale": False,
            "custom_max_per_week": None,
            "statuses": default_statuses,
        },
        "Percentage (100%)": {
            "total_weeks": 16,
            "target_scale": 100.0,
            "calculation_mode": "all_weeks",
            "decimal_places": 1,
            "cap_at_scale": True,
            "custom_max_per_week": None,
            "statuses": default_statuses,
        },
        "20-Point Scale": {
            "total_weeks": 16,
            "target_scale": 20.0,
            "calculation_mode": "all_weeks",
            "decimal_places": 2,
            "cap_at_scale": False,
            "custom_max_per_week": None,
            "statuses": default_statuses,
        },
        "Strict (Late=0.5, Absent=0, 10pt)": {
            "total_weeks": 16,
            "target_scale": 10.0,
            "calculation_mode": "all_weeks",
            "decimal_places": 2,
            "cap_at_scale": False,
            "custom_max_per_week": None,
            "statuses": strict_statuses,
        },
        "Mid-Semester (Marked Weeks Only, 10pt)": {
            "total_weeks": 16,
            "target_scale": 10.0,
            "calculation_mode": "recorded_weeks",
            "decimal_places": 2,
            "cap_at_scale": False,
            "custom_max_per_week": None,
            "statuses": default_statuses,
        },
    }
