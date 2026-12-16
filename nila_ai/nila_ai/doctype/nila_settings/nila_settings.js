// Copyright (c) 2026, Sidharth PV and contributors
// For license information, please see license.txt

frappe.ui.form.on("Nila Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Emergency stop"), () => {
			frappe.confirm(
				__(
					"Switch off Nila, drafts and the model for everyone now? You can switch them back on here."
				),
				() =>
					frappe.call({
						method: "nila_ai.api.emergency_stop",
						type: "POST",
						freeze: true,
						callback: () => frm.reload_doc(),
					})
			);
		}).addClass("btn-danger");

		frm.add_custom_button(__("Test voice"), () => {
			frappe.call({
				method: "nila_ai.api.test_voice",
				type: "POST",
				freeze: true,
				freeze_message: __("Asking the voice service..."),
				callback(r) {
					const m = r.message || {};
					if (m.mode !== "server") {
						frappe.msgprint(
							m.reason || __("No server voice is set up. Save the settings first.")
						);
						return;
					}
					new Audio("data:" + m.mime + ";base64," + m.audio).play().catch(() => {
						frappe.msgprint(
							__(
								"The voice service answered, but the browser would not play the sound."
							)
						);
					});
				},
			});
		});
	},
});
