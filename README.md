# Nila AI

An assistant for ERPNext that is governed by your own rules. Each role gets only the tools you allow, every change it proposes is a draft that a person applies as themselves, and every answer shows where it came from.

## What it does

- **Role policy and audit.** Nobody can use Nila until an administrator enables their role and lists the tools it may use. Everything is logged.
- **Staged writes.** Nila never writes business data. She stages a draft (for example a quotation, or an invoice from a delivered order) and the person who asked presses Apply. The draft is created with that person's own permissions and is never submitted for them.
- **Shadow mode.** A draft tool starts as a suggestion only: the person cannot apply it, and Nila later checks whether it matched what they actually did. The **Nila Shadow Accuracy** report shows, per tool, how many suggestions were exact, partial or unused. When a tool has enough exact results, an administrator can switch it to one-click apply for a role.
- **Voice.** Hold the microphone button and talk. Her speech comes from your browser's own recognition (English), and she answers aloud: in one fixed voice if an administrator sets up the optional server voice (any OpenAI-style speech endpoint, so the voice is the same in every browser), otherwise in the best young-sounding female voice your browser offers. A spoken request for a draft is read back to you, with names and amounts, and only stages if you say confirm. Voice can never apply a draft. An administrator switches voice on per role.
- **Raven chat (optional).** If you use Raven, people can message Nila in a direct message and she answers in the same conversation. She never posts in channels, answers as the person who wrote to her, and can stage a draft but applying one happens in Desk. Needs a bot you create in Raven.
- **Findings.** A daily set of read-only checks looks for things that look wrong (delivered but not billed, overdue invoices, credit limit breaches, unallocated payments, negative stock, drafts left behind, late deliveries). A finding closes by itself once the condition is gone. People only see findings for records they are allowed to read. With a model connected and the findings tool added to a role, people can also ask about them in chat.
- **Receipts.** Each answer has an Evidence drawer: the tool, its arguments, the source, the filters, the records, and whether a model was used.
- **Your choice of model, or none.** Nila ships without a model. Eleven fixed commands (below) are answered straight from the database with no model. Open-ended questions need a model that your administrator connects in a Nila Provider record: any OpenAI-compatible endpoint, Claude, or a model running on your own network. Without one, Nila says she has no match for them. To connect one, open Nila Settings and press **Add a model**: pick a provider, enter the model name and your key, and Nila tests it before you switch it on. You can withhold chosen fields from the model per role, and a flight recorder shows exactly what was sent.
- **A desk orb.** A small draggable assistant in the Desk, with a chat tab and a findings tab.

## Fixed commands (no model needed)

| You say (trigger words) | Nila does |
|---|---|
| my to-dos, approvals, my tasks | Lists your to-dos |
| draft or create a quotation for a customer, an item and a quantity | Stages a quotation draft (asks for anything missing) |
| owe, outstanding, balance, receivable, with a customer | Shows what the customer owes |
| overdue or unpaid, optionally a number of days and a customer | Lists unpaid invoices |
| stock, inventory, on hand, with an item | Shows the stock balance |
| unallocated, not allocated, unapplied | Lists unallocated payments |
| quotation or quote, optionally expiring and a customer | Lists open quotations |
| work orders, production orders | Lists open work orders |
| purchase orders, pending receipts, to receive | Lists pending purchase orders |
| sales orders, orders, optionally a customer | Lists open sales orders |
| find, search or look up an item | Looks items up |

A question that matches two commands at once (for example overdue invoices and what a customer owes) goes to the model if one is connected; without one, Nila answers the first part and says so. Names must match records the person may read. Words such as delete, cancel, approve, reject, submit and pay are always refused, with or without a model. The daily findings checks need no model either.

## Requirements

- Frappe v16 (Python 3.14).
- ERPNext v16 is optional. Without it, only the tools and checks that need nothing beyond Frappe are available.

