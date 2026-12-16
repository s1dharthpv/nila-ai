"""Server-side voice: one fixed voice for Nila in every browser, with the browser's own voice as the fallback.

Nila's reply text is posted to a speech endpoint the administrator configures (the OpenAI-style `POST <base>/audio/speech`, which many
hosted and self-hosted servers offer) and the audio is played by the browser, which any browser can do. Nothing here is required:
with no endpoint, or on any failure, the answer is `{"mode": "browser"}` and the orb speaks with the browser's voice as before.

Rules that protect people:
- Only text she is about to say is sent (a short reply, never rows), and only when the role may use voice.
- A role limited to local models, or with fields withheld from models, only gets a Local voice: a cloud voice would send the very
  text those rules exist to keep home.
- The request is logged as a Speech row (text and length, never the key), counted against an optional monthly character cap.
- Provider errors are reduced to a safe message; the key and the provider's text are never shown.
"""

import base64
import hashlib
from dataclasses import dataclass

import frappe
import requests
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, get_first_day, nowdate

from nila_ai.llm import ssrf
from nila_ai.llm.types import LLMError

MAX_CHARS = 400
MAX_AUDIO_BYTES = 2_000_000
CLIP_DAYS = 14
TIMEOUT = 20
MIME = {
	"mp3": "audio/mpeg",
	"opus": "audio/ogg",
	"wav": "audio/wav",
	"aac": "audio/aac",
	"flac": "audio/flac",
}


@dataclass
class Voice:
	base_url: str
	model: str
	voice: str
	api_key: str
	format: str
	locality: str
	monthly_cap: int


def load() -> Voice | None:
	"""The configured voice, or None when the server-side voice is off or incomplete."""
	doc = frappe.get_single("Nila Settings")
	if not doc.get("tts_enabled"):
		return None
	cfg = Voice(
		base_url=(doc.tts_base_url or "").strip().rstrip("/"),
		model=(doc.tts_model or "").strip(),
		voice=(doc.tts_voice or "").strip(),
		api_key=doc.get_password("tts_api_key", raise_exception=False) or "",
		format=doc.tts_format if doc.tts_format in MIME else "mp3",
		locality=doc.tts_locality or "Cloud",
		monthly_cap=int(doc.tts_monthly_char_cap or 0),
	)
	return cfg if cfg.base_url and cfg.model and cfg.voice else None


def configured() -> bool:
	return load() is not None


def clean(text: str) -> str:
	"""One short line: whitespace collapsed, cut at a word boundary."""
	text = " ".join(str(text or "").split())
	if len(text) <= MAX_CHARS:
		return text
	cut = text[:MAX_CHARS].rsplit(" ", 1)[0]
	return cut or text[:MAX_CHARS]


def chars_this_month() -> int:
	log = frappe.qb.DocType("Nila Log")
	row = (
		frappe.qb.from_(log)
		.select(Sum(log.chars))
		.where((log.route == "Speech") & (log.status == "OK") & (log.creation >= get_first_day(nowdate())))
		.run()
	)
	return int((row[0][0] if row and row[0] else 0) or 0)


def _fallback(reason: str) -> dict:
	return {"mode": "browser", "reason": reason}


def refusal(cfg: Voice, policy, text: str) -> str:
	"""Why a cloud voice must not be used for this person, or an empty string."""
	if cfg.locality != "Local":
		if getattr(policy, "locality", "Any") == "Local only":
			return "Your role is limited to local models, so a cloud voice is not used."
		if getattr(policy, "redactions", None):
			return "Your role withholds fields from models, so a cloud voice is not used."
	if cfg.monthly_cap and chars_this_month() + len(text) > cfg.monthly_cap:
		return "The monthly limit for the server voice has been reached."
	return ""


def _post(cfg: Voice, text: str) -> bytes:
	ssrf.validate_base_url(cfg.base_url, cfg.locality)
	headers = {"Content-Type": "application/json"}
	if cfg.api_key:
		headers["Authorization"] = f"Bearer {cfg.api_key}"
	body = {"model": cfg.model, "input": text, "voice": cfg.voice, "response_format": cfg.format}
	try:
		response = requests.post(
			f"{cfg.base_url}/audio/speech",
			headers=headers,
			json=body,
			timeout=TIMEOUT,
			stream=True,
			allow_redirects=False,
		)
	except requests.exceptions.Timeout:
		raise LLMError("timeout", "The voice service did not answer in time.")
	except requests.exceptions.RequestException:
		raise LLMError("server", "Could not reach the voice service.")
	try:
		chunks, total = [], 0
		for chunk in response.iter_content(65536):
			total += len(chunk)
			if total > MAX_AUDIO_BYTES:
				raise LLMError("bad_response", "The voice audio was too large.")
			chunks.append(chunk)
	finally:
		response.close()
	status = response.status_code
	if 300 <= status < 400:
		raise LLMError(
			"config", "The voice service redirected the request. Redirects are not followed.", status
		)
	if status in (401, 403):
		raise LLMError(
			"auth", "The voice service refused the key.", status
		)  # never echo its text: it may repeat the key
	if status == 429:
		raise LLMError("rate_limit", "The voice service is busy.", status)
	if status >= 400:
		raise LLMError(
			"server" if status >= 500 else "bad_response",
			f"The voice service returned HTTP {status}.",
			status,
		)
	kind = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
	if not (kind.startswith("audio/") or kind == "application/octet-stream"):
		raise LLMError("bad_response", "The voice service did not return audio.", status)
	audio = b"".join(chunks)
	if not audio:
		raise LLMError("bad_response", "The voice service returned no audio.", status)
	return audio


def _clip_key(cfg: Voice, text: str) -> str:
	return hashlib.sha256(
		"|".join([cfg.base_url, cfg.model, cfg.voice, cfg.format, text]).encode()
	).hexdigest()


def _log(text: str, status: str, reason: str = "") -> None:
	from nila_ai.brain import runtime

	runtime.write_log(frappe.session.user, text, "Speech", status, reason=reason, chars=len(text))


def synthesize(text: str, policy) -> dict:
	"""Audio for this text, or `{"mode": "browser"}` telling the orb to use the browser's voice."""
	cfg = load()
	if cfg is None:
		return _fallback("No server voice is set up.")
	text = clean(text)
	if not text:
		return {"mode": "none"}
	why = refusal(cfg, policy, text)
	if why:
		return _fallback(why)
	key = _clip_key(cfg, text)
	clip = frappe.db.get_value("Nila Voice Clip", key, ["audio", "mime"], as_dict=True)
	if clip:
		return {"mode": "server", "mime": clip.mime, "audio": clip.audio, "cached": True}
	try:
		audio = _post(cfg, text)
	except LLMError as e:
		_log(text, "Error", e.kind)
		return _fallback("The server voice is not available right now.")
	encoded = base64.b64encode(audio).decode()
	mime = MIME[cfg.format]
	try:
		frappe.get_doc(
			{
				"doctype": "Nila Voice Clip",
				"clip_key": key,
				"mime": mime,
				"chars": len(text),
				"audio": encoded,
			}
		).insert(ignore_permissions=True)
	except frappe.DuplicateEntryError:
		pass  # a concurrent request stored the same clip first
	_log(text, "OK")
	return {"mode": "server", "mime": mime, "audio": encoded, "cached": False}


def purge_clips() -> None:
	table = frappe.qb.DocType("Nila Voice Clip")
	frappe.qb.from_(table).delete().where(table.creation < add_days(nowdate(), -CLIP_DAYS)).run()
