"""Mockup data models."""
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from uuid import uuid4
from enum import Enum


class MockupStatus(str, Enum):
    """Mockup lifecycle status."""
    DRAFT = "draft"
    GENERATED = "generated"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ApprovalStatus(str, Enum):
    """Mockup approval status."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CHANGES_REQUESTED = "changes_requested"


@dataclass
class MockupVariant:
    """A variant of a mockup for A/B testing."""
    variant_id: str
    mockup_id: str
    name: str  # A, B, etc.
    html_path: str
    changes: Dict[str, Any] = field(default_factory=dict)  # What changed from base
    created_at: datetime = field(default_factory=datetime.utcnow)
    is_winner: bool = False


@dataclass
class MockupApproval:
    """Mockup approval workflow record."""
    approval_id: str
    mockup_id: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_by: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    feedback: Optional[str] = None
    requested_changes: List[str] = field(default_factory=list)


@dataclass
class MockupGenerationRequest:
    """Request to generate a mockup."""
    company_id: str
    template_niche: Optional[str] = None
    variant_count: int = 1
    customizations: Dict[str, Any] = field(default_factory=dict)


# Utility functions
def create_variants(base_mockup_path: str, variant_count: int = 2) -> List[MockupVariant]:
    """Create A/B test variants from base mockup."""
    variants = []
    for i in range(variant_count):
        variant_id = str(uuid4())
        # Simple variant: just different color schemes or layouts
        variant = MockupVariant(
            variant_id=variant_id,
            mockup_id="",  # Will be set by caller
            name=chr(65 + i),  # A, B, C...
            html_path=base_mockup_path,
            changes={"variant": chr(65 + i)}
        )
        variants.append(variant)
    return variants


def start_approval_process(mockup_id: str, requested_by: str) -> MockupApproval:
    """Start mockup approval workflow."""
    return MockupApproval(
        approval_id=str(uuid4()),
        mockup_id=mockup_id,
        status=ApprovalStatus.PENDING,
        requested_by=requested_by
    )


def approve_mockup(approval: MockupApproval, reviewer: str, feedback: Optional[str] = None) -> MockupApproval:
    """Approve a mockup."""
    approval.status = ApprovalStatus.APPROVED
    approval.reviewed_by = reviewer
    approval.reviewed_at = datetime.utcnow()
    approval.feedback = feedback
    return approval


def reject_mockup(approval: MockupApproval, reviewer: str, feedback: str, requested_changes: List[str] = None) -> MockupApproval:
    """Reject a mockup with feedback."""
    approval.status = ApprovalStatus.CHANGES_REQUESTED if requested_changes else ApprovalStatus.REJECTED
    approval.reviewed_by = reviewer
    approval.reviewed_at = datetime.utcnow()
    approval.feedback = feedback
    approval.requested_changes = requested_changes or []
    return approval