from typing import Optional

from .constants import WEEK_COLUMN_PATTERN
from .scoring import ScoringConfig, round_score, safe_finite_float


class Student:
    """Represents a student's identity, weekly attendance records, bonus, and score calculation."""

    STATUS_MAP = {"Present": 1.0, "Permission": 0.5, "Late": 0.75, "Absent": 0.0}
    VAL_MAP = {1.0: "Present", 0.5: "Permission", 0.75: "Late", 0.0: "Absent"}
    STATUSES = ["Present", "Permission", "Absent", "Late"]

    def __init__(
        self,
        student_id: str,
        first_name: str,
        last_name: str,
        gender: str,
        your_class: str,
        weeks_data: dict,
        config: Optional[ScoringConfig] = None,
        adjustment: float = 0.0,
        notes: str = "",
        extra_fields: Optional[dict] = None,
    ):
        self.student_id = str(student_id).strip()
        self.first_name = str(first_name).strip()
        self.last_name = str(last_name).strip()
        self.gender = str(gender).strip()
        self.your_class = str(your_class).strip()
        self.weeks = dict(weeks_data or {})
        self.config = config if config is not None else ScoringConfig.default()
        self.adjustment = safe_finite_float(adjustment, 0.0) or 0.0
        self.notes = str(notes or "").strip()
        self.extra_fields = dict(extra_fields or {})
        self.active_week = "Week 1"

    def set_config(self, config: ScoringConfig):
        self.config = config

    def set_active_week(self, week_num: int):
        self.active_week = f"Week {int(week_num)}"

    @property
    def active_week_num(self) -> int:
        match = WEEK_COLUMN_PATTERN.match(self.active_week)
        return int(match.group(1)) if match else 1

    @property
    def display_name(self) -> str:
        def _fmt(part: str) -> str:
            if not part:
                return ""
            return part if any(ch.isupper() for ch in part) else part.title()

        return f"{_fmt(self.first_name)} {_fmt(self.last_name)}".strip()

    def is_week_marked(self, week_num: Optional[int] = None) -> bool:
        key = f"Week {week_num}" if week_num is not None else self.active_week
        _, _, marked = self.config.resolve_cell(self.weeks.get(key, ""))
        return marked

    def week_status_text(self, week_num: Optional[int] = None) -> str:
        key = f"Week {week_num}" if week_num is not None else self.active_week
        raw = self.weeks.get(key, "")
        status_name, _, marked = self.config.resolve_cell(raw)
        if status_name is not None:
            return status_name
        if marked:
            return str(raw).strip()
        return self.config.default_unmarked_status

    def week_display_text(self, week_num: Optional[int] = None) -> str:
        if not self.is_week_marked(week_num):
            return "Unmarked"
        return self.week_status_text(week_num)

    @property
    def current_status_text(self) -> str:
        return self.week_status_text(self.active_week_num)

    def set_status(self, status_text: str, week_num: Optional[int] = None):
        key = f"Week {week_num}" if week_num is not None else self.active_week
        rule = self.config.get_status(status_text)
        if rule is not None:
            self.weeks[key] = rule.name

    def clear_status(self, week_num: Optional[int] = None):
        key = f"Week {week_num}" if week_num is not None else self.active_week
        self.weeks[key] = ""

    def cycle_status(self, direction: int):
        names = self.config.status_names
        if not names:
            return
        current = self.current_status_text
        if current in names:
            current_idx = names.index(current)
            new_idx = (current_idx + direction) % len(names)
        else:
            new_idx = 0 if direction >= 0 else len(names) - 1
        self.set_status(names[new_idx])

    def _relevant_week_numbers(self) -> list[int]:
        if self.config.calculation_mode == "up_to_week":
            limit = max(1, min(self.config.total_weeks, self.active_week_num))
            return list(range(1, limit + 1))
        if self.config.calculation_mode == "recorded_weeks":
            return [w for w in range(1, self.config.total_weeks + 1) if self.is_week_marked(w)]
        return list(range(1, self.config.total_weeks + 1))

    @property
    def total_score(self) -> float:
        total = 0.0
        for week_num in self._relevant_week_numbers():
            raw = self.weeks.get(f"Week {week_num}", "")
            _, weight, marked = self.config.resolve_cell(raw)
            if marked:
                total += weight * self.config.week_weight(week_num)
        return total + self.adjustment

    @property
    def max_possible_score(self) -> float:
        return self.config.max_possible_score(active_week=self.active_week_num, student=self)

    @property
    def scaled_score(self) -> float:
        max_possible = self.max_possible_score
        if max_possible <= 0:
            return 0.0
        score = (self.total_score / max_possible) * self.config.target_scale
        if self.config.cap_at_scale:
            score = max(0.0, min(self.config.target_scale, score))
        return score

    @property
    def average_10pt(self) -> float:
        max_possible = self.max_possible_score
        if max_possible <= 0:
            return 0.0
        score = (self.total_score / max_possible) * 10.0
        if self.config.cap_at_scale:
            score = max(0.0, min(10.0, score))
        return score

    def marked_weeks_count(self) -> int:
        return sum(1 for w in range(1, self.config.total_weeks + 1) if self.is_week_marked(w))

    def status_counts(self, include_holidays: bool = False) -> dict[str, int]:
        counts = {rule.name: 0 for rule in self.config.statuses}
        counts["Unmarked"] = 0
        for wk in range(1, self.config.total_weeks + 1):
            if not include_holidays and abs(self.config.week_weight(wk)) <= 1e-9:
                continue
            status_name, _, marked = self.config.resolve_cell(self.weeks.get(f"Week {wk}", ""))
            if not marked:
                counts["Unmarked"] += 1
            elif status_name in counts:
                counts[status_name] += 1
        return counts

    def breakdown_text(self) -> str:
        counts = self.status_counts()
        codes = self.config.short_codes_map()
        parts = [f"{counts[rule.name]}{codes[rule.name]}" for rule in self.config.statuses if counts.get(rule.name, 0) > 0]
        return " ".join(parts) if parts else "-"

    def is_at_risk(self) -> bool:
        if self.config.absence_warning_limit is not None:
            counts = self.status_counts(include_holidays=False)
            abs_rule = self.config.get_status("Absent")
            abs_name = abs_rule.name if abs_rule is not None else self.config.default_unmarked_status
            if counts.get(abs_name, 0) >= self.config.absence_warning_limit:
                return True
        if self.config.min_passing_percent is not None and self.marked_weeks_count() > 0:
            max_possible = self.max_possible_score
            if max_possible > 0:
                pct = (self.total_score / max_possible) * 100.0
                if pct < self.config.min_passing_percent:
                    return True
        return False

    def _serialize_week_cell(self, week_num: int) -> str:
        raw = self.weeks.get(f"Week {week_num}", "")
        status_name, weight, marked = self.config.resolve_cell(raw)
        if not marked:
            return ""
        if self.config.export_week_format == "score":
            return f"{weight:g}"
        return status_name if status_name is not None else str(raw).strip()

    def to_dict(
        self,
        include_bonus: bool = False,
        include_notes: bool = False,
        extra_columns: Optional[list[str]] = None,
    ) -> dict:
        row = {
            "Student ID": self.student_id,
            "First Name": self.first_name,
            "Last Name": self.last_name,
            "Gender": self.gender,
            "Class": self.your_class,
        }
        for i in range(1, self.config.total_weeks + 1):
            week_key = f"Week {i}"
            row[week_key] = self._serialize_week_cell(i)
        if include_bonus:
            row["Bonus"] = f"{self.adjustment:g}" if abs(self.adjustment) > 1e-9 else "0"
        if include_notes:
            row["Notes"] = self.notes
        for col in extra_columns or []:
            row[col] = self.extra_fields.get(col, "")
        decimals = self.config.decimal_places
        row[self.config.total_column_header] = round_score(self.total_score, decimals)
        row[self.config.scale_column_header] = round_score(self.scaled_score, decimals)
        return row
