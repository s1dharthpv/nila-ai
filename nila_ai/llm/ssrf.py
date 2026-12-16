"""Guard for admin-entered provider addresses, so a provider record cannot be used to reach internal services.

Known limit: the address is resolved here and again when the request is sent, so a hostile DNS server could change
its answer in between (DNS rebinding). Redirects are refused in the HTTP layer, which closes the easier route.
"""

import ipaddress
import socket
from urllib.parse import urlparse

from nila_ai.llm.types import LLMError


def validate_base_url(url: str, locality: str = "Cloud") -> None:
	parsed = urlparse((url or "").strip())
	if parsed.scheme not in ("https", "http") or not parsed.hostname:
		raise LLMError("config", "Base URL must be a full http or https address.")
	if parsed.username or parsed.password:
		raise LLMError("config", "Base URL must not contain a user name or password.")
	local = locality == "Local"
	if parsed.scheme != "https" and not local:
		raise LLMError("config", "Cloud providers must use https.")
	try:
		infos = socket.getaddrinfo(
			parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM
		)
	except socket.gaierror:
		raise LLMError("config", "The Base URL host cannot be resolved.")
	for info in infos:
		ip = ipaddress.ip_address(info[4][0].split("%")[0])
		# Never allowed, even for Local providers: cloud metadata services live on link-local addresses.
		if ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
			raise LLMError("blocked", "That address is not allowed for a model provider.")
		if not local and not ip.is_global:
			raise LLMError(
				"blocked", "Private and loopback addresses are only allowed for providers marked Local."
			)
