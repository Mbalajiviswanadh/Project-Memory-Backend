from pydantic import BaseModel, Field


class ClientRegistrationIn(BaseModel):
    client_name: str | None = Field(default=None, max_length=255)
    redirect_uris: list[str] = Field(min_length=1)
    grant_types: list[str] | None = None
    response_types: list[str] | None = None
    token_endpoint_auth_method: str = "none"
    client_uri: str | None = Field(default=None, max_length=500)


class ClientRegistrationOut(BaseModel):
    client_id: str
    client_name: str
    redirect_uris: list[str]
    grant_types: list[str]
    response_types: list[str]
    token_endpoint_auth_method: str
    client_id_issued_at: int
