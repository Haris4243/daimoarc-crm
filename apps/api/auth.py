"""Authentication and session management for DaimoArc."""
import secrets
import hashlib
from datetime import datetime, timedelta
from typing import Optional
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.models import User, UserSession


# =============================================================================
# Password Hashing
# =============================================================================

def hash_password(password: str) -> str:
    """Hash password using PBKDF2 with SHA-256."""
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 100000)
    return f"pbkdf2_sha256$100000${salt.hex()}${key.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    """Verify password against hash."""
    try:
        parts = password_hash.split('$')
        if len(parts) != 4 or parts[0] != 'pbkdf2_sha256':
            return False
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        key = bytes.fromhex(parts[3])
        test_key = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, iterations)
        return secrets.compare_digest(key, test_key)
    except Exception:
        return False


# =============================================================================
# Session Management
# =============================================================================

def generate_session_token() -> str:
    """Generate a secure session token."""
    return secrets.token_urlsafe(48)


@dataclass
class AuthResult:
    """Result of authentication attempt."""
    success: bool
    user: Optional[User] = None
    error: Optional[str] = None
    session_token: Optional[str] = None


async def authenticate_user(
    db: AsyncSession,
    email: str,
    password: str,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    remember: bool = False,
) -> AuthResult:
    """Authenticate user and create session."""
    # Find user
    result = await db.execute(
        select(User).where(User.email == email.lower(), User.is_deleted == False)
    )
    user = result.scalar_one_or_none()

    if not user:
        return AuthResult(success=False, error="Invalid email or password")

    if not user.is_active:
        return AuthResult(success=False, error="Account is disabled")

    # Check if account is locked
    if user.locked_until and user.locked_until > datetime.utcnow():
        return AuthResult(success=False, error="Account temporarily locked. Try again later.")

    # Verify password
    if not verify_password(password, user.password_hash):
        # Increment failed attempts
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= 5:
            user.locked_until = datetime.utcnow() + timedelta(minutes=15)
        await db.commit()
        return AuthResult(success=False, error="Invalid email or password")

    # Reset failed attempts on success
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = datetime.utcnow()

    # Create session
    session_token = generate_session_token()
    expires_delta = timedelta(days=30 if remember else 1)
    user_session = UserSession(
        user_id=user.user_id,
        session_token=session_token,
        expires_at=datetime.utcnow() + expires_delta,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(user_session)
    await db.commit()

    return AuthResult(success=True, user=user, session_token=session_token)


async def get_user_from_session(db: AsyncSession, session_token: str) -> Optional[User]:
    """Get user from session token."""
    result = await db.execute(
        select(UserSession)
        .where(UserSession.session_token == session_token)
        .where(UserSession.expires_at > datetime.utcnow())
        .where(UserSession.is_revoked == False)
    )
    user_session = result.scalar_one_or_none()

    if not user_session:
        return None

    result = await db.execute(
        select(User).where(User._id == user_session.user_id, User.is_deleted == False, User.is_active == True)
    )
    return result.scalar_one_or_none()


async def revoke_session(db: AsyncSession, session_token: str) -> bool:
    """Revoke a session (logout)."""
    result = await db.execute(
        select(UserSession).where(UserSession.session_token == session_token)
    )
    user_session = result.scalar_one_or_none()

    if user_session:
        user_session.is_revoked = True
        await db.commit()
        return True
    return False


async def revoke_all_user_sessions(db: AsyncSession, user_id: str) -> int:
    """Revoke all sessions for a user."""
    result = await db.execute(
        select(UserSession).where(UserSession.user_id == user_id, UserSession.is_revoked == False)
    )
    sessions = result.scalars().all()

    for session in sessions:
        session.is_revoked = True

    await db.commit()
    return len(sessions)


async def cleanup_expired_sessions(db: AsyncSession) -> int:
    """Remove expired sessions."""
    from sqlalchemy import delete
    result = await db.execute(
        delete(UserSession).where(UserSession.expires_at <= datetime.utcnow())
    )
    await db.commit()
    return result.rowcount


async def create_user(
    db: AsyncSession,
    email: str,
    password: str,
    full_name: str,
    is_admin: bool = False,
) -> User:
    """Create a new user."""
    user = User(
        email=email.lower(),
        password_hash=hash_password(password),
        full_name=full_name,
        is_admin=is_admin,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    """Get user by email."""
    result = await db.execute(
        select(User).where(User.email == email.lower(), User.is_deleted == False)
    )
    return result.scalar_one_or_none()


async def update_password(db: AsyncSession, user_id: str, new_password: str) -> bool:
    """Update user password."""
    result = await db.execute(select(User).where(User.id == user_id, User.is_deleted == False))
    user = result.scalar_one_or_none()

    if not user:
        return False

    user.password_hash = hash_password(new_password)
    await db.commit()
    return True