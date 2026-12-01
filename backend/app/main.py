from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import errors as pg_errors

from app.config import (
    API_PORT,
    APP_HOSTNAME,
    AUTH_COOKIE_NAME,
    COOKIE_SECURE,
    HOST_IP,
    JWT_EXPIRE_MINUTES,
)
from app.database import db_cursor, init_db, is_db_reachable
from app.deps import get_current_user, require_admin
from app.schemas import (
    AuthActionResponse,
    ChangePasswordRequest,
    FeedbackCreate,
    FeedbackItem,
    FeedbackListResponse,
    HealthResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    UserSummary,
)
from app.security import (
    create_access_token,
    decrypt_text,
    encrypt_text,
    hash_password,
    verify_password,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="SafeSpeak API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        f"http://{HOST_IP}:5173",
        f"http://{HOST_IP}:{API_PORT}",
        f"https://{HOST_IP}",
        f"https://{APP_HOSTNAME}",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse(status_code=exc.status_code, content={"error": message})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    first_err = (
        exc.errors()[0].get("msg", "Invalid request payload.")
        if exc.errors()
        else "Invalid request payload."
    )
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"error": first_err},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "Internal server error."},
    )


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )


def _clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


def _row_to_feedback(row: Any) -> FeedbackItem:
    data = dict(row)
    try:
        data["feedback_text"] = decrypt_text(data["feedback_text"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to decrypt feedback record.",
        ) from exc
    return FeedbackItem(**data)


@app.get("/api/v1/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    return HealthResponse(
        status="ok",
        hostname=APP_HOSTNAME,
        ip=HOST_IP,
        db_reachable=is_db_reachable(),
    )


@app.post(
    "/api/v1/auth/register",
    response_model=AuthActionResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: RegisterRequest) -> AuthActionResponse:
    normalized_username = payload.username.strip()
    hashed = hash_password(payload.password)

    try:
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (username, password_hash, role)
                VALUES (%s, %s, 'user')
                RETURNING id, username, role
                """,
                (normalized_username, hashed),
            )
            created_user = cur.fetchone()
    except pg_errors.UniqueViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already exists.",
        ) from exc

    return AuthActionResponse(
        message="Account registered successfully.",
        user=UserSummary(**dict(created_user)),
    )


@app.post("/api/v1/auth/login", response_model=AuthActionResponse)
def login(payload: LoginRequest, response: Response) -> AuthActionResponse:
    normalized_username = payload.username.strip()

    with db_cursor() as cur:
        cur.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = %s",
            (normalized_username,),
        )
        user = cur.fetchone()

    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    user_data = {
        "id": user["id"],
        "username": user["username"],
        "role": user["role"],
    }
    token = create_access_token(subject=str(user_data["id"]), role=user_data["role"])
    _set_auth_cookie(response, token)

    return AuthActionResponse(
        message="Logged in successfully.",
        user=UserSummary(**user_data),
    )


@app.get("/api/v1/auth/me", response_model=UserSummary)
def me(current_user: dict[str, Any] = Depends(get_current_user)) -> UserSummary:
    return UserSummary(**current_user)


@app.post("/api/v1/auth/change-password", response_model=MessageResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> MessageResponse:
    with db_cursor() as cur:
        cur.execute(
            "SELECT password_hash FROM users WHERE id = %s",
            (current_user["id"],),
        )
        row = cur.fetchone()

    if not row or not verify_password(payload.old_password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    new_hash = hash_password(payload.new_password)
    with db_cursor() as cur:
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (new_hash, current_user["id"]),
        )

    return MessageResponse(message="Password updated successfully.")


@app.post("/api/v1/auth/logout", response_model=MessageResponse)
def logout(response: Response) -> MessageResponse:
    _clear_auth_cookie(response)
    return MessageResponse(message="Logged out successfully.")


@app.get("/api/v1/feedback", response_model=FeedbackListResponse)
def list_feedback(
    _current_user: dict[str, Any] = Depends(get_current_user),
) -> FeedbackListResponse:
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT id, course_code, rating, feedback_text, created_at
            FROM feedback
            ORDER BY created_at DESC, id DESC
            """
        )
        rows = cur.fetchall()

    return FeedbackListResponse(feedback=[_row_to_feedback(row) for row in rows])


@app.post(
    "/api/v1/feedback",
    response_model=FeedbackItem,
    status_code=status.HTTP_201_CREATED,
)
def create_feedback(
    payload: FeedbackCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> FeedbackItem:
    encrypted_text = encrypt_text(payload.feedback_text)

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO feedback (user_id, course_code, rating, feedback_text)
            VALUES (%s, %s, %s, %s)
            RETURNING id, course_code, rating, feedback_text, created_at
            """,
            (
                current_user["id"],
                payload.course_code.strip().upper(),
                payload.rating,
                encrypted_text,
            ),
        )
        created = cur.fetchone()

    return _row_to_feedback(created)


@app.delete("/api/v1/feedback/{feedback_id}", response_model=MessageResponse)
def delete_feedback(
    feedback_id: int,
    _admin: dict[str, Any] = Depends(require_admin),
) -> MessageResponse:
    with db_cursor() as cur:
        cur.execute(
            "DELETE FROM feedback WHERE id = %s RETURNING id",
            (feedback_id,),
        )
        deleted = cur.fetchone()

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feedback item not found.",
        )

    return MessageResponse(message="Feedback deleted successfully.")