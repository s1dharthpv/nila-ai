# Changelog

## 0.1.1

Found by running real models against 0.1.0.

### Fixed
- **Quantities spoken as words.** "Draft a quotation for Harbor Foods three Part D" got "I need a quantity", because the fixed commands read only digits. They now read counts in words (three, twenty-five, one hundred and twenty, a dozen) when the word sits beside the item, or when nothing else in the request is a number. A customer or item whose name holds a number word, such as Three Rivers, is not read as a count. Digits work as before.
- **Voice in Brave.** Brave offers the speech API but blocks the service behind it, so the mic button failed with "Speech recognition needs a network connection" or "I didn't catch that". Nila now detects Brave, says so, and does not try. A blocked speech service in any other browser now gets a message that says what to check.
- **Names past the first 500.** The fixed commands looked at only the first 500 customers (or items, or suppliers), so on a larger site anyone after that could not be named ("how much does X owe us" failed). The database now finds the record named in the text, checked for read permission, and names with `%` or `_` in them do not match everything. Found by loading 2,000 customers.
- **Findings list speed.** The orb's findings list asked for a permission check on every finding each time it refreshed. It now asks once per record type and stops when the list is full: about 7 times faster with a backlog of 1,500 findings (0.8 s to 0.1 s per call).
- **Accessibility and phones.** The orb now reports whether its panel is open (`aria-expanded`), and on a phone the orb's badge no longer floats alone beside the open panel.
- **Quotation pricing.** `draft_quotation` used the item's standard rate and ignored price lists and pricing rules, so a quotation could be staged at the wrong price, or at zero. It now builds the document ERPNext would create, lets ERPNext apply the customer's price list and pricing rules, and describes that. The staged draft keeps the rate, currency and price list so applying creates the same total, and the read-back states the currency and total (including taxes). With no price from ERPNext it falls back to the item's standard rate and says so; with no price at all it stages nothing. A rate you ask for that a pricing rule would override is refused instead of being misread.
- **Overdue invoices** now follow ERPNext's own rule for payment terms (less paid than the terms already due add up to) instead of only the invoice's final due date. Internal customer invoices are skipped.
- **Late deliveries** are checked per sales order item: stock items that are not drop-shipped, undelivered, past the item's own delivery date. The finding names the item. Maintenance orders marked Skip Delivery Note are skipped.
- A finding no longer stops anyone deleting the record it points at. Findings and staged drafts link to business records, and Frappe blocks deleting a linked record. A stale draft invoice with a finding could not be deleted. The new `ignore_links_on_delete` hook fixes that.
- The credit limit check now follows ERPNext's own rules: the limit from the Customer, then the Customer Group, then the Company, against the ledger balance plus open sales orders unless the check is bypassed. Before, it read the Customer's limit only and summed invoice balances, so it missed group and company limits and unbilled orders.
- A small model in JSON tool mode could call the same tool again and again and never answer. It is now told to answer after a tool result, an identical repeat call is not run twice, and if the model still returns nothing the person gets the tool's own plain answer.
- A rate of 0 on a quotation draft (a model filling in an optional field) now means the item's standard price, not a zero-priced quotation.
- A question with two parts ("which customers are overdue, and how much does X owe us") used to be answered by the first matching fixed command only, with the other part silently dropped. If a model is connected the whole question now goes to the model. Without a model, Nila answers the first part and says so.
- The model is told not to add a currency symbol, because tool results carry plain numbers.
- When a tool result has more rows than fit, the model is now told how many were shown out of how many, so its answer can say so instead of presenting a partial list as the whole.

### Changed
- The checks run on the long scheduler queue (`daily_long`) instead of the daily queue. The credit limit check only looks at customers a limit applies to.
- Least privilege: a person now only reads their own staged drafts. They could also edit, delete and share them. Applying and rejecting are unchanged because they run on the server. Logs and model call records can no longer be created or edited from the desk by anyone.
- Settings, role policies, providers, checks and tools keep a change history. Records named by a key (roles, tools, checks, providers) cannot be renamed.
- Field descriptions are much shorter. Added indexes and list filters on the log and draft tables.
- Cleaned out scaffold comments and empty generated files.

