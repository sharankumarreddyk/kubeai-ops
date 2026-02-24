"""Email provider implementations."""

import logging
import smtplib
from abc import ABC, abstractmethod
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class EmailProvider(ABC):
    """Abstract base class for email providers."""

    @abstractmethod
    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
        reply_to: Optional[str] = None,
        cc: Optional[list[str]] = None,
        bcc: Optional[list[str]] = None,
    ) -> dict:
        """
        Send an email.

        Args:
            to: Recipient email address
            subject: Email subject
            body: Plain text body
            html_body: Optional HTML body
            from_email: Sender email address
            from_name: Sender name
            reply_to: Reply-to address
            cc: CC recipients
            bcc: BCC recipients

        Returns:
            Dict with send result information

        Raises:
            EmailSendError: If sending fails
        """
        pass

    @abstractmethod
    async def validate_email(self, email: str) -> bool:
        """Validate an email address."""
        pass


class EmailSendError(Exception):
    """Exception raised when email sending fails."""

    def __init__(self, message: str, provider: str, original_error: Optional[Exception] = None):
        self.message = message
        self.provider = provider
        self.original_error = original_error
        super().__init__(self.message)


class MockEmailProvider(EmailProvider):
    """Mock email provider for testing."""

    def __init__(self):
        self.sent_emails: list[dict] = []
        self.should_fail: bool = False
        self.fail_message: str = "Mock failure"

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
        reply_to: Optional[str] = None,
        cc: Optional[list[str]] = None,
        bcc: Optional[list[str]] = None,
    ) -> dict:
        """Mock send implementation."""
        if self.should_fail:
            raise EmailSendError(self.fail_message, "mock")

        email_record = {
            "to": to,
            "subject": subject,
            "body": body,
            "html_body": html_body,
            "from_email": from_email or settings.smtp_from_email,
            "from_name": from_name or settings.smtp_from_name,
            "reply_to": reply_to,
            "cc": cc,
            "bcc": bcc,
            "message_id": f"mock-{len(self.sent_emails) + 1}",
        }
        self.sent_emails.append(email_record)
        logger.info(f"Mock email sent to {to}: {subject}")

        return {
            "message_id": email_record["message_id"],
            "provider": "mock",
            "status": "sent",
        }

    async def validate_email(self, email: str) -> bool:
        """Validate email format."""
        import re
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, email))

    def clear_sent(self):
        """Clear sent emails list."""
        self.sent_emails = []

    def set_should_fail(self, should_fail: bool, message: str = "Mock failure"):
        """Configure mock to fail or succeed."""
        self.should_fail = should_fail
        self.fail_message = message


class SMTPEmailProvider(EmailProvider):
    """SMTP email provider."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        use_tls: Optional[bool] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
    ):
        self.host = host or settings.smtp_host
        self.port = port or settings.smtp_port
        self.username = username or settings.smtp_username
        self.password = password or settings.smtp_password
        self.use_tls = use_tls if use_tls is not None else settings.smtp_use_tls
        self.from_email = from_email or settings.smtp_from_email
        self.from_name = from_name or settings.smtp_from_name

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
        reply_to: Optional[str] = None,
        cc: Optional[list[str]] = None,
        bcc: Optional[list[str]] = None,
    ) -> dict:
        """Send email via SMTP."""
        try:
            # Create message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{from_name or self.from_name} <{from_email or self.from_email}>"
            msg["To"] = to

            if cc:
                msg["Cc"] = ", ".join(cc)
            if reply_to:
                msg["Reply-To"] = reply_to

            # Attach plain text body
            msg.attach(MIMEText(body, "plain"))

            # Attach HTML body if provided
            if html_body:
                msg.attach(MIMEText(html_body, "html"))

            # Build recipient list
            recipients = [to]
            if cc:
                recipients.extend(cc)
            if bcc:
                recipients.extend(bcc)

            # Send email
            with smtplib.SMTP(self.host, self.port) as server:
                if self.use_tls:
                    server.starttls()
                if self.username and self.password:
                    server.login(self.username, self.password)
                server.sendmail(
                    from_email or self.from_email,
                    recipients,
                    msg.as_string(),
                )

            logger.info(f"SMTP email sent to {to}: {subject}")
            return {
                "message_id": msg["Message-ID"],
                "provider": "smtp",
                "status": "sent",
            }

        except smtplib.SMTPException as e:
            logger.error(f"SMTP error sending email to {to}: {e}")
            raise EmailSendError(str(e), "smtp", e)
        except Exception as e:
            logger.error(f"Error sending email to {to}: {e}")
            raise EmailSendError(str(e), "smtp", e)

    async def validate_email(self, email: str) -> bool:
        """Validate email format."""
        import re
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, email))


class SESEmailProvider(EmailProvider):
    """AWS SES email provider."""

    def __init__(
        self,
        region: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        from_email: Optional[str] = None,
    ):
        self.region = region or settings.aws_region
        self.from_email = from_email or settings.ses_from_email

        # Create SES client
        session_kwargs = {"region_name": self.region}
        if access_key_id and secret_access_key:
            session_kwargs["aws_access_key_id"] = access_key_id
            session_kwargs["aws_secret_access_key"] = secret_access_key
        elif settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key

        self.client = boto3.client("ses", **session_kwargs)

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
        reply_to: Optional[str] = None,
        cc: Optional[list[str]] = None,
        bcc: Optional[list[str]] = None,
    ) -> dict:
        """Send email via AWS SES."""
        try:
            # Build source address
            source = from_email or self.from_email
            if from_name:
                source = f"{from_name} <{source}>"

            # Build destination
            destination = {"ToAddresses": [to]}
            if cc:
                destination["CcAddresses"] = cc
            if bcc:
                destination["BccAddresses"] = bcc

            # Build message body
            message_body = {"Text": {"Data": body, "Charset": "UTF-8"}}
            if html_body:
                message_body["Html"] = {"Data": html_body, "Charset": "UTF-8"}

            # Send email
            send_kwargs = {
                "Source": source,
                "Destination": destination,
                "Message": {
                    "Subject": {"Data": subject, "Charset": "UTF-8"},
                    "Body": message_body,
                },
            }
            if reply_to:
                send_kwargs["ReplyToAddresses"] = [reply_to]

            response = self.client.send_email(**send_kwargs)

            logger.info(f"SES email sent to {to}: {subject}")
            return {
                "message_id": response["MessageId"],
                "provider": "ses",
                "status": "sent",
            }

        except ClientError as e:
            error_message = e.response.get("Error", {}).get("Message", str(e))
            logger.error(f"SES error sending email to {to}: {error_message}")
            raise EmailSendError(error_message, "ses", e)
        except Exception as e:
            logger.error(f"Error sending email to {to}: {e}")
            raise EmailSendError(str(e), "ses", e)

    async def validate_email(self, email: str) -> bool:
        """Validate email format."""
        import re
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, email))


def get_email_provider() -> EmailProvider:
    """Get the configured email provider."""
    provider_type = settings.email_provider.lower()

    if provider_type == "smtp":
        return SMTPEmailProvider()
    elif provider_type == "ses":
        return SESEmailProvider()
    else:
        return MockEmailProvider()
