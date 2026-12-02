import copy
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from .constants import (
    CALCULATION_MODES,
    DEFAULT_TOTAL_WEEKS,
    LEGACY_WEIGHT_TO_NAME,
    MAX_WEEKS,
    MIN_WEEKS,
    STATUS_ALIASES,
)

if TYPE_CHECKING:
    from .models import Student


def safe_finite_float(value, default: Optional[float] = None) -> Optional[float]:
    """Parse value as a finite float; reject NaN, Inf, and non-numeric values."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def round_score(value: float, decimals: int):
    """Round score cleanly without -0.0 artifacts; return int when decimals == 0."""
    rounded = round(float(value), decimals)
    if abs(rounded) < 1e-12:
        rounded = 0.0
    return int(round(rounded)) if decimals == 0 else rounded


def format_number(value: float, decimals: int = 2) -> str:
    """Format a float cleanly without trailing -0.0 artifacts."""
    rounded = round(float(value), decimals)
    if abs(rounded) < 1e-12:
        rounded = 0.0
    if decimals == 0:
        return f"{int(round(rounded))}"
    return f"{rounded:.{decimals}f}"


def is_valid_hex_color(value: str) -> bool:
    return bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", str(value or "").strip()))


def pastel_tint(hex_color: str, blend: float = 0.86) -> str:
    """Blend a hex color toward white for readable row background highlights."""
    cleaned = str(hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6:
        return "#F5F5F5"
    try:
        r = int(cleaned[0:2], 16)
        g = int(cleaned[2:4], 16)
        b = int(cleaned[4:6], 16)
    except ValueError:
        return "#F5F5F5"
    nr = int(r + (255 - r) * blend)
    ng = int(g + (255 - g) * blend)
    nb = int(b + (255 - b) * blend)
    return f"#{nr:02X}{ng:02X}{nb:02X}"


@dataclass
class StatusRule:
    """Configurable attendance status name, per-week point weight, and badge color."""

    name: str
    weight: float
    color: str = "#607D8B"

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "weight": float(self.weight),
            "color": self.color if is_valid_hex_color(self.color) else "#607D8B",
        }

    @classmethod
    def from_dict(cls, data: dict) -> Optional["StatusRule"]:
        name = str(data.get("name", "")).strip()
        if not name:
            return None
        weight = safe_finite_float(data.get("weight", 0.0), 0.0)
        color = str(data.get("color", "#607D8B")).strip()
        if not is_valid_hex_color(color):
            color = "#607D8B"
        return cls(name=name, weight=weight, color=color)


def default_status_rules() -> list[StatusRule]:
    return [
        StatusRule("Present", 1.0, "#4CAF50"),
        StatusRule("Permission", 0.5, "#FF9800"),
        StatusRule("Absent", 0.0, "#F44336"),
        StatusRule("Late", 0.75, "#9C27B0"),
    ]


@dataclass
class ScoringConfig:
    """Stores customizable scoring rules, scale, term weeks, and per-week multipliers."""

    statuses: list[StatusRule] = field(default_factory=default_status_rules)
    total_weeks: int = DEFAULT_TOTAL_WEEKS
    target_scale: float = 10.0
    custom_max_per_week: Optional[float] = None
    calculation_mode: str = "all_weeks"
    decimal_places: int = 2
    cap_at_scale: bool = False
    week_weights: dict[int, float] = field(default_factory=dict)
    export_week_format: str = "status"
    absence_warning_limit: Optional[int] = None
    min_passing_percent: Optional[float] = None

    def __post_init__(self):
        self.normalize()

    def normalize(self):
        if not self.statuses or len(self.statuses) < 2:
            self.statuses = default_status_rules()
        else:
            seen = set()
            unique_statuses = []
            for rule in self.statuses:
                key = rule.name.strip().lower()
                weight = safe_finite_float(rule.weight)
                if key and key not in seen and weight is not None:
                    seen.add(key)
                    unique_statuses.append(
                        StatusRule(
                            name=rule.name.strip(),
                            weight=weight,
                            color=rule.color if is_valid_hex_color(rule.color) else "#607D8B",
                        )
                    )
            self.statuses = unique_statuses if len(unique_statuses) >= 2 else default_status_rules()

        try:
            weeks = int(self.total_weeks)
        except (TypeError, ValueError):
            weeks = DEFAULT_TOTAL_WEEKS
        self.total_weeks = max(MIN_WEEKS, min(MAX_WEEKS, weeks))

        scale = safe_finite_float(self.target_scale, 10.0)
        self.target_scale = scale if scale is not None and scale > 0 else 10.0

        if self.custom_max_per_week is not None:
            custom_max = safe_finite_float(self.custom_max_per_week)
            self.custom_max_per_week = custom_max if custom_max is not None and custom_max > 0 else None

        if self.calculation_mode not in CALCULATION_MODES:
            self.calculation_mode = "all_weeks"

        try:
            decimals = int(self.decimal_places)
        except (TypeError, ValueError):
            decimals = 2
        self.decimal_places = max(0, min(3, decimals))

        self.cap_at_scale = bool(self.cap_at_scale)

        cleaned_weights = {}
        for k, v in (self.week_weights or {}).items():
            try:
                wk = int(k)
            except (TypeError, ValueError):
                continue
            wt = safe_finite_float(v)
            if wt is not None and MIN_WEEKS <= wk <= MAX_WEEKS and wt >= 0 and not math.isclose(wt, 1.0, abs_tol=1e-9):
                cleaned_weights[wk] = wt
        self.week_weights = cleaned_weights

        if self.export_week_format not in ("status", "score"):
            self.export_week_format = "status"

        if self.absence_warning_limit is not None:
            try:
                limit = int(self.absence_warning_limit)
                self.absence_warning_limit = limit if limit >= 1 else None
            except (TypeError, ValueError):
                self.absence_warning_limit = None

        if self.min_passing_percent is not None:
            pct = safe_finite_float(self.min_passing_percent)
            self.min_passing_percent = pct if pct is not None and 0 < pct <= 100 else None

    @classmethod
    def default(cls) -> "ScoringConfig":
        return cls()

    def copy(self) -> "ScoringConfig":
        return copy.deepcopy(self)

    @property
    def status_names(self) -> list[str]:
        return [rule.name for rule in self.statuses]

    @property
    def max_points_per_week(self) -> float:
        if self.custom_max_per_week is not None and self.custom_max_per_week > 0:
            return float(self.custom_max_per_week)
        positive = [rule.weight for rule in self.statuses if rule.weight > 0]
        return max(positive) if positive else 1.0

    @property
    def default_unmarked_status(self) -> str:
        for rule in self.statuses:
            if rule.name.lower() == "absent":
                return rule.name
        zero_or_min = min(self.statuses, key=lambda r: r.weight)
        return zero_or_min.name

    @property
    def total_column_header(self) -> str:
        return f"Total ({self.full_term_max_score:g} Max)"

    @property
    def scale_column_header(self) -> str:
        return f"Average ({self.target_scale:g}pt)"

    @property
    def full_term_max_score(self) -> float:
        return sum(self.max_points_per_week * self.week_weight(w) for w in range(1, self.total_weeks + 1))

    def week_weight(self, week_num: int) -> float:
        return float(self.week_weights.get(int(week_num), 1.0))

    def get_status(self, name: str) -> Optional[StatusRule]:
        target = str(name or "").strip().lower()
        for rule in self.statuses:
            if rule.name.lower() == target:
                return rule
        return None

    def short_codes_map(self) -> dict[str, str]:
        """Return unique 1-2 character abbreviations for each status name."""
        preferred = {
            "present": "P",
            "permission": "Pm",
            "absent": "A",
            "late": "L",
            "excused": "E",
        }
        codes: dict[str, str] = {}
        used: set[str] = set()
        for rule in self.statuses:
            low = rule.name.lower()
            candidate = preferred.get(low)
            if not candidate or candidate in used:
                cleaned = "".join(ch for ch in rule.name if ch.isalnum())
                base = cleaned[:1].upper() if cleaned else "S"
                candidate = base
                if candidate in used and len(cleaned) >= 2:
                    candidate = cleaned[:2].title()
                suffix = 2
                while candidate in used:
                    candidate = f"{base}{suffix}"
                    suffix += 1
            used.add(candidate)
            codes[rule.name] = candidate
        return codes

    def resolve_cell(self, raw_val) -> tuple[Optional[str], float, bool]:
        """Resolve a stored week cell into (canonical_status_name_or_None, weight, is_marked)."""
        if raw_val is None:
            return None, 0.0, False
        text = str(raw_val).strip()
        if not text:
            return None, 0.0, False

        direct = self.get_status(text)
        if direct is not None:
            return direct.name, direct.weight, True

        alias_target = STATUS_ALIASES.get(text.lower())
        if alias_target:
            aliased = self.get_status(alias_target)
            if aliased is not None:
                return aliased.name, aliased.weight, True

        numeric = safe_finite_float(text)
        if numeric is None:
            return None, 0.0, True

        for rule in self.statuses:
            if math.isclose(rule.weight, numeric, abs_tol=1e-9):
                return rule.name, rule.weight, True

        for legacy_val, legacy_name in LEGACY_WEIGHT_TO_NAME.items():
            if math.isclose(legacy_val, numeric, abs_tol=1e-9):
                matched = self.get_status(legacy_name)
                if matched is not None:
                    return matched.name, matched.weight, True

        return None, numeric, True

    def max_possible_score(self, active_week: int = 1, student: Optional["Student"] = None) -> float:
        max_per_wk = self.max_points_per_week
        if self.calculation_mode == "up_to_week":
            limit = max(1, min(self.total_weeks, int(active_week)))
            return sum(max_per_wk * self.week_weight(w) for w in range(1, limit + 1))
        if self.calculation_mode == "recorded_weeks" and student is not None:
            return sum(
                max_per_wk * self.week_weight(w)
                for w in range(1, self.total_weeks + 1)
                if student.is_week_marked(w)
            )
        return self.full_term_max_score

    def to_dict(self) -> dict:
        return {
            "statuses": [rule.to_dict() for rule in self.statuses],
            "total_weeks": self.total_weeks,
            "target_scale": self.target_scale,
            "custom_max_per_week": self.custom_max_per_week,
            "calculation_mode": self.calculation_mode,
            "decimal_places": self.decimal_places,
            "cap_at_scale": self.cap_at_scale,
            "week_weights": {str(k): v for k, v in sorted(self.week_weights.items())},
            "export_week_format": self.export_week_format,
            "absence_warning_limit": self.absence_warning_limit,
            "min_passing_percent": self.min_passing_percent,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ScoringConfig":
        if not isinstance(data, dict):
            return cls.default()
        raw_statuses = data.get("statuses") or []
        parsed_statuses = []
        for item in raw_statuses:
            if isinstance(item, dict):
                rule = StatusRule.from_dict(item)
                if rule is not None:
                    parsed_statuses.append(rule)
        raw_week_weights = data.get("week_weights") or {}
        parsed_weights = {}
        if isinstance(raw_week_weights, dict):
            for k, v in raw_week_weights.items():
                try:
                    wk = int(k)
                except (TypeError, ValueError):
                    continue
                wt = safe_finite_float(v)
                if wt is not None:
                    parsed_weights[wk] = wt
        return cls(
            statuses=parsed_statuses or default_status_rules(),
            total_weeks=data.get("total_weeks", DEFAULT_TOTAL_WEEKS),
            target_scale=data.get("target_scale", 10.0),
            custom_max_per_week=data.get("custom_max_per_week"),
            calculation_mode=data.get("calculation_mode", "all_weeks"),
            decimal_places=data.get("decimal_places", 2),
            cap_at_scale=data.get("cap_at_scale", False),
            week_weights=parsed_weights,
            export_week_format=data.get("export_week_format", "status"),
            absence_warning_limit=data.get("absence_warning_limit"),
            min_passing_percent=data.get("min_passing_percent"),
        )

    def _write_json_atomic(path: str, payload: dict):
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        temp_file = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=directory,
                prefix=".config-",
                suffix=".tmp",
                delete=False,
            ) as f:
                temp_file = f.name
                json.dump(payload, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_file, path)
            temp_file = None
        finally:
            if temp_file and os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except OSError:
                    pass

    def save_to_file(self, path: str):
        ScoringConfig._write_json_atomic(path, self.to_dict())

    @staticmethod
    def _read_raw_json(path: str) -> Optional[dict]:
        if not path or not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except (OSError, ValueError, TypeError):
            return None

    @classmethod
    def load_from_file(cls, path: str) -> "ScoringConfig":
        data = cls._read_raw_json(path)
        if data is None:
            return cls.default()
        if "default" in data and isinstance(data["default"], dict):
            return cls.from_dict(data["default"])
        return cls.from_dict(data)

    @classmethod
    def load_for_data_file(cls, config_path: str, data_path: str) -> "ScoringConfig":
        data = cls._read_raw_json(config_path)
        if data is None:
            return cls.default()
        key = os.path.normcase(os.path.abspath(data_path))
        profiles = data.get("profiles")
        if isinstance(profiles, dict) and isinstance(profiles.get(key), dict):
            return cls.from_dict(profiles[key])
        if isinstance(data.get("default"), dict):
            return cls.from_dict(data["default"])
        return cls.from_dict(data)

    def save_for_data_file(self, config_path: str, data_path: str):
        existing = self._read_raw_json(config_path) or {}
        profiles = existing.get("profiles")
        if not isinstance(profiles, dict):
            profiles = {}
        key = os.path.normcase(os.path.abspath(data_path))
        serialized = self.to_dict()
        profiles[key] = serialized
        payload = {
            "default": serialized,
            "profiles": profiles,
        }
        ScoringConfig._write_json_atomic(config_path, payload)
