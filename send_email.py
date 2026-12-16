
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
        raise ValueError("Email secrets are missing.")

    predictions = generate_predictions()

    message = EmailMessage()
    message["Subject"] = (
        "DrawOracle Football Predictions - "
        + datetime.now().strftime("%d %b %Y")
    )
    message["From"] = email_user
    message["To"] = email_to

    if predictions:

        body = (
            "DRAWORACLE - TOP FOOTBALL DRAW CANDIDATES\n"
            f"Date: {datetime.now().strftime('%A %d %B %Y')}\n\n"
            "Predictions ranked by screening score:\n\n"
        )

        for number, prediction in enumerate(predictions, 1):

            body += (
                f"{number}. {prediction['match']}\n"
                f"League: {prediction['league']}\n"
                f"Match date: {prediction['date']}\n"
                f"Screening score: {prediction['score']:.1f}%\n\n"
            )

    else:

        body = (
            "DRAWORACLE - FOOTBALL REPORT\n\n"
            "No matches passed all four screening conditions "
            "during this prediction run.\n"
        )

    body += (
        "\nIMPORTANT:\n"
        "These are experimental screening scores, not "
        "guaranteed draw probabilities or betting advice.\n"
    )

    message.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:

        server.login(email_user, email_password)
        server.send_message(message)

    print("DrawOracle prediction email sent successfully.")


if __name__ == "__main__":
    send_email()
