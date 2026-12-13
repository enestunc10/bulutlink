from datetime import datetime
from pydantic import BaseModel, Field


class ShortenRequest(BaseModel):
    original_url: str = Field(..., min_length=4, max_length=2048, examples=["https://www.ankara.edu.tr"])
    custom_alias: str | None = Field(
        default=None,
        min_length=3,
        max_length=24,
        pattern=r"^[a-zA-Z0-9_-]+$",
        examples=["ankara-uni"],
    )
    title: str | None = Field(default=None, max_length=120, examples=["Ankara Üniversitesi Ana Sayfa"])


class ShortURLResponse(BaseModel):
    id: int
    short_code: str
    short_url: str
    qr_url: str
    analytics_url: str
    original_url: str
    title: str | None
    click_count: int
    created_at: datetime


class WelcomeResponse(BaseModel):
    deployment_mode: str
    cloud_provider: str
    example: ShortURLResponse | None


class ClickEventResponse(BaseModel):
    id: int
    clicked_at: datetime
    ip_address: str | None
    device_type: str
    referer: str | None
    user_agent: str | None


class DailyClickStat(BaseModel):
    date: str
    clicks: int


class DeviceStat(BaseModel):
    device: str
    count: int


class LinkAnalyticsResponse(BaseModel):
    link: ShortURLResponse
    total_clicks: int
    unique_visitors: int
    daily_clicks: list[DailyClickStat]
    device_breakdown: list[DeviceStat]
    recent_clicks: list[ClickEventResponse]


class HealthResponse(BaseModel):
    status: str
    app_name: str
    deployment_mode: str
    cloud_provider: str
    instance_spec: str
    database_engine: str
    storage_dir: str
    qr_files_count: int
    storage_used_kb: float
    total_links: int
    total_clicks: int
    hostname: str
    python_version: str
    uptime_seconds: int
