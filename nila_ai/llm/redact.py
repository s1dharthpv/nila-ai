"""Per-role field redaction at the model boundary.

An administrator lists fields a role's questions may never send to a model. The person asking still sees their own
data on their own screen: this only controls what leaves the site. A tool's summary text can quote any field of the
records it found, so when a rule applies to a result the summary is replaced by a plain count.
"""


def apply(out: dict, redactions: dict):
	"""Returns (summary, rows, withheld) for what may be sent to the model."""
	rows = out.get("rows") or []
	source = out.get("source")
	scoped = set(redactions.get(source, ())) if source else set()
	anywhere = set(redactions.get("*", ()))
	fields = scoped | anywhere
	if not fields:
		return out["text"], rows, []
	kept = [{k: v for k, v in r.items() if k not in fields} for r in rows]
	removed = sorted({k for r in rows for k in r if k in fields})
	if scoped or removed:
		count = out.get("count", len(rows))
		return (
			f"{count} record(s) found. Some fields are withheld from the model by an administrator rule.",
			kept,
			removed,
		)
	return out["text"], kept, removed
