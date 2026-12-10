import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def normalize_name(self):
        if self.first_name and self.last_name:
            self.first_name = self.first_name.strip()
            self.last_name = self.last_name.strip()
            self.full_name = f"{self.first_name} {self.last_name}"
        elif self.full_name:
            parts = self.full_name.strip().split(maxsplit=1)
            if len(parts) < 2:
                raise ValueError("Enter both first and last name")
            self.first_name, self.last_name = parts
            self.full_name = f"{self.first_name} {self.last_name}"
        else:
            raise ValueError("Enter both first and last name")
        if not self.first_name or not self.last_name:
            raise ValueError("First and last name are required")
        return self


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    kyc_status: str
    kyc_tier: int
    first_name: str | None = None
    last_name: str | None = None
    email_verified: bool = False
    country_code: str | None = None
    phone_number: str | None = None
    expected_salary_day: int | None = None

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EmailRequest(BaseModel):
    email: EmailStr


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)
