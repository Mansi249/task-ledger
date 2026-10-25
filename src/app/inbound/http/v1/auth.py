import os
import bcrypt
import jwt

from datetime import datetime, timedelta, timezone
from uuid import UUID

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.outbound.persistence_sqla.database import get_db
from app.outbound.persistence_sqla.uow import UnitOfWork
from app.outbound.persistence_sqla.models.user import UserModel


load_dotenv()

router = APIRouter(prefix="/auth", tags=["Authentication"])

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

bearer_scheme = HTTPBearer(auto_error=False)


# -------------------------
# Request schemas
# -------------------------

class RegisterRequest(BaseModel):
    email: str
    password: str
    full_name: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


# -------------------------
# Password utilities
# -------------------------

def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")

    # bcrypt supports passwords of at most 72 bytes.
    if len(password_bytes) > 72:
        raise ValueError("Password exceeds bcrypt's 72-byte limit.")

    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)

    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    password_bytes = plain_password.encode("utf-8")

    if len(password_bytes) > 72:
        return False

    try:
        return bcrypt.checkpw(
            password_bytes,
            hashed_password.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


# -------------------------
# JWT utilities
# -------------------------

def _get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY")

    if not secret:
        raise RuntimeError(
            "JWT_SECRET_KEY is missing from the environment configuration."
        )

    return secret


def create_access_token(user_id: UUID) -> tuple[str, int]:
    expires_in = ACCESS_TOKEN_EXPIRE_MINUTES * 60

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=expires_in)

    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": expires_at,
    }

    token = jwt.encode(
        payload,
        _get_jwt_secret(),
        algorithm=JWT_ALGORITHM,
    )

    return token, expires_in


# -------------------------
# Registration
# -------------------------

@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest):
    email = payload.email.strip().lower()

    if not email or "@" not in email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A valid email address is required.",
        )

    if not payload.password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Password cannot be empty.",
        )

    if len(payload.password.encode("utf-8")) > 72:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Password must not exceed 72 UTF-8 bytes.",
        )

    with UnitOfWork() as uow:
        existing_user = (
            uow.session.query(UserModel)
            .filter(UserModel.email == email)
            .first()
        )

        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A user with this email address already exists.",
            )

        new_user = UserModel(
            email=email,
            hashed_password=hash_password(payload.password),
            full_name=payload.full_name,
        )

        uow.session.add(new_user)
        uow.session.flush()

        return {
            "status": "success",
            "message": "User registered successfully",
            "data": {
                "user_id": str(new_user.id),
                "email": new_user.email,
            },
        }


# -------------------------
# Login
# -------------------------

@router.post("/login", status_code=status.HTTP_200_OK)
def login_user(payload: LoginRequest):
    email = payload.email.strip().lower()

    with UnitOfWork() as uow:
        user = (
            uow.session.query(UserModel)
            .filter(UserModel.email == email)
            .first()
        )

        if (
            user is None
            or not verify_password(
                payload.password,
                user.hashed_password,
            )
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        access_token, expires_in = create_access_token(user.id)

        return {
            "status": "success",
            "message": "Login successful",
            "data": {
                "access_token": access_token,
                "token_type": "bearer",
                "expires_in": expires_in,
                "user": {
                    "user_id": str(user.id),
                    "email": user.email,
                    "full_name": user.full_name,
                },
            },
        }


# -------------------------
# Current authenticated user
# -------------------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: Session = Depends(get_db),
) -> UserModel:
    """
    Validate a bearer token and retrieve the corresponding user.

    Protected endpoints will use this dependency in the next step.
    """

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            _get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
        )

        subject = payload.get("sub")

        if not subject:
            raise jwt.InvalidTokenError("Missing subject")

        user_id = UUID(subject)

    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(UserModel).filter(UserModel.id == user_id).first()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User associated with this token no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user