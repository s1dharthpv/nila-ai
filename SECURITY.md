# Security policy

Nila AI is maintained by one person, so this policy is short and honest.

## Supported versions

Only the latest release gets fixes. At the time of writing that is 0.1.x.

## Reporting a vulnerability

Please do not open a public issue for a security problem.

- **Preferred:** use GitHub's private vulnerability reporting. On this repository open the Security tab and choose "Report a vulnerability".
- **Or email:** sidharth.thamban@gmail.com with the subject "Nila AI security".

Please include the Frappe and ERPNext versions, the steps to reproduce, and what you expected and saw. Remove any customer or financial data from logs and screenshots first.

I will reply as soon as I can and say whether I can reproduce it. I cannot promise a fix date, but a confirmed problem that exposes data or lets someone act without permission comes before everything else. Please give me a reasonable time to release a fix before you publish details.

## What counts

Reports I especially want to hear about:

- A person reading or acting on records they could not reach without Nila.
- A staged draft being applied, approved or submitted without the person's own action.
- Data or fields that a role policy or a redaction rule should withhold reaching a model, a log or another user.
- Instructions inside record text making a model stage a draft or call a tool the person did not ask for.
- A key or token being stored, logged or shown in clear text.

## Out of scope

- Problems that need an administrator to have already misconfigured Nila, such as enabling one-click apply on a tool without checking the shadow report.
- Weak or leaked keys on your own site or at your model provider.
- Findings in Frappe, ERPNext or Raven themselves. Please report those to their own projects.

## How Nila is built to limit harm

Role policies, staged drafts, the audit log, redaction rules and the kill switches are described in the [README](README.md). The privacy details are in [PRIVACY.md](PRIVACY.md).
