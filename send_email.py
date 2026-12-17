
import os
import smtplib

from email.message import EmailMessage
from datetime import datetime

from draw_engine import generate_predictions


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

    predictions = generate_predictions()

    message = EmailMessage()

    today = datetime.now().strftime("%d %b %Y")

    message["Subject"] = (
        f"DrawOracle Football Predictions - {today}"
    )

    message["From"] = email_user
    message["To"] = email_to

    if predictions:

        body = (
            "DRAWORACLE - TOP FOOTBALL DRAW CANDIDATES\n"
            "================================================\n"
            f"Report date: {datetime.now().strftime('%A %d %B %Y')}\n\n"
            "Matches are ranked by experimental screening score.\n\n"
        )

        for number, prediction in enumerate(predictions, 1):

            body += (
                f"{number}. {prediction['match']}\n"
                f"League: {prediction['league']}\n"
                f"Match date: {prediction['date']}\n"
                f"Screening score: {prediction['score']:.1f}%\n"
                f"League draw rate: "
                f"{prediction.get('league_draw_rate', 0):.1f}%\n"
                f"Poisson draw estimate: "
                f"{prediction.get('poisson_draw', 0):.1f}%\n"
                f"Elo-like difference: "
                f"{prediction.get('elo_difference', 0):.2f}\n"
                "Conditions passed: 4/4\n"
                "------------------------------------------------\n\n"
            )

    else:

        body = (
            "DRAWORACLE - FOOTBALL REPORT\n"
            "================================================\n"
            f"Report date: {datetime.now().strftime('%A %d %B %Y')}\n\n"
            "No matches passed all four screening conditions "
            "during this prediction run.\n\n"
            "The system will continue monitoring the "
            "40 selected football competitions.\n"
        )

    body += (
        "\nIMPORTANT INFORMATION\n"
        "================================================\n"
        "DrawOracle uses experimental statistical screening.\n"
        "Screening scores are not calibrated probabilities "
        "or guarantees of match outcomes.\n"
        "This report is not betting advice.\n"
    )

    message.set_content(body)

    print("Connecting to Gmail...")

    with smtplib.SMTP_SSL(
        "smtp.gmail.com",
        465,
        timeout=30
    ) as server:

        server.login(
            email_user,
            email_password
        )

        server.send_message(message)

    print(
        "DrawOracle prediction email sent successfully."
    )


if __name__ == "__main__":
    send_email()
