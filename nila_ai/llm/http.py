"""The only place Nila talks to a model endpoint. Plain HTTPS through the requests library Frappe already ships."""

import json

import requests

from nila_ai.llm.types import LLMError

MAX_BYTES = 2_000_000


def _kind(status: int) -> str:
	if status in (401, 403):
		return "auth"
	if status == 429:
		return "rate_limit"
	if status >= 500:
		return "server"
	return "bad_response"


def _detail(raw: bytes) -> str:
	try:
		data = json.loads(raw)
		err = data.get("error", data) if isinstance(data, dict) else {}
		message = err.get("message") if isinstance(err, dict) else str(err)
		return str(message or "")[:200]
	except ValueError:
		return ""


def post_json(url: str, headers: dict, body: dict, timeout: int) -> dict:
	"""POST a JSON body and return the parsed JSON reply. Errors become LLMError with a safe message (no headers, no keys)."""
	try:
		response = requests.post(
			url, headers=headers, json=body, timeout=timeout, stream=True, allow_redirects=False
		)
	except requests.exceptions.Timeout:
		raise LLMError("timeout", "The model did not answer in time.")
	except requests.exceptions.RequestException:
		raise LLMError("server", "Could not reach the model endpoint.")
	try:
		chunks, total = [], 0
		for chunk in response.iter_content(65536):
			total += len(chunk)
			if total > MAX_BYTES:
				raise LLMError("bad_response", "The model reply was too large.")
			chunks.append(chunk)
	finally:
		response.close()
	raw = b"".join(chunks)
	status = response.status_code
	if 300 <= status < 400:
		raise LLMError(
			"config", "The model endpoint redirected the request. Redirects are not followed.", status
		)
	if status >= 400:
		# Never echo provider text for auth failures: some providers repeat part of the key.
		detail = "" if status in (401, 403) else _detail(raw)
		raise LLMError(_kind(status), f"Model endpoint returned HTTP {status}. {detail}".strip(), status)
	try:
		data = json.loads(raw)
	except ValueError:
		raise LLMError("bad_response", "The model reply was not JSON.", status)
	if not isinstance(data, dict):
		raise LLMError("bad_response", "The model reply had an unexpected shape.", status)
	return data
