"""Email validation API endpoints."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from apps.validator import EmailValidator, validate_email, ValidationResult


router = APIRouter(prefix="/validation", tags=["validation"])


class ValidationRequest(BaseModel):
    """Request to validate an email."""
    email: str
    business_domain: Optional[str] = None


class ValidationResponse(BaseModel):
    """Response from email validation."""
    email: str
    is_valid: bool
    confidence: int = 0
    reason: Optional[str] = None
    details: dict = Field(default_factory=dict)
    syntax_ok: bool = False
    is_disposable: bool = False
    is_role: bool = False
    mx_found: bool = False
    domain_matches_site: bool = False
    verification_status: str = "unknown"

    class Config:
        from_attributes = True


class BulkValidationRequest(BaseModel):
    """Request to validate multiple emails."""
    emails: List[ValidationRequest]


class BulkValidationResponse(BaseModel):
    """Response from bulk validation."""
    results: List[ValidationResponse]


@router.post("/validate", response_model=ValidationResponse)
async def validate_email_endpoint(request: ValidationRequest):
    """Validate a single email address with confidence scoring."""
    validator = EmailValidator()
    try:
        result = await validator.validate(request.email, request.business_domain)
        return ValidationResponse(
            email=result.email,
            is_valid=result.is_valid,
            confidence=result.confidence,
            reason=result.reason,
            details=result.details,
            syntax_ok=result.syntax_ok,
            is_disposable=result.is_disposable,
            is_role=result.is_role,
            mx_found=result.mx_found,
            domain_matches_site=result.domain_matches_site,
            verification_status=result.verification_status,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await validator.close()


@router.post("/validate-bulk", response_model=BulkValidationResponse)
async def validate_emails_bulk(request: BulkValidationRequest):
    """Validate multiple email addresses."""
    validator = EmailValidator()
    try:
        results = []
        for item in request.emails:
            result = await validator.validate(item.email, item.business_domain)
            results.append(ValidationResponse(
                email=result.email,
                is_valid=result.is_valid,
                confidence=result.confidence,
                reason=result.reason,
                details=result.details,
                syntax_ok=result.syntax_ok,
                is_disposable=result.is_disposable,
                is_role=result.is_role,
                mx_found=result.mx_found,
                domain_matches_site=result.domain_matches_site,
                verification_status=result.verification_status,
            ))
        return BulkValidationResponse(results=results)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await validator.close()