### Added
- **Nila Admin role.** Administrators can now be System Managers or anyone with the new Nila Admin role. It has the same access as System Manager on every Nila screen and can set up providers, policies and the emergency stop, without holding System Manager. Everything that checked for System Manager now goes through one helper.
- **Desk workspace.** A Nila AI workspace with two number cards (open findings, pending drafts), shortcuts and links to setup, review and audit screens, and a Nila AI tile on the Apps screen. The tile follows the workspace's own roles (System Manager and Nila Admin by default), so giving a role access to the workspace also gives it the tile.
- **Add a model.** An **Add a model** button in Nila Settings (System Managers) creates a provider from a preset: Groq, Google Gemini, OpenAI, Anthropic (Claude), Ollama Cloud, Ollama on your own network, or any OpenAI-compatible address. You enter the model name and key, it runs the 12-prompt test, and asks before switching the model on. The provider starts switched off, the key is stored in an encrypted field, and a test that gets no answer is not offered for enabling. Model names are never preset because providers rename and retire them.
- **Findings tool.** With a model connected, people can ask about open findings in chat ("which orders were delivered but not billed?"). The tool is read-only and shows only findings for records the person may read. Add `findings_open` to a role's tools to allow it.

### Tests
- The rule that no draft can follow a read is now checked against a model that always obeys, for every read tool that needs no arguments, including tools added later.

### Known limits (checked 2026-12-17)
- Models: tested with one small local model (gemma3:4b) and one hosted model (Groq gpt-oss-20b). On the hosted model the built-in test chose the right tool and arguments in 11 of 12 prompts, a small sample and not a benchmark. Claude and Gemini have not completed a test. With a local model on a CPU, a full tool menu can take minutes per answer.
- Voice input needs a browser whose speech service works, such as Chrome or Edge. Brave blocks it, and Nila says so. Voice was tried with a real microphone in Chrome only. Firefox, Safari and Edge are untested. The optional server voice has not been tested against a real provider.
- Scale: checked on a test site with 2,000 customers, 20,000 invoices and 3,000 orders. All eight daily checks together took about 7 seconds.

## 0.1.0 - first release

An assistant for ERPNext that works inside your rules.

### Added
- **Role policy and audit.** Nobody can use Nila until an administrator enables their role and lists the tools it may use. Every request is logged.
- **Staged writes.** Nila never writes business data. She stages a draft and the person who asked applies it as themselves.
- **Shadow mode.** Draft tools start as suggestions only. Nila later checks whether each suggestion matched what the person actually did, and an administrator turns on one-click apply per role and tool when the results support it. Includes the Nila Shadow Accuracy report.
- **Findings.** Eight daily read-only checks (delivered but not billed, invoiced quantity differs, overdue invoice, over credit limit, unallocated payment, negative stock, stale draft invoice, late delivery) with a lifecycle, permission-filtered display, acknowledge, snooze, staged fixes and automatic closure.
- **Receipts.** Every answer has an Evidence drawer showing the tool, arguments, source, filters, records and whether a model was used.
- **Models, optional.** Common questions are answered straight from the database. For the rest, connect any OpenAI-compatible endpoint, Claude, or a model on your own network, with per-role locality limits, per-role fields withheld from the model, and a flight recorder of exactly what was sent.
- **Safety.** Tool results are treated as untrusted data; a model that has read records cannot stage a draft in the same request; step, call, token and cost limits; kill switches for Nila, drafts, daily checks and the model; an Emergency stop button.
- **Desk orb.** A small draggable assistant with chat and findings, an animated face, and a policy lint when saving role policies.
- **Voice.** Hold-to-talk in English using your browser's speech recognition, spoken replies, and a read-back with names and amounts before any draft is staged. Voice can never apply a draft.
- **Raven chat, optional.** Nila answers direct messages to a bot you create in Raven.

### Known limits
- Redaction works by field name per record type, not by value.
- What a person types goes to the model as typed when a model is used.
- Credit limit checks use the limit set on the Customer only.
- Voice is English only. Without a server voice (below) the voice you hear depends on the browser and device.
- Server voice (optional): the administrator can point Nila at an OpenAI-style speech endpoint so she has one fixed voice in every browser. Her reply text, up to 400 characters, is sent to that endpoint. Roles limited to local models or with fields withheld from models only use a Local voice. If it is off or fails, the browser voice is used. Tested against a stand-in server and in Chrome; no real provider has been tried. Listening is still the browser's own recognition.
- Models: Nila ships without one. Run against one small local model (gemma3:4b, JSON tool mode, CPU only, about 10 to 60 seconds per answer): a fixed 12-prompt tool check scored 10 of 12 (all genuine requests right; the two misses were delete and approve requests that Nila refuses before any model), and three free-wording questions through the whole product path were answered correctly from the data with the withheld field never sent. A free-wording draft request staged a pending draft correctly. Testing found and fixed three problems: the model looping on the same tool without answering, an empty final answer hiding the tool's own result, and a made-up rate of 0 making a zero-priced quotation. No hosted model and not Claude has been tried; a larger site with more tools may behave differently.
- Raven: tested against Raven 3.2 on Frappe v16 in CI (direct messages, replies, document cards). Other Raven versions are untested.
- Voice: the speech engines are your browser's. Recognition accuracy with real voices and accents, and how the spoken voice sounds on your device, have not been measured.
