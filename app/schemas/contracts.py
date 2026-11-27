from pydantic import BaseModel, EmailStr, Field

class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    role: str = "candidate"

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class JobCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    company: str
    location: str = "Remote"
    description: str = Field(min_length=30)
    required_skills: list[str] = []

class JobOut(BaseModel):
    id: int
    title: str
    company: str
    location: str
    description: str
    required_skills: list[str]
