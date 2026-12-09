from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services.auth_service import user_id_from_credential

_bearer = HTTPBearer(auto_error=False)


async def current_user_id(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    user_id = await user_id_from_credential(creds.credentials) if creds else None
    if not user_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue")
    return user_id
