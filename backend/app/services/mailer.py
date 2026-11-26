import logging
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings

log = logging.getLogger("musicroom.mail")

templates = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parent.parent / "templates"),
    autoescape=select_autoescape(["html"]),
)


@dataclass
class SentMail:
    to: str
    subject: str
    text: str
    html: str


# Filled when EMAIL_BACKEND=memory (tests).
outbox: list[SentMail] = []


async def send_template(to: str, subject: str, template: str, **context: object) -> None:
    html = templates.get_template(f"email/{template}.html").render(**context)
    text = templates.get_template(f"email/{template}.txt").render(**context)
    mail = SentMail(to=to, subject=subject, text=text, html=html)

    if settings.email_backend == "memory":
        outbox.append(mail)
        return
    if settings.email_backend == "console":
        log.info("mail to=%s subject=%s\n%s", to, subject, text)
        return

    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    try:
        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user or None,
            password=settings.smtp_password or None,
            start_tls=settings.smtp_tls,
            timeout=10,
        )
    except (aiosmtplib.SMTPException, OSError):
        # The user can ask for the mail again; never fail the request because of SMTP.
        log.exception("could not send mail to %s", to)
