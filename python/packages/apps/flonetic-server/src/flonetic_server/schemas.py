import re
from typing import List, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator


class ModePayload(BaseModel):
    simulate: bool
    fivetran_api_key: Optional[str] = None
    fivetran_api_secret: Optional[str] = None
    gemini_api_key: Optional[str] = None


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatPayload(BaseModel):
    message: str
    history: List[ChatMessage] = Field(default_factory=list)
    session_id: Optional[str] = None
    user_id: Optional[str] = None


class SignupPayload(BaseModel):
    owner_name: str = Field(min_length=1, max_length=120)
    owner_email: str = Field(min_length=3, max_length=254)
    business_name: str = Field(min_length=1, max_length=160)
    shop_domain: str = Field(min_length=3, max_length=253)
    store_name: Optional[str] = Field(default=None, max_length=160)
    store_region: Optional[str] = Field(default=None, max_length=80)
    tenant_id: Optional[str] = Field(default=None, max_length=80)

    @field_validator("owner_name", "business_name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        stripped = " ".join(value.strip().split())
        if not stripped:
            raise ValueError("field must not be blank")
        return stripped

    @field_validator("store_name", "store_region")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = " ".join(value.strip().split())
        return stripped or None

    @field_validator("owner_email")
    @classmethod
    def normalize_owner_email(cls, value: str) -> str:
        email = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("owner_email must be a valid email address")
        return email

    @field_validator("shop_domain")
    @classmethod
    def normalize_shop_domain(cls, value: str) -> str:
        domain = value.strip().lower()
        parsed = urlparse(domain if "://" in domain else f"https://{domain}")
        host = (parsed.netloc or parsed.path).split("/")[0].split(":")[0].strip(".")
        if not host:
            raise ValueError("shop_domain must include a store domain")
        if len(host) > 253 or "." not in host:
            raise ValueError("shop_domain must be a valid store domain, for example acme.myshopify.com")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host):
            raise ValueError("shop_domain may only contain letters, numbers, dots, and hyphens")
        return host

    @field_validator("tenant_id")
    @classmethod
    def normalize_tenant_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        tenant_id = value.strip().lower()
        if not tenant_id:
            return None
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?", tenant_id):
            raise ValueError("tenant_id may only contain lowercase letters, numbers, and hyphens")
        return tenant_id


class ActionPayload(BaseModel):
    connection_id: str
