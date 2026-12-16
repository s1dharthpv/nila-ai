"""Optional Raven chat adapter: people message Nila in a Raven direct message and she answers in the same conversation.

Nothing here runs unless the Raven bot name is set in Nila Settings, and nothing here imports Raven: it works through the bot
document Raven gives us, so the app installs and runs without Raven. Rules:
- Direct messages to Nila's own bot only. Channels, other people's DMs and group threads are ignored, and she never replies in a channel.
- Never answers a bot's message, and steps aside if the bot is switched to Raven's own AI mode, so nobody gets two replies.
- Runs as the person who wrote the message (the queued job inherits their session), through the same gate, policy, tools and limits as the orb. Replies are plain text with
  escaped content; she can stage a draft but applying one happens in Desk.
"""

import html

import frappe
from frappe.utils import strip_html_tags

from nila_ai import settings


def _bot(name: str):
	"""The Raven Bot document, or None. A seam: tests replace this with a stand-in."""
	if not name or not frappe.db.exists("DocType", "Raven Bot") or not frappe.db.exists("Raven Bot", name):
		return None
	return frappe.get_doc("Raven Bot", name)


def _message(name: str):
	"""The Raven Message document. A seam: tests replace this with a stand-in."""
	return frappe.get_doc("Raven Message", name)


def _wanted(message) -> bool:
	return not message.get("is_bot_message") and message.get("message_type") == "Text"


def on_message(doc, method=None) -> None:
	"""after_insert of Raven Message. Cheap checks first; the real work happens in a short background job."""
	if not _wanted(doc):
		return
	bot_name = settings.get_text("raven_bot")
	if not bot_name:
		return
	bot = _bot(bot_name)
	if bot is None or bot.get("is_ai_bot"):
		return  # no such bot, or Raven's own AI handles it: do not answer twice
	if bot.get_dm_channel_id(doc.owner) != doc.channel_id:
		return  # not a direct message between this person and Nila's bot
	frappe.enqueue(
		"nila_ai.raven.handle",
		queue="short",
		job_id=f"nila_raven_{doc.name}",
		deduplicate=True,
		enqueue_after_commit=True,
		message=doc.name,
	)


def plain(text: str) -> str:
	"""Raven stores message text as HTML. Nila reads it as the person's plain words."""
	return html.unescape(strip_html_tags(text or "")).strip()[:500]


def render(reply: dict) -> str:
	"""A reply as small, escaped HTML: her answer, a few of the rows, and where the answer came from."""
	parts = [f"<p>{html.escape(reply.get('text') or '')}</p>"]
	rows = reply.get("rows") or []
	if rows:
		items = []
		for row in rows[:5]:
			name = html.escape(str(row.get("name") or ""))
			rest = " · ".join(
				html.escape(str(v))
				for k, v in row.items()
				if k != "name" and v not in (None, "") and not isinstance(v, (dict, list))
			)
			items.append(f"<li>{name}{' · ' + rest if rest else ''}</li>")
		more = f"<p>…and {len(rows) - 5} more.</p>" if len(rows) > 5 else ""
		parts.append("<ul>" + "".join(items) + "</ul>" + more)
	receipt = reply.get("receipt") or {}
	if receipt.get("sent_to_model") is False and receipt.get("source"):
		parts.append(
			f"<p><i>From your database: {html.escape(str(receipt['source']))}. No model was used.</i></p>"
		)
	elif receipt.get("sent_to_model"):
		parts.append("<p><i>A model helped with this answer.</i></p>")
	return "".join(parts)


def handle(message: str) -> None:
	"""Answer one direct message as the person who sent it."""
	from nila_ai.brain import runtime

	doc = _message(message)
	bot = _bot(settings.get_text("raven_bot"))
	if (
		bot is None
		or not _wanted(doc)
		or bot.get("is_ai_bot")
		or bot.get_dm_channel_id(doc.owner) != doc.channel_id
	):
		return
	channel = doc.channel_id
	# The job runs as whoever queued it (Frappe records the session user when it queues a job), and the queueing happens in the
	# sender's own request. Check that, rather than switching users: a job running as anybody else must not answer for the sender.
	if frappe.session.user != doc.owner:
		frappe.log_error(title="Nila Raven reply skipped: job user is not the sender")
		return
	try:
		reply = runtime.handle(plain(doc.text))
	except Exception:
		frappe.log_error(title="Nila Raven reply failed")
		reply = {"text": "Something went wrong on my side. It has been logged."}
	bot.send_message(channel, text=render(reply))
	proposal = reply.get("proposal")
	if proposal and frappe.db.get_value("Nila Proposal", proposal, "asked_by") == doc.owner:
		note = (
			"I staged a suggestion for you. It cannot be applied from chat."
			if frappe.db.get_value("Nila Proposal", proposal, "shadow")
			else "I staged a draft. Open it in Desk to review and apply it."
		)
		bot.send_message(
			channel, text=f"<p>{html.escape(note)}</p>", link_doctype="Nila Proposal", link_document=proposal
		)
