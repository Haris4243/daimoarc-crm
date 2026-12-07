"""Unsubscribe API endpoint."""
import logging
from typing import Optional

from fastapi import APIRouter, Request, HTTPException, Depends, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.database import get_db
from apps.api.models.suppression_list import SuppressionList
from apps.api.models.outbound_messages import OutboundMessage, MessageStatus
from apps.api.models.inbound_messages import InboundMessage
from apps.api.models.companies import Company
from apps.email.unsubscribe import validate_unsubscribe_token, UnsubscribeToken

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/unsubscribe", tags=["unsubscribe"])


# Italian confirmation page
UNSUBSCRIBE_CONFIRMATION_HTML = """
<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Disiscrizione confermata - DaimoArc</title>
    <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-gray-50 min-h-screen flex items-center justify-center py-12">
    <div class="max-w-md w-full mx-4 bg-white rounded-xl shadow-sm border border-gray-200 p-8">
        <div class="text-center mb-6">
            <svg class="mx-auto h-16 w-16 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"></path>
            </svg>
            <h1 class="mt-4 text-2xl font-bold text-gray-900">Disiscrizione completata</h1>
            <p class="mt-2 text-gray-600">La sua email è stata rimossa dalle nostre comunicazioni.</p>
        </div>

        <div class="bg-gray-50 rounded-lg p-4 mb-6">
            <p class="text-sm text-gray-600">
                <strong>Email:</strong> {email}<br>
                <strong>Data:</strong> {date}
            </p>
        </div>

        <div class="text-center text-sm text-gray-500">
            <p>Non riceverà più email da Haris | DaimoArc.</p>
            <p class="mt-2">Se ha domande, può rispondere a contact@daimoarc.com</p>
        </div>

        <div class="mt-6 pt-4 border-t border-gray-200 text-center">
            <a href="https://daimoarc.com" class="text-blue-600 hover:text-blue-800 text-sm">
                Visita DaimoArc.com
            </a>
        </div>
    </div>
</body>
</html>
"""

# Already unsubscribed page
ALREADY_UNSUBSCRIBED_HTML = """
<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Già disiscritto - DaimoArc</title>
    <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-gray-50 min-h-screen flex items-center justify-center py-12">
    <div class="max-w-md w-full mx-4 bg-white rounded-xl shadow-sm border border-gray-200 p-8">
        <div class="text-center mb-6">
            <svg class="mx-auto h-16 w-16 text-blue-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path>
            </svg>
            <h1 class="mt-4 text-2xl font-bold text-gray-900">Già disiscritto</h1>
            <p class="mt-2 text-gray-600">Questa email era già nella lista di soppressione.</p>
        </div>

        <div class="bg-gray-50 rounded-lg p-4 mb-6">
            <p class="text-sm text-gray-600">
                <strong>Email:</strong> {email}
            </p>
        </div>

        <div class="text-center text-sm text-gray-500">
            <p>Non riceverà email da Haris | DaimoArc.</p>
        </div>
    </div>
</body>
</html>
"""

# Invalid/expired token page
INVALID_TOKEN_HTML = """
<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Link non valido - DaimoArc</title>
    <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-gray-50 min-h-screen flex items-center justify-center py-12">
    <div class="max-w-md w-full mx-4 bg-white rounded-xl shadow-sm border border-gray-200 p-8">
        <div class="text-center mb-6">
            <svg class="mx-auto h-16 w-16 text-red-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
            </svg>
            <h1 class="mt-4 text-2xl font-bold text-gray-900">Link non valido o scaduto</h1>
            <p class="mt-2 text-gray-600">Il link di disiscrizione non è più valido.</p>
        </div>

        <div class="text-center text-sm text-gray-500">
            <p class="mb-2">Possibili cause:</p>
            <ul class="list-disc list-inside text-left max-w-xs mx-auto text-gray-600">
                <li>Il link è scaduto (validità 30 giorni)</li>
                <li>Il link è stato già utilizzato</li>
                <li>Il link è stato manomesso</li>
            </ul>
            <p class="mt-4">Per disiscriversi, contatti direttamente: contact@daimoarc.com</p>
        </div>
    </div>
</body>
</html>
"""


@router.get("/{token}", response_class=HTMLResponse)
async def unsubscribe(
    token: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle unsubscribe request via signed token.

    GET /unsubscribe/{token}
    """
    # Validate token
    result: UnsubscribeToken = validate_unsubscribe_token(token)

    if not result.valid:
        logger.warning(f"Invalid unsubscribe token: {result.error}")
        return HTMLResponse(
            content=INVALID_TOKEN_HTML,
            status_code=400,
        )

    email = result.email.lower()
    entity_id = result.entity_id

    # Check if already suppressed
    existing = await db.execute(
        select(SuppressionList).where(SuppressionList.email == email)
    )
    existing_entry = existing.scalar_one_or_none()

    from datetime import datetime

    if existing_entry:
        # Already unsubscribed
        logger.info(f"Unsubscribe: {email} already in suppression list")
        return HTMLResponse(
            content=ALREADY_UNSUBSCRIBED_HTML.format(email=email),
            status_code=200,
        )

    # Add to suppression list
    suppression = SuppressionList(
        email=email,
        reason="unsubscribe",
        source_message_id=None,
        company_id=entity_id if entity_id else None,
    )
    db.add(suppression)

    # Cancel pending outbound messages for this contact/company
    await db.execute(
        update(OutboundMessage)
        .where(
            OutboundMessage.company_id == entity_id,
            OutboundMessage.status.in_([
                MessageStatus.DRAFT,
                MessageStatus.AWAITING_APPROVAL,
                MessageStatus.APPROVED,
                MessageStatus.QUEUED,
            ])
        )
        .values(status=MessageStatus.CANCELLED)
    )

    # Log inbound message for tracking
    inbound = InboundMessage(
        from_email=email,
        subject="Unsubscribe request",
        body_text="User clicked unsubscribe link",
        classification="unsubscribe",
        matched_company_id=entity_id if entity_id else None,
        handled=True,
    )
    db.add(inbound)

    # Update company status if exists
    if entity_id:
        company = await db.get(Company, entity_id)
        if company:
            company.status = "unsubscribed"

    await db.commit()

    logger.info(f"Unsubscribe successful: {email} (entity: {entity_id})")

    # Return confirmation page
    date_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    return HTMLResponse(
        content=UNSUBSCRIBE_CONFIRMATION_HTML.format(email=email, date=date_str),
        status_code=200,
    )


@router.post("/{token}")
async def unsubscribe_post(
    token: str,
    db: AsyncSession = Depends(get_db),
):
    """
    Handle POST unsubscribe (for one-click unsubscribe per RFC 8058).

    POST /unsubscribe/{token}
    """
    return await unsubscribe(token, db)