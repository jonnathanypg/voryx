import asyncio
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.config import get_settings

settings = get_settings()


def _send_smtp_sync(to_email: str, subject: str, html_body: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = to_email
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_from_email, [to_email], msg.as_string())
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_password)
            server.sendmail(settings.smtp_from_email, [to_email], msg.as_string())


async def send_password_reset_email(to_email: str, reset_link: str, locale: str = "es") -> bool:
    """Send bilingual password reset email via Hostinger SMTP (voryx@weblifetech.com)."""
    if not settings.smtp_password:
        # Local dev fallback: print reset link in server logs when SMTP_PASSWORD is not yet set
        print(f"\n[Voryx Email DEV] Password Reset Link for {to_email}:\n{reset_link}\n")
        return False

    if locale == "en":
        subject = "Reset your Voryx password"
        html = f"""
        <div style="font-family:sans-serif;max-width:520px;margin:0 auto;padding:24px;background:#07090e;color:#f1f5f9;border-radius:12px;">
          <h2 style="color:#10b981;margin-top:0;">VORYX</h2>
          <p>We received a request to reset your password. Click the button below to set a new one (valid for 30 minutes):</p>
          <p style="margin:24px 0;">
            <a href="{reset_link}" style="background:#10b981;color:#07090e;padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:bold;">
              Reset Password
            </a>
          </p>
          <p style="font-size:12px;color:#94a3b8;">If you didn't request this, you can safely ignore this email.</p>
        </div>
        """
    else:
        subject = "Restablece tu contraseña en Voryx"
        html = f"""
        <div style="font-family:sans-serif;max-width:520px;margin:0 auto;padding:24px;background:#07090e;color:#f1f5f9;border-radius:12px;">
          <h2 style="color:#10b981;margin-top:0;">VORYX</h2>
          <p>Recibimos una solicitud para restablecer tu contraseña. Haz clic en el botón para crear una nueva (válido por 30 minutos):</p>
          <p style="margin:24px 0;">
            <a href="{reset_link}" style="background:#10b981;color:#07090e;padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:bold;">
              Restablecer contraseña
            </a>
          </p>
          <p style="font-size:12px;color:#94a3b8;">Si no solicitaste este cambio, puedes ignorar este correo.</p>
        </div>
        """

    await asyncio.to_thread(_send_smtp_sync, to_email, subject, html)
    return True
