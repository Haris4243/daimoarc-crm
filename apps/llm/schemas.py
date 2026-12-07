"""JSON schema definitions for LLM output validation."""
import re
import json
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field, field_validator


class MockupCopySchema(BaseModel):
    """Schema for mockup HTML generation output."""
    hero_title: str = Field(..., max_length=80)
    hero_subtitle: str = Field(..., max_length=200)
    services: list[Dict[str, str]] = Field(default_factory=list)
    testimonials: list[Dict[str, str]] = Field(default_factory=list)
    cta: str = Field(..., max_length=100)

    @field_validator('hero_title')
    @classmethod
    def validate_hero_title(cls, v):
        if len(v) > 80:
            raise ValueError('Hero title too long')
        return v


class EmailSubjectSchema(BaseModel):
    """Schema for A/B subject line generation."""
    subjects: list[str] = Field(..., min_length=1, max_length=5)

    @field_validator('subjects')
    @classmethod
    def validate_subjects(cls, v):
        for s in v:
            if len(s) > 60:
                raise ValueError(f'Subject too long: {s}')
        return v


class EmailOpenerSchema(BaseModel):
    """Schema for A/B opener generation."""
    openers: list[str] = Field(..., min_length=1, max_length=5)


class ReplyClassificationSchema(BaseModel):
    """Schema for reply classification output."""
    classification: str = Field(..., pattern="^(interested|question|not_interested|out_of_office|unsubscribe|other)$")
    confidence: int = Field(..., ge=0, le=100)
    reasoning: str
    suggested_reply_it: str = Field(default="")
    suggested_reply_en: str = Field(default="")
    extracted_info: dict = Field(default_factory=dict)


class LLMSchemaValidator:
    """Validates and repairs LLM JSON output."""

    @staticmethod
    def validate_mockup_copy(data: str) -> MockupCopySchema:
        """Validate mockup copy JSON output."""
        try:
            parsed = json.loads(data)
            return MockupCopySchema(**parsed)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON: {e}")
        except Exception as e:
            raise ValueError(f"Schema validation failed: {e}")

    @staticmethod
    def validate_email_subject(data: str) -> EmailSubjectSchema:
        """Validate email subject JSON output."""
        try:
            parsed = json.loads(data)
            return EmailSubjectSchema(**parsed)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON: {e}")
        except Exception as e:
            raise ValueError(f"Schema validation failed: {e}")

    @staticmethod
    def validate_email_opener(data: str) -> EmailOpenerSchema:
        """Validate email opener JSON output."""
        try:
            parsed = json.loads(data)
            return EmailOpenerSchema(**parsed)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON: {e}")
        except Exception as e:
            raise ValueError(f"Schema validation failed: {e}")

    @staticmethod
    def validate_reply_classification(data: str) -> ReplyClassificationSchema:
        """Validate reply classification JSON output."""
        try:
            parsed = json.loads(data)
            return ReplyClassificationSchema(**parsed)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON: {e}")
        except Exception as e:
            raise ValueError(f"Schema validation failed: {e}")

    @staticmethod
    def repair_json(text: str) -> str:
        """Attempt to repair common JSON formatting issues."""
        # Remove markdown code blocks
        text = re.sub(r'^```(?:json)?\s*', '', text.strip())
        text = re.sub(r'\s*```$', '', text.strip())

        # Remove trailing commas
        text = re.sub(r',\s*}', '}', text)
        text = re.sub(r',\s*]', ']', text)

        # Fix missing quotes on keys
        text = re.sub(r'(\{|\,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', text)

        return text


# Alias for backwards compatibility
SchemaValidator = LLMSchemaValidator