import datetime
import html
import os
import tempfile

from .constants import CALCULATION_MODES
from .models import Student
from .scoring import ScoringConfig, format_number, pastel_tint


def generate_html_report(students: list[Student], config: ScoringConfig, source_name: str = "") -> str:
    """Build a self-contained printable HTML attendance summary report."""
    codes = config.short_codes_map()
    dec = config.decimal_places
    total_students = len(students)
    at_risk_count = sum(1 for s in students if s.is_at_risk())
    avg_scaled = sum(s.scaled_score for s in students) / total_students if total_students else 0.0
    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    rules_summary = " | ".join(f"{r.name}: {r.weight:g}pt ({codes[r.name]})" for r in config.statuses)
    thresholds = []
    if config.absence_warning_limit is not None:
        thresholds.append(f"Absences >= {config.absence_warning_limit}")
    if config.min_passing_percent is not None:
        thresholds.append(f"Attendance % < {config.min_passing_percent:g}%")
    threshold_text = ", ".join(thresholds) if thresholds else "None"

    week_headers = "".join(f"<th>W{w}</th>" for w in range(1, config.total_weeks + 1))

    body_rows = []
    for student in students:
        week_cells = []
        for wk in range(1, config.total_weeks + 1):
            if not student.is_week_marked(wk):
                week_cells.append("<td class='cell-empty'>-</td>")
                continue
            status_name = student.week_status_text(wk)
            rule = config.get_status(status_name)
            if rule is not None:
                code = html.escape(codes.get(rule.name, rule.name[:2]))
                bg = pastel_tint(rule.color, blend=0.80)
                week_cells.append(
                    f"<td style='background:{bg};color:#1A1A1A;font-weight:600' "
                    f"title='{html.escape(rule.name)}'>{code}</td>"
                )
            else:
                week_cells.append(f"<td>{html.escape(status_name)}</td>")

        at_risk = student.is_at_risk()
        flag_badge = "<span class='badge-risk'>At Risk</span>" if at_risk else "<span class='badge-ok'>OK</span>"
        bonus_text = f"{student.adjustment:+g}" if abs(student.adjustment) > 1e-9 else "-"
        row_cls = " class='row-risk'" if at_risk else ""
        body_rows.append(
            f"<tr{row_cls}>"
            f"<td>{html.escape(student.student_id)}</td>"
            f"<td class='col-name'>{html.escape(student.display_name)}</td>"
            f"<td>{html.escape(student.your_class)}</td>"
            f"{''.join(week_cells)}"
            f"<td>{html.escape(student.breakdown_text())}</td>"
            f"<td>{html.escape(bonus_text)}</td>"
            f"<td>{html.escape(format_number(student.total_score, dec))}</td>"
            f"<td><strong>{html.escape(format_number(student.scaled_score, dec))}</strong></td>"
            f"<td>{flag_badge}</td>"
            f"</tr>"
        )

    title_source = html.escape(source_name or "Attendance Roster")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Attendance Report - {title_source}</title>
<style>
  body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; color: #263238; }}
  h1 {{ margin: 0 0 6px 0; font-size: 22px; }}
  .meta {{ color: #546E7A; font-size: 13px; margin-bottom: 16px; }}
  .cards {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }}
  .card {{ border: 1px solid #CFD8DC; border-radius: 6px; padding: 10px 14px; background: #FAFAFA; min-width: 140px; }}
  .card-label {{ font-size: 11px; text-transform: uppercase; color: #607D8B; }}
  .card-val {{ font-size: 18px; font-weight: 700; margin-top: 2px; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 12px; }}
  th, td {{ border: 1px solid #CFD8DC; padding: 5px 6px; text-align: center; }}
  th {{ background: #ECEFF1; font-weight: 700; }}
  td.col-name {{ text-align: left; white-space: nowrap; }}
  td.cell-empty {{ color: #B0BEC5; }}
  tr.row-risk {{ background: #FFF8F6; }}
  .badge-risk {{ background: #FFEBEE; color: #C62828; padding: 2px 6px; border-radius: 4px; font-weight: 700; }}
  .badge-ok {{ background: #E8F5E9; color: #2E7D32; padding: 2px 6px; border-radius: 4px; font-weight: 600; }}
  @media print {{ body {{ margin: 8px; }} .card {{ background: #FFF; }} }}
</style>
</head>
<body>
  <h1>Student Attendance Summary Report</h1>
  <div class="meta">
    <div><strong>Source:</strong> {title_source} &nbsp;|&nbsp; <strong>Generated:</strong> {html.escape(generated_at)}</div>
    <div><strong>Mode:</strong> {html.escape(CALCULATION_MODES[config.calculation_mode])} &nbsp;|&nbsp;
         <strong>Weeks:</strong> {config.total_weeks} &nbsp;|&nbsp;
         <strong>Scale:</strong> {config.target_scale:g}pt &nbsp;|&nbsp;
         <strong>At-Risk Rule:</strong> {html.escape(threshold_text)}</div>
    <div><strong>Rules:</strong> {html.escape(rules_summary)}</div>
  </div>
  <div class="cards">
    <div class="card"><div class="card-label">Students</div><div class="card-val">{total_students}</div></div>
    <div class="card"><div class="card-label">Class Average</div><div class="card-val">{html.escape(format_number(avg_scaled, dec))} / {config.target_scale:g}pt</div></div>
    <div class="card"><div class="card-label">At Risk</div><div class="card-val">{at_risk_count}</div></div>
  </div>
  <table>
    <thead>
      <tr>
        <th>ID</th>
        <th>Name</th>
        <th>Class</th>
        {week_headers}
        <th>Breakdown</th>
        <th>Bonus</th>
        <th>{html.escape(config.total_column_header)}</th>
        <th>Score ({config.target_scale:g}pt)</th>
        <th>Status</th>
      </tr>
    </thead>
    <tbody>
      {''.join(body_rows)}
    </tbody>
  </table>
</body>
</html>
"""


def save_html_report(path: str, students: list[Student], config: ScoringConfig, source_name: str = ""):
    """Write an HTML attendance report atomically to disk."""
    html_text = generate_html_report(students, config, source_name=source_name)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temp_file = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".report-",
            suffix=".tmp",
            delete=False,
        ) as f:
            temp_file = f.name
            f.write(html_text)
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
