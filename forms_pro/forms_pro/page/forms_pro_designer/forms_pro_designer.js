// Keep the existing Forms Pro editor isolated inside its launching Desk workspace.
frappe.pages["forms-pro-designer"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("Forms"), single_column: true});
    page.main.addClass("forms-pro-designer");
    const frame = document.createElement("iframe");
    frame.className = "forms-pro-designer-frame";
    frame.title = __("Forms Pro editor");
    page.main.append(frame);
    wrapper.forms_designer = {page, frame};
    page.set_secondary_action(__("Close"), () => frappe.set_route("List", "Form"));
    frame.addEventListener("load", () => {
        frame.contentDocument?.addEventListener("click", event => {
            const link = event.target.closest?.("a[href]");
            if (!link || link.target === "_blank" || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            const url = new URL(link.href, window.location.origin);
            if (url.origin !== window.location.origin || !/^\/(app|desk)(\/|$)/.test(url.pathname)) return;
            event.preventDefault();
            if (/^\/(app|desk)\/?$/.test(url.pathname)) frappe.set_route("List", "Form");
            else frappe.set_route(url.pathname + url.search);
        });
    });
};

frappe.pages["forms-pro-designer"].on_page_show = function (wrapper) {
    const [, name, sidebar] = frappe.get_route();
    if (!name) return frappe.set_route("List", "Form");
    if (sidebar && frappe.boot?.module_sidebars?.[sidebar]) frappe.app?.sidebar?.select_shell(sidebar);
    const designer = wrapper.forms_designer;
    designer.page.set_title(name);
    designer.page.set_breadcrumbs([
        {label: __("Forms"), href: "/app/form"},
        {label: name, title: name},
    ]);
    if (designer.name === name) return;
    const open = () => {
        designer.name = name;
        designer.frame.src = `/forms/edit-form/${encodeURIComponent(name)}`;
    };
    if (designer.name && !designer.frame.contentWindow.dispatchEvent(new Event("beforeunload", {cancelable: true}))) {
        frappe.confirm(__("This form has unsaved changes. Open another form and discard those changes?"), open, () => {
            frappe.set_route("forms-pro-designer", designer.name, sidebar || "");
        });
    } else {
        open();
    }
};
