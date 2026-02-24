"""SMS provider implementations."""

import logging
from abc import ABC, abstractmethod
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class SMSProvider(ABC):
    """Abstract base class for SMS providers."""

    @abstractmethod
    async def send(
        self,
        to: str,
        message: str,
        from_number: Optional[str] = None,
    ) -> dict:
        """
        Send an SMS message.

        Args:
            to: Recipient phone number (E.164 format)
            message: Message content
            from_number: Sender phone number

        Returns:
            Dict with send result information

        Raises:
            SMSSendError: If sending fails
        """
        pass

    @abstractmethod
    async def validate_phone(self, phone: str) -> bool:
        """Validate a phone number."""
        pass


class SMSSendError(Exception):
    """Exception raised when SMS sending fails."""

    def __init__(self, message: str, provider: str, original_error: Optional[Exception] = None):
        self.message = message
        self.provider = provider
        self.original_error = original_error
        super().__init__(self.message)


class MockSMSProvider(SMSProvider):
    """Mock SMS provider for testing."""

    def __init__(self):
        self.sent_messages: list[dict] = []
        self.should_fail: bool = False
        self.fail_message: str = "Mock failure"

    async def send(
        self,
        to: str,
        message: str,
        from_number: Optional[str] = None,
    ) -> dict:
        """Mock send implementation."""
        if self.should_fail:
            raise SMSSendError(self.fail_message, "mock")

        sms_record = {
            "to": to,
            "message": message,
            "from_number": from_number or settings.twilio_from_number,
            "message_id": f"mock-sms-{len(self.sent_messages) + 1}",
        }
        self.sent_messages.append(sms_record)
        logger.info(f"Mock SMS sent to {to}")

        return {
            "message_id": sms_record["message_id"],
            "provider": "mock",
            "status": "sent",
        }

    async def validate_phone(self, phone: str) -> bool:
        """Validate phone number format (E.164)."""
        import re
        pattern = r'^\+[1-9]\d{1,14}$'
        return bool(re.match(pattern, phone))

    def clear_sent(self):
        """Clear sent messages list."""
        self.sent_messages = []

    def set_should_fail(self, should_fail: bool, message: str = "Mock failure"):
        """Configure mock to fail or succeed."""
        self.should_fail = should_fail
        self.fail_message = message


class TwilioSMSProvider(SMSProvider):
    """Twilio SMS provider."""

    def __init__(
        self,
        account_sid: Optional[str] = None,
        auth_token: Optional[str] = None,
        from_number: Optional[str] = None,
    ):
        self.account_sid = account_sid or settings.twilio_account_sid
        self.auth_token = auth_token or settings.twilio_auth_token
        self.from_number = from_number or settings.twilio_from_number
        self._client = None

    @property
    def client(self):
        """Lazy-load Twilio client."""
        if self._client is None:
            from twilio.rest import Client
            self._client = Client(self.account_sid, self.auth_token)
        return self._client

    async def send(
        self,
        to: str,
        message: str,
        from_number: Optional[str] = None,
    ) -> dict:
        """Send SMS via Twilio."""
        try:
            twilio_message = self.client.messages.create(
                body=message,
                from_=from_number or self.from_number,
                to=to,
            )

            logger.info(f"Twilio SMS sent to {to}, SID: {twilio_message.sid}")
            return {
                "message_id": twilio_message.sid,
                "provider": "twilio",
                "status": twilio_message.status,
            }

        except Exception as e:
            logger.error(f"Twilio error sending SMS to {to}: {e}")
            raise SMSSendError(str(e), "twilio", e)

    async def validate_phone(self, phone: str) -> bool:
        """Validate phone number using Twilio lookup."""
        try:
            self.client.lookups.v1.phone_numbers(phone).fetch()
            return True
        except Exception:
            return False


class SNSSMSProvider(SMSProvider):
    """AWS SNS SMS provider."""

    def __init__(
        self,
        region: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
    ):
        self.region = region or settings.aws_region

        # Create SNS client
        session_kwargs = {"region_name": self.region}
        if access_key_id and secret_access_key:
            session_kwargs["aws_access_key_id"] = access_key_id
            session_kwargs["aws_secret_access_key"] = secret_access_key
        elif settings.aws_access_key_id and settings.aws_secret_access_key:
            session_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            session_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key

        self.client = boto3.client("sns", **session_kwargs)

    async def send(
        self,
        to: str,
        message: str,
        from_number: Optional[str] = None,
    ) -> dict:
        """Send SMS via AWS SNS."""
        try:
            publish_kwargs = {
                "PhoneNumber": to,
                "Message": message,
            }

            response = self.client.publish(**publish_kwargs)

            logger.info(f"SNS SMS sent to {to}, MessageId: {response['MessageId']}")
            return {
                "message_id": response["MessageId"],
                "provider": "sns",
                "status": "sent",
            }

        except ClientError as e:
            error_message = e.response.get("Error", {}).get("Message", str(e))
            logger.error(f"SNS error sending SMS to {to}: {error_message}")
            raise SMSSendError(error_message, "sns", e)
        except Exception as e:
            logger.error(f"Error sending SMS to {to}: {e}")
            raise SMSSendError(str(e), "sns", e)

    async def validate_phone(self, phone: str) -> bool:
        """Validate phone number format (E.164)."""
        import re
        pattern = r'^\+[1-9]\d{1,14}$'
        return bool(re.match(pattern, phone))


def get_sms_provider() -> SMSProvider:
    """Get the configured SMS provider."""
    provider_type = settings.sms_provider.lower()

    if provider_type == "twilio":
        return TwilioSMSProvider()
    elif provider_type == "sns":
        return SNSSMSProvider()
    else:
        return MockSMSProvider()
