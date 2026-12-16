"""Authentication routes for dashboard."""
from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.database import get_db
from apps.api.auth import (
    authenticate_user,
    get_user_from_session,
    revoke_session,
    get_user_by_email,
    create_user,
)
from apps.api.models import User


def get_user_context(user: User) -> dict:
    """Build user context for templates."""
    initials = ''.join([p[0].upper() for p in user.full_name.split()[:2]])
    return {
        "name": user.full_name,
        "email": user.email,
        "initials": initials,
    }

router = APIRouter()
templates = Jinja2Templates(directory="apps/dashboard/templates")


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Get current user from session cookie."""
    session_token = request.cookies.get("session_token")
    if not session_token:
        return None
    return await get_user_from_session(db, session_token)


async def require_auth(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Require authentication - redirect to login if not authenticated."""
    user = await get_current_user(request, db)
    if not user:
        # Check if this is an HTMX request - return 401 for HTMX
        if request.headers.get("HX-Request"):
            raise HTTPException(status_code=401, detail="Not authenticated")
        # For page requests, raise redirect
        raise HTTPException(status_code=302, headers={"Location": "/login"})
    return user


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Show login page."""
    # Check if already logged in - redirect to dashboard if authenticated
    user = await get_current_user(request, db)
    if user:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "login.html", {"request": request})


@router.post("/login")
async def login(
    request: Request,
    db: AsyncSession = Depends(get_db),
    email: str = Form(...),
    password: str = Form(...),
    remember: bool = Form(False),
):
    """Handle login form submission."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    result = await authenticate_user(
        db, email, password, ip_address, user_agent, remember
    )

    if not result.success:
        # Return login page with error
        return templates.TemplateResponse(request, "login.html", {"request": request, "error": result.error}, status_code=400)

    # Create response with session cookie
    response = RedirectResponse(url="/", status_code=302)
    max_age = 30 * 24 * 60 * 60 if remember else 24 * 60 * 60
    response.set_cookie(
        key="session_token",
        value=result.session_token,
        max_age=max_age,
        httponly=True,
        secure=False,  # Set to True in production with HTTPS
        samesite="lax",
        path="/",
    )
    return response


@router.post("/logout")
async def logout(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Handle logout."""
    session_token = request.cookies.get("session_token")
    if session_token:
        await revoke_session(db, session_token)

    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("session_token", path="/")
    return response


@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    """Show registration page."""
    return templates.TemplateResponse(request, "register.html", {"request": request})


@router.post("/register")
async def register(
    request: Request,
    db: AsyncSession = Depends(get_db),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    full_name: str = Form(...),
):
    """Handle registration form submission."""
    if password != confirm_password:
        return templates.TemplateResponse(request, "register.html", {"request": request, "error": "Passwords do not match"}, status_code=400)

    if len(password) < 8:
        return templates.TemplateResponse(request, "register.html", {"request": request, "error": "Password must be at least 8 characters"}, status_code=400)

    # Check if user exists
    existing = await get_user_by_email(db, email)
    if existing:
        return templates.TemplateResponse(request, "register.html", {"request": request, "error": "Email already registered"}, status_code=400)

    # Create user
    user = await create_user(db, email, password, full_name)

    # Auto-login after registration
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    result = await authenticate_user(db, email, password, ip_address, user_agent, remember=True)

    if not result.success:
        return templates.TemplateResponse(request, "register.html", {"request": request, "error": "Registration succeeded but login failed"}, status_code=400)

    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(
        key="session_token",
        value=result.session_token,
        max_age=30 * 24 * 60 * 60,
        httponly=True,
        secure=False,
        samesite="lax",
        path="/",
    )
    return response


