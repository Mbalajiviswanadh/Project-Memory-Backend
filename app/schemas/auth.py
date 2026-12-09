from datetime import datetime

from pydantic import BaseModel, Field


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: str
    email: str


class ConnectedClientOut(BaseModel):
    id: str
    client_name: str
    redirect_host: str | None = None
    scope: str = "mcp:tools"
    kind: str = "oauth"
    created_at: datetime
    last_used_at: datetime | None = None


class ConnectOut(BaseModel):
    mcp_endpoint: str
    has_key: bool
    key_prefix: str | None = None
    mcp_url: str | None = None   # only returned once, right after generation
    clients: list[ConnectedClientOut] = []
