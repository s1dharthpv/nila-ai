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
	},
});
