"""Models for tickets (chamados), news feed and verse of the day. Mirror: frontend/src/lib/types.ts."""

from typing import List, Literal, Optional

from pydantic import AnyHttpUrl, BaseModel, Field, model_validator

Priority = Literal["baixa", "media", "alta", "urgente"]
Status = Literal["aberto", "em_atendimento", "resolvido"]


class SavedItemCreate(BaseModel):
    kind: Literal["saved", "task"] = "saved"
    message_id: Optional[str] = None
    file_id: Optional[str] = None
    title: str = Field(default="", max_length=160)
    note: str = Field(default="", max_length=1000)
    due_at: Optional[str] = None


class SavedItemUpdate(BaseModel):
    kind: Optional[Literal["saved", "task"]] = None
    title: Optional[str] = Field(default=None, max_length=160)
    note: Optional[str] = Field(default=None, max_length=1000)
    due_at: Optional[str] = None
    completed: Optional[bool] = None


class SavedItemOut(BaseModel):
    id: str
    user_id: str
    kind: Literal["saved", "task"]
    message_id: Optional[str] = None
    source_message_id: Optional[str] = None
    file_id: Optional[str] = None
    channel_id: Optional[str] = None
    title: str = ""
    note: str = ""
    due_at: Optional[str] = None
    completed: bool = False
    created_at: str
    updated_at: str


class ActivityOut(BaseModel):
    id: str
    user_id: str
    kind: Literal["mention", "dm", "reply", "ticket", "reminder", "github"]
    title: str
    body: str = ""
    actor_id: str = ""
    channel_id: Optional[str] = None
    message_id: Optional[str] = None
    ticket_id: Optional[str] = None
    read: bool = False
    created_at: str


class NotificationPreferenceIn(BaseModel):
    channel_id: str
    mode: Literal["all", "mentions", "muted"] = "all"


class PushSubscriptionIn(BaseModel):
    endpoint: AnyHttpUrl
    expirationTime: Optional[int] = None
    keys: dict[str, str]

    @model_validator(mode="after")
    def validate_subscription(self):
        if self.endpoint.scheme != "https":
            raise ValueError("O endpoint de push precisa usar HTTPS")
        host = (self.endpoint.host or "").lower().rstrip(".")
        allowed = (
            host in {"fcm.googleapis.com", "web.push.apple.com"}
            or host in {"push.services.mozilla.com"}
            or host.endswith(".push.services.mozilla.com")
            or host.endswith(".notify.windows.com")
        )
        if not allowed:
            raise ValueError("Provedor de notificações push não suportado")
        if not self.keys.get("p256dh") or not self.keys.get("auth"):
            raise ValueError("Chaves de push inválidas")
        return self


# ---------------- tickets ----------------
class TicketCategory(BaseModel):
    id: str
    name: str
    color: str


class TicketCategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=40)


class TicketCreate(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    description: str = Field(default="", max_length=4000)
    category_id: str
    priority: Priority = "media"
    location: str = Field(default="", max_length=80)


class TicketUpdate(BaseModel):
    status: Optional[Status] = None
    priority: Optional[Priority] = None
    category_id: Optional[str] = None
    assignee_id: Optional[str] = None


class TicketCommentCreate(BaseModel):
    text: str = Field(default="", max_length=4000)
    file_ids: List[str] = Field(default_factory=list, max_length=6)


class TicketEventOut(BaseModel):
    id: str
    ticket_id: str
    actor_id: str
    kind: Literal["created", "comment", "status", "assignment", "priority"]
    text: str = ""
    files: List[dict] = Field(default_factory=list)
    created_at: str


class TicketOut(BaseModel):
    id: str
    number: int
    title: str
    description: str = ""
    category_id: str
    priority: Priority
    status: Status
    location: str = ""
    requester_id: str
    assignee_id: Optional[str] = None
    created_at: str
    updated_at: str
    resolved_at: Optional[str] = None
    source_message_id: Optional[str] = None


class PeriodPoint(BaseModel):
    date: str  # YYYY-MM-DD (local to the requested tz)
    abertos: int
    resolvidos: int


class CountItem(BaseModel):
    key: str
    label: str
    count: int
    color: str


class TicketStats(BaseModel):
    start: str
    end: str
    total: int
    open_now: int
    in_progress_now: int
    resolved_in_period: int
    period: List[PeriodPoint]
    priority: List[CountItem]
    category: List[CountItem]


# ---------------- news ----------------
class NewsItem(BaseModel):
    id: str
    title: str
    summary: str
    url: str
    image: str = ""
    video: str = ""
    source: str
    region: Literal["br", "mundo"]
    lang: str
    categories: List[str]
    published_at: str
    translated: bool = False


class ArticleBlock(BaseModel):
    kind: Literal["p", "h", "li", "quote"]
    text: str


class ArticleOut(BaseModel):
    item: NewsItem
    status: Literal["full", "summary"]
    blocks: List[ArticleBlock] = []
    reading_minutes: int = 1


class NewsCategory(BaseModel):
    id: str
    label: str
    description: str


class NewsOut(BaseModel):
    items: List[NewsItem]
    categories: List[NewsCategory]
    updated_at: Optional[str] = None
    failed_sources: List[str] = []


# ---------------- verse ----------------
class VerseOut(BaseModel):
    date: str
    reference: str
    text: str
    translation: str
    source: str
    offset: int
