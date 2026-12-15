# Support

Nila AI is maintained by Sidharth PV.

## Getting help

- **Questions and bugs:** open an issue in this repository's Issues tab. Please include your Frappe and ERPNext versions, what you did, what you expected, and what happened. Remove any customer or financial data from logs and screenshots first.
- **Security problems:** please do not post them in a public issue. Email the address below with the details and I will respond as soon as I can.
- **Contact:** sidharth.thamban@gmail.com

## What to expect

This is a small project maintained by one person. I read every report, but I cannot promise a fix date. Reports that come with steps to reproduce are fixed fastest.

## Before you ask

- Check **Nila Log** (System Manager) to see how Nila handled the request, and the Error Log for anything that failed.
- If the orb does not appear, check that Nila Settings is enabled and that your role has a Nila Role Policy with at least one tool.
- If a model is not answering, use **Test provider** on the Nila Provider record.
- If the microphone button is grey, your browser has no speech recognition (Firefox, for example). If it does nothing, allow microphone access for the site in your browser settings. Voice also has to be switched on for your role.
- If Nila does not answer in Raven: check that the bot name in Nila Settings matches the Raven bot exactly, that the bot's Is AI Bot option is off (otherwise Raven's own AI handles it and Nila stays quiet), that you are writing in the direct message with the bot (not a channel), and that your role has a Nila Role Policy.
- After updating the app, run `bench build --apps nila_ai` and clear the browser cache if the orb looks out of date.
