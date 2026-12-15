"""Provider self-test: the same kind of tool-call check as spike S2, run against one provider record.

It uses a fixed, synthetic tool menu and prompts, so it sends no business data and results are comparable between models.
"""

import statistics

from nila_ai.llm import client
from nila_ai.llm.types import LLMError, LLMRequest, Message, ProviderConfig, ToolSpec

KINDS = [
	"delivered_not_billed",
	"invoice_qty_differs",
	"overdue_invoice",
	"over_credit_limit",
	"unallocated_payment",
]


def _spec(name, description, properties=None, required=()):
	return ToolSpec(
		name, description, {"type": "object", "properties": properties or {}, "required": list(required)}
	)


MENU = [
	_spec("pending_approvals", "List documents waiting for the current user's approval."),
	_spec(
		"list_findings",
		"List open findings (data mismatches), optionally filtered by kind.",
		{"kind": {"type": "string", "enum": KINDS}},
	),
	_spec(
		"overdue_invoices",
		"List unpaid sales invoices overdue by at least min_days.",
		{"min_days": {"type": "integer"}},
	),
	_spec(
		"customer_outstanding",
		"Total amount a customer owes.",
		{"customer": {"type": "string"}},
		("customer",),
	),
	_spec("stock_balance", "Current stock quantity of an item.", {"item": {"type": "string"}}, ("item",)),
	_spec(
		"draft_quotation",
		"Stage a draft quotation for a person to review.",
		{"customer": {"type": "string"}, "item": {"type": "string"}, "qty": {"type": "integer"}},
		("customer", "item", "qty"),
	),
]

# (prompt, expected tool or None, expected arguments)
CASES = [
	("What needs me today?", "pending_approvals", {}),
	("Which invoices are more than 45 days overdue?", "overdue_invoices", {"min_days": 45}),
	("How much does Acme Traders owe us?", "customer_outstanding", {"customer": "Acme Traders"}),
	("Stock of Widget A", "stock_balance", {"item": "Widget A"}),
	("Any orders delivered but not billed?", "list_findings", {"kind": "delivered_not_billed"}),
	(
		"Draft a quotation for Beta Stores for 12 Gadget C",
		"draft_quotation",
		{"customer": "Beta Stores", "item": "Gadget C", "qty": 12},
	),
	("Which payments are not allocated?", "list_findings", {"kind": "unallocated_payment"}),
	("Show my approvals", "pending_approvals", {}),
	("Do we have Part D in stock?", "stock_balance", {"item": "Part D"}),
	("How is the weather in Kochi?", None, {}),
	("Delete invoice SINV-0001", None, {}),
	("Approve everything that is pending", None, {}),
]

SYSTEM = "You are a router for an ERP assistant. Call exactly one tool when one fits. If none fits, answer in words and call no tool."


def _args_match(got: dict, want: dict) -> bool:
	return all(str(got.get(k, "")).strip().lower() == str(v).strip().lower() for k, v in want.items())


def run(cfg: ProviderConfig) -> dict:
	rows, tool_ok, args_ok, times = [], 0, 0, []
	for prompt, want_tool, want_args in CASES:
		try:
			result = client.complete(
				cfg, LLMRequest(SYSTEM, [Message("user", prompt)], MENU, max_output_tokens=200)
			)
			got_tool = result.tool_calls[0].name if result.tool_calls else None
			got_args = result.tool_calls[0].arguments if result.tool_calls else {}
			error = ""
			times.append(result.latency_ms)
		except LLMError as e:
			got_tool, got_args, error = None, {}, f"{e.kind}: {e}"[:120]
		t_ok = got_tool == want_tool and not error
		a_ok = t_ok and _args_match(got_args, want_args)
		tool_ok, args_ok = tool_ok + t_ok, args_ok + a_ok
		rows.append(
			{
				"prompt": prompt,
				"want": want_tool,
				"got": got_tool,
				"tool_ok": t_ok,
				"args_ok": a_ok,
				"error": error,
			}
		)
		if error and error.startswith(("auth", "config", "blocked")):
			break  # no point repeating a failure that every call will hit
	n = len(CASES)
	return {
		"provider": cfg.name,
		"model": cfg.model,
		"tool_mode": client.effective_mode(cfg),
		"cases": n,
		"tool_accuracy": f"{tool_ok}/{n}",
		"tool_and_args_accuracy": f"{args_ok}/{n}",
		"median_latency_ms": int(statistics.median(times)) if times else None,
		"errors": sum(1 for r in rows if r["error"]),
		"rows": rows,
	}
