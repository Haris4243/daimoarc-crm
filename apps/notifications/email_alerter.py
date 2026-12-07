"""Email notifications/alerts for system events."""
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import aiosmtplib

from apps.email.sender import SendingConfig as EmailConfig

logger = logging.getLogger(__name__)


class EmailAlerter:
    """Sends alert emails for system events (bounces, unsubscribes, errors)."""

    def __init__(
        self,
        config: EmailConfig,
        alert_recipients: List[str] = None,
        from_name: str = "DaimoArc System",
    ):
        self.config = config
        self.alert_recipients = alert_recipients or []
        self.from_name = from_name

    def add_recipient(self, email: str):
        """Add an alert recipient."""
        if email not in self.alert_recipients:
            self.alert_recipients.append(email)

    async def send_alert(
        self,
        subject: str,
        body_html: str,
        body_text: str = None,
    ) -> bool:
        """Send alert email to all recipients."""
        if not self.alert_recipients:
            logger.debug("No alert recipients configured")
            return False

        if body_text is None:
            # Simple HTML to text conversion
            import re
            body_text = re.sub(r'<[^>]+>', '', body_html)
            body_text = re.sub(r'\s+', ' ', body_text).strip()

        success_count = 0
        for recipient in self.alert_recipients:
            try:
                message = MIMEMultipart("alternative")
                message["Subject"] = subject
                message["From"] = f"{self.from_name} <{self.config.from_email}>"
                message["To"] = recipient

                message.attach(MIMEText(body_text, "plain", "utf-8"))
                message.attach(MIMEText(body_html, "html", "utf-8"))

                await aiosmtplib.send(
                    message,
                    hostname=self.config.smtp_host,
                    port=self.config.smtp_port,
                    username=self.config.smtp_user,
                    password=self.config.smtp_password,
                    start_tls=self.config.use_starttls,
                    timeout=self.config.timeout,
                )
                success_count += 1
                logger.debug(f"Alert sent to {recipient}")

            except Exception as e:
                logger.error(f"Failed to send alert to {recipient}: {e}")

        return success_count > 0

    async def send_bounce_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for hard bounce."""
        email = data.get("email", "Unknown")
        company = data.get("company_name", "Unknown")
        reason = data.get("reason", "Unknown")
        smtp_response = data.get("smtp_response", "")

        subject = f"📉 Hard Bounce: {email}"

        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: #dc3545;">📉 Hard Bounce Detected</h2>

                <table style="width: 100%; border-collapse: collapse; margin: 20px 0;">
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Email:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{email}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Azienda:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{company}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Motivo:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{reason}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Risposta SMTP:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;"><code>{smtp_response}</code></td>
                    </tr>
                </table>

                <p style="color: #666; font-size: 14px;">
                    L'email è stata aggiunta automaticamente alla suppression list.<br>
                    Nessun'altra email verrà inviata a questo indirizzo.
                </p>

                <hr style="margin: 20px 0; border-color: #eee;">
                <p style="color: #999; font-size: 12px;">
                    DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
                </p>
            </div>
        </body>
        </html>
        """

        body_text = f"""
Hard Bounce Detected
Email: {email}
Azienda: {company}
Motivo: {reason}
Risposta SMTP: {smtp_response}

L'email è stata aggiunta alla suppression list.
DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
        """

        return await self.send_alert(subject, body_html, body_text)

    async def send_unsubscribe_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for unsubscribe."""
        email = data.get("email", "Unknown")
        company = data.get("company_name", "Unknown")

        subject = f"🚫 Unsubscribe: {email}"

        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: #ffc107;">🚫 Unsubscribe Request</h2>

                <table style="width: 100%; border-collapse: collapse; margin: 20px 0;">
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Email:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{email}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Azienda:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{company}</td>
                    </tr>
                </table>

                <p style="color: #666; font-size: 14px;">
                    L'email è stata aggiunta automaticamente alla suppression list.<br>
                    Nessun'altra email verrà inviata a questo indirizzo.
                </p>

                <hr style="margin: 20px 0; border-color: #eee;">
                <p style="color: #999; font-size: 12px;">
                    DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
                </p>
            </div>
        </body>
        </html>
        """

        body_text = f"""
Unsubscribe Request
Email: {email}
Azienda: {company}

L'email è stata aggiunta alla suppression list.
DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
        """

        return await self.send_alert(subject, body_html, body_text)

    async def send_interested_reply_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for interested/question reply."""
        company = data.get("company_name", "Unknown")
        from_email = data.get("from_email", "Unknown")
        subject = data.get("subject", "No subject")
        classification = data.get("classification", "unknown")
        suggested_it = data.get("suggested_reply_it", "")
        suggested_en = data.get("suggested_reply_en", "")

        emoji = "🔥" if classification == "interested" else "❓"
        color = "#28a745" if classification == "interested" else "#007bff"

        subject = f"{emoji} New {classification.title()} Reply: {company}"

        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: {color};">{emoji} Nuova Risposta {classification.upper()}</h2>

                <table style="width: 100%; border-collapse: collapse; margin: 20px 0;">
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Azienda:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{company}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Da:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{from_email}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Oggetto:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{subject}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Classificazione:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; color: {color}; font-weight: bold;">{classification}</td>
                    </tr>
                </table>
        """

        if suggested_it:
            body_html += f"""
                <h3>Risposta Suggerita (IT):</h3>
                <div style="background: #f8f9fa; padding: 15px; border-radius: 4px; border-left: 4px solid {color};">
                    <pre style="margin: 0; white-space: pre-wrap;">{suggested_it}</pre>
                </div>
            """

        if suggested_en:
            body_html += f"""
                <h3>Suggested Reply (EN):</h3>
                <div style="background: #f8f9fa; padding: 15px; border-radius: 4px; border-left: 4px solid {color};">
                    <pre style="margin: 0; white-space: pre-wrap;">{suggested_en}</pre>
                </div>
            """

        body_html += f"""
                <hr style="margin: 20px 0; border-color: #eee;">
                <p style="color: #999; font-size: 12px;">
                    DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
                </p>
            </div>
        </body>
        </html>
        """

        body_text = f"""
Nuova Risposta {classification.upper()}
Azienda: {company}
Da: {from_email}
Oggetto: {subject}
Classificazione: {classification}

Risposta Suggerita (IT):
{suggested_it}

Suggested Reply (EN):
{suggested_en}

DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
        """

        return await self.send_alert(subject, body_html, body_text)

    async def send_system_alert(self, title: str, message: str, level: str = "warning") -> bool:
        """Send system alert email."""
        emoji_map = {
            "info": "ℹ️",
            "warning": "⚠️",
            "error": "🚨",
            "critical": "🔴",
        }
        color_map = {
            "info": "#17a2b8",
            "warning": "#ffc107",
            "error": "#dc3545",
            "critical": "#721c24",
        }
        emoji = emoji_map.get(level, "⚠️")
        color = color_map.get(level, "#ffc107")

        subject = f"{emoji} System Alert: {title}"

        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: {color};">{emoji} {title}</h2>

                <div style="background: #f8f9fa; padding: 20px; border-radius: 4px; border-left: 4px solid {color};">
                    {message}
                </div>

                <hr style="margin: 20px 0; border-color: #eee;">
                <p style="color: #999; font-size: 12px;">
                    DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
                </p>
            </div>
        </body>
        </html>
        """

        body_text = f"""
{emoji} {title}
{message}

DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
        """

        return await self.send_alert(subject, body_html, body_text)

    async def send_warmup_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert for warmup ramp changes."""
        day = data.get("day", 0)
        daily_limit = data.get("daily_limit", 0)
        sent_today = data.get("sent_today", 0)

        subject = f"📈 Warm-up Update: Day {day} - Limit {daily_limit}/day"

        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: #17a2b8;">📈 Warm-up Ramp Update</h2>

                <table style="width: 100%; border-collapse: collapse; margin: 20px 0;">
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Giorno:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{day}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Limite giornaliero:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{daily_limit}</td>
                    </tr>
                    <tr>
                        <td style="padding: 10px; border-bottom: 1px solid #eee; font-weight: bold;">Inviate oggi:</td>
                        <td style="padding: 10px; border-bottom: 1px solid #eee;">{sent_today}</td>
                    </tr>
                </table>

                <hr style="margin: 20px 0; border-color: #eee;">
                <p style="color: #999; font-size: 12px;">
                    DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
                </p>
            </div>
        </body>
        </html>
        """

        body_text = f"""
Warm-up Ramp Update
Giorno: {day}
Limite giornaliero: {daily_limit}
Inviate oggi: {sent_today}

DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
        """

        return await self.send_alert(subject, body_html, body_text)

    async def send_pause_alert(self, data: Dict[str, Any]) -> bool:
        """Send alert when sending is auto-paused."""
        reason = data.get("reason", "Unknown")
        details = data.get("details", "")

        subject = f"🛑 SENDING PAUSED: {reason}"

        body_html = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: #dc3545;">🛑 Invio Email Messo in Pausa</h2>

                <div style="background: #fff3f3; padding: 20px; border-radius: 4px; border-left: 4px solid #dc3545;">
                    <p><strong>Motivo:</strong> {reason}</p>
                    {f"<p><strong>Dettagli:</strong> {details}</p>" if details else ""}
                </div>

                <p style="color: #666; font-size: 14px;">
                    Il sistema ha rilevato un problema e ha messo in pausa automatica l'invio email.
                    Controllare la dashboard per i dettagli e riprendere manualmente quando risolto.
                </p>

                <hr style="margin: 20px 0; border-color: #eee;">
                <p style="color: #999; font-size: 12px;">
                    DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
                </p>
            </div>
        </body>
        </html>
        """

        body_text = f"""
INVIO EMAIL MESSO IN PAUSA
Motivo: {reason}
{details}

Controllare la dashboard per i dettagli.
DaimoArc System Alert • {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC
        """

        return await self.send_alert(subject, body_html, body_text)