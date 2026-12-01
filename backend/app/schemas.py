from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    error: str


class HealthResponse(BaseModel):
    status: str
    hostname: str
    ip: str
    db_reachable: bool


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str


class AuthActionResponse(BaseModel):
    message: str
    user: UserSummary


class MessageResponse(BaseModel):
    message: str


class FeedbackCreate(BaseModel):
    course_code: str = Field(..., min_length=2, max_length=32)
    rating: int = Field(..., ge=1, le=5)
    feedback_text: str = Field(..., min_length=1, max_length=5000)


class FeedbackItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_code: str
    rating: int
    feedback_text: str
    created_at: datetime


class FeedbackListResponse(BaseModel):
    feedback: list[FeedbackItem]