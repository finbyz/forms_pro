// Keep the existing Forms Pro editor isolated inside its launching Desk workspace.
frappe.pages["forms-pro-designer"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("Forms"), single_column: true});
    page.main.addClass("forms-pro-designer");
    const frame = document.createElement("iframe");
    frame.className = "forms-pro-designer-frame";
    frame.title = __("Forms Pro editor");
    page.main.append(frame);
    wrapper.forms_designer = {page, frame};
    page.set_secondary_action(__("Close"), () => frappe.set_route(wrapper.forms_designer.listHref || "/desk/List/Form/List"));
    frame.addEventListener("load", () => {
        followEditorRoute(wrapper);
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
    designer.sidebar = sidebar || "";
    designer.listHref = formListInSidebar(sidebar);
    showFormTitle(designer, name, name);
    frappe.db.get_value("Form", name, "title").then(({message}) => {
        if (message?.title && frappe.get_route()[1] === name) showFormTitle(designer, name, message.title);
    });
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

// Back links open the list inside the sidebar the designer was launched from. The Form
// DocType's slug "form" is also Frappe's standard route word, so use the standard
// List/Form/List spelling, which the router always reads as the Form list.
function formListInSidebar(sidebar) {
    return sidebar && frappe.boot?.module_sidebars?.[sidebar]
        ? `/desk/${frappe.router.shell_slug(sidebar)}/List/Form/List`
        : "/desk/List/Form/List";
}

function showFormTitle(designer, name, title) {
    designer.page.set_title(title);
    designer.page.set_breadcrumbs([
        {label: __("Forms"), href: designer.listHref},
        {label: title, title: name},
    ]);
}

// FB-37: the editor switches forms inside the frame (e.g. after Duplicate) with the History API.
// Follow it, so the Desk URL, title and breadcrumb always name the form on screen.
function followEditorRoute(wrapper) {
    const designer = wrapper.forms_designer;
    const win = designer.frame.contentWindow;
    if (!win || win.__formsDesignerFollow) return;
    win.__formsDesignerFollow = true;
    const sync = () => {
        const match = /\/edit-form\/([^/?#]+)/.exec(win.location.pathname);
        const name = match && decodeURIComponent(match[1]);
        if (!name || name === designer.name || frappe.get_route()[0] !== "forms-pro-designer") return;
        designer.name = name; // The frame already shows it; on_page_show must not reload it.
        frappe.route_flags.replace_route = true;
        frappe.set_route("forms-pro-designer", name, designer.sidebar || "");
    };
    for (const method of ["pushState", "replaceState"]) {
        const original = win.history[method];
        win.history[method] = function (...args) {
            const result = original.apply(this, args);
            setTimeout(sync);
            return result;
        };
    }
    win.addEventListener("popstate", sync);
}
