import os
import smtplib
from datetime import datetime
from email.message import EmailMessage

from draw_engine import generate_predictions


def format_section(title, predictions, category):
    lines = [
        title,
        "-" * 64,
    ]

    if not predictions:
        lines.append("No matches met this category's screening criteria.")
        lines.append("")
        return "\n".join(lines)

    for number, prediction in enumerate(predictions, 1):
        lines.extend([
            f"{number}. {prediction['match']}",
            f"League: {prediction['league']}",
            f"Match date: {prediction['date']}",
            f"Experimental screening score: {prediction['score']:.1f}%",
        ])

        if category == "draw":
            lines.extend([
                f"League draw rate: {prediction.get('league_draw_rate', 0):.1f}%",
                f"Poisson draw estimate: {prediction.get('poisson_draw', 0):.1f}%",
                f"Elo-like difference: {prediction.get('elo_difference', 0):.2f}",
                f"Conditions passed: {prediction.get('conditions_passed', 4)}/4",
            ])
        elif category == "btts":
            lines.extend([
                f"Home team's recent BTTS rate: {prediction.get('home_btts_rate', 0):.1f}%",
                f"Away team's recent BTTS rate: {prediction.get('away_btts_rate', 0):.1f}%",
            ])

        lines.extend([
            f"Recent matches used (home/away): {prediction.get('home_matches', 0)}/{prediction.get('away_matches', 0)}",
            f"Latest home/away data: {prediction.get('home_latest_match', 'Unknown')} / {prediction.get('away_latest_match', 'Unknown')}",
            "-" * 64,
            "",
        ])

    return "\n".join(lines)


def send_email():
    email_user = os.getenv("MAIL_USERNAME")
    email_password = os.getenv("MAIL_PASSWORD")
    email_to = os.getenv("MAIL_TO")

    if not email_user or not email_password or not email_to:
        raise ValueError(
            "Email secrets are missing. "
            "Check MAIL_USERNAME, MAIL_PASSWORD and MAIL_TO."
        )

    print("Starting DrawOracle email generation...")
    report = generate_predictions()

    # Backward-safe handling in case an older prediction engine is used.
    if isinstance(report, list):
        report = {"draws": report, "non_draws": [], "btts": []}

    draws = report.get("draws", [])
    non_draws = report.get("non_draws", [])
    btts = report.get("btts", [])

    now = datetime.now()
    message = EmailMessage()
    message["Subject"] = f"DrawOracle Football Predictions - {now:%d %b %Y}"
    message["From"] = email_user
    message["To"] = email_to

    body = [
        "DRAWORACLE - FOOTBALL PREDICTION REPORT",
        "=" * 64,
        f"Report date: {now:%A %d %B %Y}",
        "",
        "The report contains three independently screened categories.",
        "A match may appear in more than one category.",
        "",
        format_section("A. MOST LIKELY DRAWS", draws, "draw"),
        format_section("B. MOST LIKELY NON-DRAWS", non_draws, "non_draw"),
        format_section("C. MOST LIKELY GG (BOTH TEAMS TO SCORE - YES)", btts, "btts"),
        "DATA QUALITY SUMMARY",
        "-" * 64,
        f"Fixtures examined: {report.get('fixtures_examined', 'Not supplied')}",
        f"Skipped for missing statistics: {report.get('fixtures_skipped', 'Not supplied')}",
        f"Skipped for stale/invalid statistics: {report.get('fixtures_stale', 'Not supplied')}",
        f"Maximum permitted age of latest team data: {report.get('max_stat_age_days', 60)} days",
        "",
        "IMPORTANT INFORMATION",
        "-" * 64,
        "DrawOracle uses experimental statistical screening.",
        "Screening scores are not calibrated probabilities and do not guarantee outcomes.",
        "The non-draw and GG/BTTS scores are experimental ranking measures, not probabilities.",
        "This report is not betting advice.",
        "",
    ]

    message.set_content("\n".join(body))

    print("Connecting to Gmail...")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(email_user, email_password)
        server.send_message(message)

    print("DrawOracle prediction email sent successfully.")


if __name__ == "__main__":
    send_email()
