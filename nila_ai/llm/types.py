"""Vendor-neutral types. Adapters translate to and from these, so nothing else in Nila sees a vendor shape."""

from __future__ import annotations

from dataclasses import dataclass, field


class LLMError(Exception):
	"""A provider failure. kind is one of: auth, rate_limit, timeout, server, bad_response, blocked, config."""

	def __init__(self, kind: str, message: str, status: int = 0):
		super().__init__(message)
		self.kind = kind
		self.status = status


@dataclass
class ToolSpec:
	name: str
	description: str
	schema: dict  # JSON schema object: {"type": "object", "properties": {...}, "required": [...]}


@dataclass
class ToolCall:
	id: str
	name: str
	arguments: dict = field(default_factory=dict)
	valid: bool = True  # False when the model sent arguments that were not a JSON object
	raw: str = ""


@dataclass
class Message:
	role: str  # "user", "assistant" or "tool"
	content: str = ""
	tool_calls: list[ToolCall] = field(default_factory=list)
	tool_call_id: str | None = None
	name: str | None = None


@dataclass
class LLMRequest:
	system: str
	messages: list[Message]
	tools: list[ToolSpec] = field(default_factory=list)
	max_output_tokens: int = 700
	temperature: float = 0.0
	timeout: int = 0  # 0 uses the provider's own timeout
	wire: dict | None = None  # the request body actually sent, set by the client for the flight recorder


@dataclass
class LLMResult:
	text: str = ""
	tool_calls: list[ToolCall] = field(default_factory=list)
	stop: str = "end"  # "end", "tool_use" or "length"
	tokens_in: int = 0
	tokens_out: int = 0
	provider: str = ""
	model: str = ""
	latency_ms: int = 0
	tool_mode: str = ""  # "native" or "json": how tools were actually offered


@dataclass
class ProviderConfig:
	name: str
	adapter: str
	base_url: str
	model: str
	api_key: str = field(default="", repr=False)  # never printed or logged
	api_version: str = ""
	tool_mode: str = "auto"
	detected_tool_mode: str = ""
	locality: str = "Cloud"
	timeout: int = 30
	max_output_tokens: int = 700
	temperature: float = 0.0
	max_tokens_param: str = "max_tokens"
	price_in: float = 0.0
	price_out: float = 0.0

	@classmethod
	def from_doc(cls, doc) -> ProviderConfig:
		return cls(
			name=doc.name,
			adapter=doc.adapter or "openai_compatible",
			base_url=doc.base_url or "",
			model=doc.model or "",
			api_key=doc.get_password("api_key", raise_exception=False) or "",
			api_version=doc.api_version or "",
			tool_mode=doc.tool_mode or "auto",
			detected_tool_mode=doc.detected_tool_mode or "",
			locality=doc.locality or "Cloud",
			timeout=int(doc.timeout_seconds or 30),
			max_output_tokens=int(doc.max_output_tokens or 700),
			temperature=float(doc.temperature or 0),
			max_tokens_param=doc.max_tokens_param or "max_tokens",
			price_in=float(doc.price_in_per_million or 0),
			price_out=float(doc.price_out_per_million or 0),
		)

	def cost(self, tokens_in: int, tokens_out: int) -> float:
		return round((tokens_in * self.price_in + tokens_out * self.price_out) / 1_000_000, 6)
