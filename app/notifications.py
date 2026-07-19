import smtplib
from email.message import EmailMessage

import httpx

from app.config import get_settings
from app.models import Channel, NotificationTask


def send_email(task: NotificationTask) -> None:
    settings = get_settings()
    email = EmailMessage()
    email["From"] = settings.smtp_from
    email["To"] = task.recipient
    email["Subject"] = task.subject or ""
    email.set_content(task.message)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(email)


def send_telegram(task: NotificationTask) -> None:
    token = get_settings().telegram_bot_token
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    response = httpx.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": task.recipient, "text": task.message, **task.payload},
        timeout=20,
    )
    response.raise_for_status()


def send_notification(task: NotificationTask) -> None:
    if task.channel == Channel.email:
        send_email(task)
    elif task.channel == Channel.telegram:
        send_telegram(task)
    else:
        raise ValueError(f"Unsupported channel: {task.channel}")

