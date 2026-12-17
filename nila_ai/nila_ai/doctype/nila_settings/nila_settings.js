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

		frm.add_custom_button(__("Add a model"), () => {
			frappe.call({
				method: "nila_ai.api.provider_presets",
				callback(r) {
					const presets = r.message || {};
					const dialog = new frappe.ui.Dialog({
						title: __("Add a model"),
						fields: [
							{
								fieldname: "preset",
								label: __("Provider"),
								fieldtype: "Select",
								options: Object.keys(presets).join("\n"),
								reqd: 1,
								change() {
									const p = presets[dialog.get_value("preset")];
									if (!p) return;
									dialog.set_df_property("base_url", "reqd", p.base_url ? 0 : 1);
									dialog.set_df_property("api_key", "reqd", p.needs_key ? 1 : 0);
									dialog.set_df_property(
										"model",
										"description",
										p.example_model
											? __("For example {0}", [p.example_model])
											: __("As the provider spells it")
									);
									dialog.set_value("base_url", p.base_url);
									dialog
										.get_field("note")
										.$wrapper.html(
											`<p class="text-muted">${frappe.utils.escape_html(
												p.note
											)}</p>`
										);
								},
							},
							{ fieldname: "note", fieldtype: "HTML" },
							{
								fieldname: "model",
								label: __("Model name"),
								fieldtype: "Data",
								reqd: 1,
							},
							{ fieldname: "api_key", label: __("API key"), fieldtype: "Password" },
							{
								fieldname: "base_url",
								label: __("Base URL"),
								fieldtype: "Data",
								description: __(
									"Change it only if you know the provider uses a different address."
								),
							},
						],
						primary_action_label: __("Add and test"),
						primary_action(values) {
							frappe.call({
								method: "nila_ai.api.add_provider",
								type: "POST",
								args: values,
								freeze: true,
								freeze_message: __("Adding the provider..."),
								callback(add) {
									dialog.hide();
									const name = add.message.name;
									frappe.call({
										method: "nila_ai.api.test_provider",
										type: "POST",
										args: { name },
										freeze: true,
										freeze_message: __(
											"Testing the model with 12 short made-up prompts..."
										),
										callback(t) {
											const s = t.message;
											const [right, total] = String(s.tool_and_args_accuracy)
												.split("/")
												.map(Number);
											if (right === 0 && s.errors > 0) {
												frappe.msgprint(
													__(
														"{0} did not answer the test. It was added but is switched off. Check the model name, the key and the address on the provider record, then use Test provider.",
														[frappe.utils.escape_html(name)]
													)
												);
												return;
											}
											const low =
												right / total < 0.9
													? " " +
													  __(
															"This is below the 90% bar, so expect some wrong tool choices."
													  )
													: "";
											frappe.confirm(
												__(
													"{0}: right tool and arguments {1}, median {2} ms, {3} error(s).{4} Switch it on now? Questions that are not fixed commands will then be sent to it.",
													[
														frappe.utils.escape_html(name),
														s.tool_and_args_accuracy,
														s.median_latency_ms || "-",
														s.errors,
														low,
													]
												),
												() =>
													frappe.call({
														method: "nila_ai.api.enable_provider",
														type: "POST",
														args: { name },
														callback: () => frm.reload_doc(),
													})
											);
										},
									});
								},
							});
						},
					});
					dialog.show();
				},
			});
		});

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
