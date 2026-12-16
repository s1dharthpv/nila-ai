# Privacy

Last updated: 15 December 2026. Applies to the Nila AI app (version 0.x).

Nila AI runs inside your own Frappe site. This page says plainly what data moves where.

## What the publisher receives

Nothing. The app has no telemetry, no analytics, no licence check and no call back to the publisher. The only outbound network requests it makes are to the model provider, and to the speech service if the optional server voice is set up, both configured by your administrator.

## When a model is used

By default no model is configured, and Nila answers common questions straight from your database without sending anything anywhere.

If your administrator adds a model provider, then for questions that need a model:

- The question the person typed is sent to that provider as typed.
- The results of the tools the model chose, such as rows from invoices or orders that the asking person is allowed to read, are sent to that provider. Fields your administrator listed as withheld for that role are removed before sending.
- The tool descriptions and a short fixed instruction are sent.
- Your API key is sent only to that provider, in the request header.

What the provider does with that data is governed by the provider's own terms. Choose a provider, and a locality (local or cloud), that fits your obligations. A role can be restricted to models that run on your own network.

## What is stored on your site

- **Nila Log:** who asked, what route handled it, the tool used, status, timing and token counts, and the first 500 characters of the question. System Manager access.
- **Nila Model Call (flight recorder):** the exact request body sent to the model provider, which can contain business data, plus the reply text. The API key is never stored in it. System Manager access. You can switch recording off in Nila Settings.
- **Nila Finding, Nila Proposal:** the checks' findings and the drafts staged for people to apply.
- **API keys** are stored in an encrypted Password field of the Nila Provider record.

Logs and flight recordings are deleted automatically after the log retention period in Nila Settings (90 days by default). Deleting a record in Desk removes it from your site.

## Server voice (optional)

Off by default. If an administrator sets up a server voice, the text of Nila's reply (cut to 400 characters, never record rows) is sent to the speech endpoint they chose, and the audio comes back and is played in the browser. The audio is cached on your site for 14 days. A role limited to local models, or with fields withheld from models, only uses a server voice marked Local. Each request is logged (text and length, never the key). What the speech service does with the text is governed by its own terms.

## Voice

Voice is off until an administrator switches it on for a role.

- Speech recognition is done by the person's browser, not by Nila. In some browsers, such as Chrome and Edge, the browser sends the audio to its maker's speech service. Check your browser's terms. Nila only ever receives the text.
- The text of what was said is kept in the Nila Log like any typed question, marked as spoken.
- Spoken replies use the browser's own speech synthesis. Some browser voices are online voices, which send the spoken text to the voice's provider; others run entirely on the device.
- A spoken request for a draft is read back to the person and only staged after they confirm. A short-lived record of what was read back is kept in Nila Voice Confirmation and deleted with the other logs.

## Raven chat (when an administrator connects a Raven bot)

Messages people send to Nila in a Raven direct message are stored by Raven on your site, under Raven's own settings. Nila reads the text, logs it in the Nila Log like any other question, and replies in the same direct message. Nothing else leaves your site; if a model is configured, the same rules as above apply.

## What Nila does not do

- Nila does not receive or store audio.
- She does not send data to anyone other than the configured provider.
- She does not use your data to train anything, and she has no models of her own.

## Your responsibilities as the site owner

You decide who may use Nila, which tools each role has, which fields are withheld from a model, which provider is used, and how long logs are kept. If your records contain personal data, make sure your provider choice and your notices to your own users cover this processing.

## Contact

Sidharth PV, sidharth.thamban@gmail.com
