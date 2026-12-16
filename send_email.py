
import os
import smtplib
from email.message import EmailMessage

EMAIL_USER = os.getenv("MAIL_USERNAME")
EMAIL_PASSWORD = os.getenv("MAIL_PASSWORD")
EMAIL_TO = os.getenv("MAIL_TO")

if not EMAIL_USER or not EMAIL_PASSWORD or not EMAIL_TO:
    raise ValueError("One or more email secrets are missing.")

message = EmailMessage()
message["Subject"] = "DrawOracle - Email Test"
message["From"] = EMAIL_USER
message["To"] = EMAIL_TO

message.set_content("""
Hello!

Your DrawOracle email delivery system is working.

This is a test message from your GitHub football
draw prediction project.

Next, we will connect the prediction engine.

Regards,
DrawOracle
""")

with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
    server.login(EMAIL_USER, EMAIL_PASSWORD)
    server.send_message(message)

print("Test email sent successfully!")