## Install

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch main
bench --site your.site install-app nila_ai
bench build --apps nila_ai
```

## Set up

Administrators are System Managers and anyone with the **Nila Admin** role, which can set Nila up without being a System Manager. The **Nila AI** tile on the Apps screen opens a workspace with the settings, policies, findings, drafts and logs. The tile follows the workspace: anyone who may open the Nila AI workspace sees it, so to show it to another role, add that role to the workspace.

1. Open **Nila Settings** and tick **Enabled**. It is off by default.
2. Create a **Nila Role Policy** per role: choose the tools, whether the role may stage drafts, and for each draft tool its apply mode (Shadow by default, One-click when you are ready). Saving shows a warning when a role cannot read or create what a tool needs.
3. Optional: add a **Nila Provider** if you want a model to handle questions the fast path cannot place. There is no default provider and no default key. Run the provider self-test before enabling it.
4. Optional: in a role policy, list fields that must never be sent to a model.
5. Optional, for Raven: create a bot in Raven named for Nila, leave **Is AI Bot** off, and enter its name in **Nila Settings > Raven bot name**.
6. The checks run daily. An administrator can also press **Run all checks now** on the Nila Check list.

## Safe by design

- Runs as the asking user. Frappe's own permissions always apply.
- No delete, cancel, approve, submit or pay tools exist, and such requests are refused.
- Staged drafts are hashed, expire, and can only be applied by the person who asked.
- Tool results sent to a model are marked as untrusted data.
- The only outbound network call is to the model provider you configure.
- Once a model has read records in a request, it cannot stage a draft in that same request, so text hidden inside a record cannot steer it into creating one.
- Limits per request (tool steps, tool calls per step, model token budget) and per month (tokens, estimated cost), plus a daily request cap per role.
- Kill switches in **Nila Settings**: Enabled, Allow drafts, Run daily checks, and the model switch, each on its own. **Emergency stop** switches off Nila, drafts and the model in one click. You can also disable a single tool or a single provider.

## Known limits

- Redaction removes fields by name per record type. It does not detect values inside free text.
- What a person types into the chat goes to the model as typed, when a model is used.
- The flight recorder keeps request bodies up to 60,000 characters.
- The credit limit check uses ERPNext's own helpers (Customer, then Customer Group, then Company limit; ledger balance plus open sales orders). It only looks at customers a limit applies to, and runs on the long scheduler queue. A site with very many customers that all have limits will still take a while.
- Quotation drafts are priced by ERPNext: the customer's price list, then pricing rules. If none gives a price, the item's standard rate is used and shown. With no price at all, or a rate you ask for that a pricing rule would override, Nila says so and stages nothing.
- Overdue invoices follow ERPNext's payment terms rule. Late deliveries are checked per item, for stock items that are not drop-shipped.
- The prompt-injection controls are tested against a model that always obeys injected text, which shows they do not rely on the model resisting. How particular models behave is not measured.
- Voice input needs a browser whose speech service works, such as Chrome or Edge. Brave blocks that service, so Nila says so and asks you to use another browser or type. There is no server-side speech recognition; the optional server voice is for her spoken replies only.
- Voice is English only. Recognition is the browser's own. Her spoken voice depends on the device unless you set up the optional server voice, which sends her reply text to the endpoint you choose. Raven is the only chat-app adapter.

## Support and privacy

See [SUPPORT.md](SUPPORT.md), [SECURITY.md](SECURITY.md) and [PRIVACY.md](PRIVACY.md).

## Development

```bash
cd apps/nila_ai
pre-commit install
bench build --apps nila_ai      # after changing public/js
# run each test module on its own
for m in test_phase1 test_phase2 test_phase4 test_phase5 test_phase6 test_phase7 test_phase8 test_llm test_policy_lint test_orb; do
  bench --site your.site run-tests --module nila_ai.tests.$m
done
```

The ERPNext tests need demo data: run `bench --site your.site execute nila_ai.tests.seed.run` once on a fresh test site.

`bench start` watches and rebuilds the orb while you edit it. On a normal install, `bench update` rebuilds assets for you.

## Licence

MIT. See [license.txt](license.txt).
