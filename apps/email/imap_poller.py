"""IMAP poller for inbound email processing."""
import asyncio
import email
import logging
import os
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional, Callable, Awaitable
from email.message import EmailMessage

import aioimaplib

logger = logging.getLogger(__name__)


@dataclass
class IMAPConfig:
    """IMAP connection configuration."""
    host: str
    port: int = 993
    username: str = ""
    password: str = ""
    use_ssl: bool = True
    mailbox: str = "INBOX"
    poll_interval_seconds: int = 180  # 3 minutes
    max_messages_per_poll: int = 50
    search_criteria: str = "UNSEEN"  # Only process unseen messages


@dataclass
class FetchedMessage:
    """A fetched email message with metadata."""
    uid: str
    message_id: str
    in_reply_to: Optional[str]
    references: Optional[str]
    from_email: str
    from_name: Optional[str]
    subject: str
    date: Optional[datetime]
    body_text: str
    body_html: Optional[str]
    raw: bytes


class IMAPPoller:
    """Polls an IMAP mailbox for new messages related to our campaigns."""

    def __init__(
        self,
        config: IMAPConfig,
        message_handler: Callable[[FetchedMessage], Awaitable[None]],
    ):
        self.config = config
        self.message_handler = message_handler
        self._running = False
        self._client: Optional[aioimaplib.IMAP4_SSL] = None
        self._task: Optional[asyncio.Task] = None

    async def start(self):
        """Start the polling loop."""
        if self._running:
            logger.warning("Poller already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._poll_loop())
        logger.info(f"IMAP poller started: {self.config.host}:{self.config.port}")

    async def stop(self):
        """Stop the polling loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self._disconnect()
        logger.info("IMAP poller stopped")

    async def _connect(self) -> bool:
        """Establish IMAP connection."""
        try:
            if self.config.use_ssl:
                self._client = aioimaplib.IMAP4_SSL(
                    host=self.config.host,
                    port=self.config.port,
                )
            else:
                self._client = aioimaplib.IMAP4(
                    host=self.config.host,
                    port=self.config.port,
                )

            await self._client.wait_hello_from_server()

            # Login
            await self._client.login(self.config.username, self.config.password)

            # Select mailbox
            await self._client.select(self.config.mailbox)

            logger.debug(f"Connected to IMAP: {self.config.host}")
            return True

        except Exception as e:
            logger.error(f"IMAP connection failed: {e}")
            self._client = None
            return False

    async def _disconnect(self):
        """Close IMAP connection."""
        if self._client:
            try:
                await self._client.logout()
            except Exception as e:
                logger.warning(f"Error during IMAP logout: {e}")
            self._client = None

    async def _poll_loop(self):
        """Main polling loop."""
        while self._running:
            try:
                if not self._client:
                    if not await self._connect():
                        await asyncio.sleep(self.config.poll_interval_seconds)
                        continue

                await self._poll_once()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Poll loop error: {e}")
                await self._disconnect()

            await asyncio.sleep(self.config.poll_interval_seconds)

    async def _poll_once(self):
        """Single poll iteration."""
        try:
            # Search for messages
            search_cmd = f"UID SEARCH {self.config.search_criteria}"
            result = await self._client.uid(search_cmd)

            if result.result != "OK":
                logger.warning(f"SEARCH failed: {result}")
                return

            uids = result.lines[0].decode().split() if result.lines[0] else []

            if not uids:
                logger.debug("No new messages")
                return

            # Limit batch size
            uids = uids[:self.config.max_messages_per_poll]
            logger.info(f"Found {len(uids)} new message(s)")

            # Fetch each message
            for uid in uids:
                if not self._running:
                    break
                try:
                    msg = await self._fetch_message(uid.decode())
                    if msg:
                        await self.message_handler(msg)
                except Exception as e:
                    logger.error(f"Error processing message {uid}: {e}")
                    continue

        except Exception as e:
            logger.error(f"Poll error: {e}")
            raise

    async def _fetch_message(self, uid: str) -> Optional[FetchedMessage]:
        """Fetch a single message by UID."""
        try:
            # Fetch full message
            result = await self._client.uid(f"FETCH {uid} (RFC822)")

            if result.result != "OK":
                logger.warning(f"FETCH failed for {uid}: {result}")
                return None

            # Parse the response
            raw_email = None
            for line in result.lines:
                if line.startswith(b"*"):
                    # Parse FETCH response
                    parts = line.split(b" ", 3)
                    if len(parts) >= 4 and parts[2] == b"RFC822":
                        raw_email = parts[3]
                        break

            if not raw_email:
                # Try alternative parsing
                for i, line in enumerate(result.lines):
                    if b"RFC822" in line and i + 1 < len(result.lines):
                        raw_email = result.lines[i + 1]
                        break

            if not raw_email:
                logger.warning(f"Could not extract RFC822 for {uid}")
                return None

            # Parse email
            msg = email.message_from_bytes(raw_email, policy=email.policy.default)

            # Extract fields
            message_id = msg.get("Message-ID", "").strip("<>")
            in_reply_to = msg.get("In-Reply-To", "").strip("<>")
            references = msg.get("References", "")
            from_raw = msg.get("From", "")
            subject = msg.get("Subject", "")

            # Parse date
            date_str = msg.get("Date", "")
            date = self._parse_date(date_str)

            # Parse From
            from_email, from_name = self._parse_from(from_raw)

            # Extract body
            body_text, body_html = self._extract_body(msg)

            return FetchedMessage(
                uid=uid,
                message_id=message_id,
                in_reply_to=in_reply_to,
                references=references,
                from_email=from_email.lower(),
                from_name=from_name,
                subject=subject,
                date=date,
                body_text=body_text,
                body_html=body_html,
                raw=raw_email,
            )

        except Exception as e:
            logger.error(f"Error fetching message {uid}: {e}")
            return None

    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """Parse email Date header."""
        if not date_str:
            return None
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(date_str)
        except Exception:
            return None

    def _parse_from(self, from_raw: str) -> tuple[str, Optional[str]]:
        """Parse From header into email and name."""
        from email.utils import parseaddr
        name, addr = parseaddr(from_raw)
        return addr.lower(), name if name else None

    def _extract_body(self, msg: EmailMessage) -> tuple[str, Optional[str]]:
        """Extract plain text and HTML body."""
        text_body = ""
        html_body = None

        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                if ctype == "text/plain" and not text_body:
                    payload = part.get_payload(decode=True)
                    if isinstance(payload, bytes):
                        text_body = payload.decode("utf-8", errors="replace")
                    else:
                        text_body = str(payload)
                elif ctype == "text/html" and not html_body:
                    payload = part.get_payload(decode=True)
                    if isinstance(payload, bytes):
                        html_body = payload.decode("utf-8", errors="replace")
                    else:
                        html_body = str(payload)
        else:
            ctype = msg.get_content_type()
            payload = msg.get_payload(decode=True)
            if isinstance(payload, bytes):
                content = payload.decode("utf-8", errors="replace")
            else:
                content = str(payload)

            if ctype == "text/html":
                html_body = content
            else:
                text_body = content

        return text_body, html_body


def create_imap_config_from_env() -> IMAPConfig:
    """Create IMAPConfig from environment variables."""
    return IMAPConfig(
        host=os.getenv("IMAP_HOST", ""),
        port=int(os.getenv("IMAP_PORT", "993")),
        username=os.getenv("IMAP_USER", ""),
        password=os.getenv("IMAP_PASSWORD", ""),
        use_ssl=os.getenv("IMAP_USE_SSL", "true").lower() == "true",
        mailbox=os.getenv("IMAP_MAILBOX", "INBOX"),
        poll_interval_seconds=int(os.getenv("IMAP_POLL_INTERVAL_SECONDS", "180")),
        max_messages_per_poll=int(os.getenv("IMAP_MAX_MESSAGES_PER_POLL", "50")),
    )