from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class AnnotationType(str, Enum):
    EQUATION = "equation"
    TEXT = "text"
    HIGHLIGHT = "highlight"
    UNDERLINE = "underline"
    ARROW = "arrow"
    CIRCLE = "circle"
    DIAGRAM = "diagram"


class WordTimestamp(BaseModel):
    start: float
    end: float
    word: str


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    words: List[WordTimestamp] = Field(default_factory=list)


class AnnotationItem(BaseModel):
    id: str
    type: AnnotationType
    content: str = ""
    # Normalized coordinates (0 to 100 percentage of the stage)
    x: float = Field(..., ge=0, le=100)
    y: float = Field(..., ge=0, le=100)
    width: Optional[float] = Field(default=20.0, ge=0, le=100)
    height: Optional[float] = Field(default=6.0, ge=0, le=100)
    # Optional end coordinates for arrows / lines
    x2: Optional[float] = Field(default=None, ge=0, le=100)
    y2: Optional[float] = Field(default=None, ge=0, le=100)
    # Timing in seconds
    startTime: float = Field(..., ge=0)
    endTime: float = Field(..., ge=0)
    # Styling
    color: str = "#1d4ed8"
    fontSize: float = Field(default=22.0, ge=10, le=72)
    strokeWidth: float = Field(default=3.0, ge=1, le=20)
    stepLabel: Optional[str] = None


class ProcessResponse(BaseModel):
    job_id: str
    image_url: str
    audio_url: str
    image_width: int
    image_height: int
    audio_duration: float
    transcript: List[TranscriptSegment]
    full_transcript: str
    annotations: List[AnnotationItem]
    layout_notes: str = ""


class ExportRequest(BaseModel):
    job_id: str
    annotations: List[AnnotationItem]
    fps: int = Field(default=20, ge=10, le=30)


class ExportResponse(BaseModel):
    video_url: str
    duration: float
    file_size_bytes: int


class SettingsRequest(BaseModel):
    provider: str = Field(default="gemini") # "gemini" or "groq"
    api_key: str
    model_name: Optional[str] = None


class SettingsResponse(BaseModel):
    gemini_configured: bool
    groq_configured: bool
    active_provider: str
    message: str


class ValidateKeyRequest(BaseModel):
    provider: str = Field(default="gemini")
    api_key: str


class ValidateKeyResponse(BaseModel):
    valid: bool
    provider: str
    message: str
