// Forms Pro: fix opening Form doctype documents from list view.
// The doctype name "Form" conflicts with the router's "form" view, so path-based
// navigation (/desk/form/docname) is misinterpreted. We patch set_route so that
// when called with a path like "/desk/form/<name>" we use ["Form", "Form", name].
(function () {
    if (typeof frappe === "undefined") return;

    const original_set_route = frappe.set_route;
    frappe.set_route = function () {
        const args = Array.from(arguments);
        if (args.length === 1 && typeof args[0] === "string" && args[0].includes("/")) {
            // Path string: e.g. "/desk/form/n8tqgeco1u" or "form/n8tqgeco1u"
            // Only match form/<docname> (one segment), not form/view/list etc.
            const m = args[0].match(/(?:^\/?(?:desk\/|app\/)?)?form\/([^/#?]+)(?=[#?]|$)/);
            if (m) {
                return original_set_route.apply(frappe.router, ["Form", "Form", m[1]]);
            }
        }
        return original_set_route.apply(frappe.router, args);
    };
})();

// Forms Pro: link a record back to the submission that created it.
//
// A record created by a form carries `fp_linked_form`. Fields that exist on the
// target DocType are written onto the record, but everything else lives only in
// the submission payload -- so from the desk there was no way to see the full
// set of answers, or even to tell the record came from a form. This adds a
// toolbar button on any such record that opens the submission in Forms Pro.
(function () {
    if (typeof frappe === "undefined" || typeof $ === "undefined") return;

    const BUTTON_LABEL = __("View Submission");

    $(document).on("form-refresh", function (e, frm) {
        if (!frm || !frm.doc || frm.is_new()) return;
        // Cheap guard: only records stamped by Forms Pro qualify.
        if (!frm.doc.fp_linked_form) return;
        // `add_custom_button` de-duplicates by label, but the async call below
        // would still fire on every refresh.
        if (frm.__fp_submission_link_added) return;
        frm.__fp_submission_link_added = true;

        frappe.call({
            method: "forms_pro.api.submission.get_submission_for_document",
            args: { doctype: frm.doc.doctype, docname: frm.doc.name },
            callback: function (r) {
                const info = r && r.message;
                if (!info || !info.form) return;

                let url = "/forms/manage/" + encodeURIComponent(info.form) + "/submissions";
                if (info.submission) {
                    url += "?submission=" + encodeURIComponent(info.submission);
                }

                frm.add_custom_button(BUTTON_LABEL, function () {
                    window.open(url, "_blank");
                });
                // The link has to point at the submission, not the form: the
                // form is the template, the submission is what this particular
                // record was created from, and it is where every answer lives
                // -- including the ones that are not fields on this DocType.
                const label = frappe.utils.escape_html(info.form_title || info.form);
                frm.set_intro(
                    info.submission
                        ? __("Submitted through {0}. Open the submission to see every answer.", [
                              label,
                          ])
                        : __("Created from the form {0}.", [label]),
                    "blue"
                );
            },
        });
    });
})();

// Forms Pro: submission summary on a Lead or Contact (FB-24).
//
// Shows where the person first came from (first form, page, UTM, referrer),
// where they came from last, what they asked for in the latest submission,
// and every submission with a link to it.
(function () {
    if (typeof frappe === "undefined" || typeof $ === "undefined") return;

    const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

    function sourceLines(src) {
        const rows = [
            [__("Form"), src.form_title],
            [__("Date"), src.submitted_at ? frappe.datetime.str_to_user(src.submitted_at) : ""],
            [__("Page"), src.page_url],
            [__("Referrer"), src.referrer],
            [__("Source"), src.utm_source],
            [__("Medium"), src.utm_medium],
            [__("Campaign"), src.utm_campaign],
            [__("Term"), src.utm_term],
            [__("Content"), src.utm_content],
            [__("GCLID"), src.gclid],
            [__("Language"), src.language],
        ].filter(([, v]) => v);
        return rows
            .map(([k, v]) => `<div class="small"><span class="text-muted">${esc(k)}:</span> ${esc(v)}</div>`)
            .join("");
    }

    function render(frm, data) {
        frm.dashboard.parent.find(".fp-summary-section").remove();
        if (!data) return;
        const link = (s) =>
            `/forms/manage/${encodeURIComponent(s.form)}/submissions?submission=${encodeURIComponent(s.submission)}`;
        const request = (data.request || [])
            .map((a) => `<div class="small"><span class="text-muted">${esc(a.label)}:</span> ${esc(a.value)}</div>`)
            .join("");
        const list = (data.submissions || [])
            .map(
                (s) =>
                    `<li class="small"><a href="${link(s)}" target="_blank" rel="noopener">${esc(
                        s.form_title
                    )}</a> <span class="text-muted">${esc(
                        s.submitted_at ? frappe.datetime.str_to_user(s.submitted_at) : ""
                    )}</span></li>`
            )
            .join("");
        const html = `<div class="fp-submission-summary row">
            <div class="col-sm-4"><h6>${esc(__("Original source"))}</h6>${sourceLines(data.original)}</div>
            <div class="col-sm-4"><h6>${esc(__("Latest source"))}</h6>${sourceLines(data.latest)}</div>
            <div class="col-sm-4"><h6>${esc(__("Latest request"))}</h6>${request || `<div class="small text-muted">-</div>`}</div>
            <div class="col-sm-12" style="margin-top:8px"><h6>${esc(
                __("Form submissions ({0})", [data.count])
            )}</h6><ul style="padding-left:16px;margin:0">${list}</ul></div>
        </div>`;
        frm.dashboard.add_section(html, __("Form submissions"), "custom fp-summary-section");
        frm.dashboard.show();
    }

    for (const doctype of ["Lead", "Contact"]) {
        frappe.ui.form.on(doctype, "refresh", function (frm) {
            if (frm.is_new()) return;
            const docname = frm.doc.name;
            frappe.call({
                method: "forms_pro.api.submission.get_submission_summary",
                args: { doctype: frm.doc.doctype, docname },
                // The form object is reused for the next record: a late reply for
                // the previous one must not land on this one (review M12).
                callback: (r) => frm.doc.name === docname && render(frm, r && r.message),
            });
        });
    }
})();

// Forms Pro: read back a password a visitor submitted.
//
// Frappe encrypts a Password field and sends the desk `***`; its own eye icon
// only unmasks what is being typed, so a submitted answer cannot be read at
// all. This adds a toolbar action per password field.
//
// The button goes on the toolbar rather than inside the field: Frappe re-renders
// a control's wrapper whenever the form refreshes, which silently removed a
// button appended there. It is offered only on records a form created
// (fp_linked_form); the endpoint also requires access to that form's answers.
(function () {
    if (typeof frappe === "undefined") return;

    $(document).on("form-refresh", function (e, frm) {
        if (!frm || !frm.doc || frm.is_new()) return;
        // Only records a form created; the server refuses everything else (review C1).
        if (!frm.doc.fp_linked_form) return;

        var passwordFields = (frm.meta.fields || []).filter(function (df) {
            return df.fieldtype === "Password";
        });
        if (!passwordFields.length) return;

        passwordFields.forEach(function (df) {
            var label = __("Show {0}", [df.label || df.fieldname]);

            frm.add_custom_button(
                label,
                function () {
                    frappe.call({
                        method: "forms_pro.api.submission.reveal_password_field",
                        args: {
                            doctype: frm.doc.doctype,
                            docname: frm.doc.name,
                            fieldname: df.fieldname,
                        },
                        freeze: true,
                        freeze_message: __("Decrypting…"),
                        callback: function (r) {
                            var value = (r && r.message) || "";
                            if (!value) {
                                frappe.msgprint({
                                    title: df.label || df.fieldname,
                                    message: __("No value was submitted."),
                                });
                                return;
                            }
                            frappe.msgprint({
                                title: df.label || df.fieldname,
                                message:
                                    "<p>" +
                                    __("Submitted value:") +
                                    "</p><pre style='user-select:all'>" +
                                    frappe.utils.escape_html(value) +
                                    "</pre><p class='text-muted small'>" +
                                    __("This reveal has been recorded in the Access Log.") +
                                    "</p>",
                            });
                        },
                    });
                },
                __("Passwords")
            );
        });
    });
})();
