// Copyright (c) 2026, Sidharth PV and contributors
// For license information, please see license.txt

frappe.listview_settings["Nila Check"] = {
	onload(listview) {
		listview.page.add_inner_button(__("Run all checks now"), () => {
			frappe.call({
				method: "nila_ai.api.run_checks_now",
				type: "POST",
				freeze: true,
				freeze_message: __("Running checks..."),
				callback(r) {
					const rows = (r.message || []).map(
						(x) =>
							`<tr><td>${frappe.utils.escape_html(
								x.check
							)}</td><td>${frappe.utils.escape_html(x.status)}</td><td>${
								x.count
							}</td><td>${x.new || 0}</td></tr>`
					);
					frappe.msgprint({
						title: __("Checks finished"),
						message: `<table class="table table-bordered"><tr><th>${__(
							"Check"
						)}</th><th>${__("Status")}</th><th>${__("Found")}</th><th>${__(
							"New"
						)}</th></tr>${rows.join("")}</table>`,
					});
					listview.refresh();
				},
			});
		});
	},
};
