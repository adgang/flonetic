from typing import List, Optional

from pydantic import BaseModel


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
    history: List[ChatMessage]


class SignupPayload(BaseModel):
    owner_name: str
    owner_email: str
    business_name: str
    shop_domain: str


class ActionPayload(BaseModel):
    connection_id: str
