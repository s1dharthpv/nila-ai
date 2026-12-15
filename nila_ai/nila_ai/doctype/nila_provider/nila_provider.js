// Copyright (c) 2026, Sidharth PV and contributors
// For license information, please see license.txt

frappe.ui.form.on("Nila Provider", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Test provider"), () => {
			frappe.show_alert({
				message: __("Running the tool-call test. This sends 12 short synthetic prompts."),
				indicator: "blue",
			});
			frappe.call({
				method: "nila_ai.api.test_provider",
				args: { name: frm.doc.name },
				freeze: true,
				freeze_message: __("Testing the provider..."),
				callback(r) {
					const t = r.message;
					const bad = t.rows.filter((row) => !row.args_ok);
					let html = `<p><b>${frappe.utils.escape_html(
						t.provider
					)}</b> (${frappe.utils.escape_html(t.model)}), mode: ${t.tool_mode}</p>`;
					html += `<p>Right tool: <b>${
						t.tool_accuracy
					}</b>. Right tool and arguments: <b>${
						t.tool_and_args_accuracy
					}</b>. Median reply: ${t.median_latency_ms ?? "n/a"} ms. Errors: ${
						t.errors
					}.</p>`;
					if (bad.length) {
						html +=
							"<p>Missed:</p><ul>" +
							bad
								.map(
									(row) =>
										`<li>${frappe.utils.escape_html(
											row.prompt
										)}: ${frappe.utils.escape_html(String(row.got))}${
											row.error
												? " (" + frappe.utils.escape_html(row.error) + ")"
												: ""
										}</li>`
								)
								.join("") +
							"</ul>";
					}
					frappe.msgprint({ title: __("Provider test"), message: html, wide: true });
				},
			});
		});
	},
});
