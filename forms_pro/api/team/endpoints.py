"""Team management.

Two roles: Admin and Member.

  * Member - can see the team and its forms.
  * Admin  - everything a member can do, plus rename the team and manage members.
  * Owner  - always an Admin, cannot be removed or demoted.

Authorisation goes through forms_pro.utils.team_access rather than
frappe.has_permission, because the `Forms Pro User` role grants doctype-level
read/write on FP Team to every Forms Pro user, member or not.
"""

import frappe
from frappe import _
from frappe.core.api.user_invitation import invite_by_email
from frappe.core.doctype.user_invitation.user_invitation import UserInvitation

from forms_pro.api.user import get_user
from forms_pro.forms_pro.doctype.fp_team.fp_team import (
    ROLE_ADMIN,
    ROLE_MEMBER,
    FPTeam,
    GetTeamMembersResponse,
)
from forms_pro.utils.team_access import (
    assert_role_value,
    require_admin,
    require_member,
    require_owner,
)
from forms_pro.utils.teams import (
    GetTeamFormsResponseSchema,
    set_current_team,
)
from forms_pro.utils.teams import (
    get_team_forms as get_team_forms_utils,
)

# ---------------------------------------------------------------- reading


@frappe.whitelist()
def get_team_for_manage(team_id: str) -> dict:
    """Team details plus the caller's own role, so the UI knows what to show."""
    team = require_member(team_id)
    me = frappe.session.user
    return {
        "name": team.name,
        "team_name": team.team_name,
        "logo": team.logo,
        "owner": team.owner,
        "my_role": team.get_role(me) or ROLE_ADMIN,
        "is_owner": team.owner == me,
        "member_count": len(team.users or []),
    }


@frappe.whitelist()
def get_team_members(team_id: str) -> list[GetTeamMembersResponse]:
    """The team roster. Members only."""
    team = require_member(team_id)
    return team.team_members


@frappe.whitelist()
def get_team_forms(team_id: str) -> list[GetTeamFormsResponseSchema]:
    """Forms belonging to the team. Members only - this used to be unguarded."""
    require_member(team_id)
    return get_team_forms_utils(team_id=team_id)


@frappe.whitelist()
def get_users_for_team_addition(team_id: str | None = None) -> list[dict]:
    """Active system users who are not yet members. Admins only."""
    if not team_id:
        from forms_pro.utils.teams import get_current_team_id
        team_id = get_current_team_id(frappe.session.user)
    if not team_id:
        return []

    team = require_admin(team_id)

    existing_members = {member.user for member in (team.users or [])}
    existing_members.add("Guest")

    users = frappe.get_all(
        "User",
        filters={"enabled": 1, "name": ["!=", "Guest"]},
        fields=["name", "full_name", "user_image"],
        order_by="full_name asc",
    )

    return [
        {
            "label": u.full_name or u.name,
            "value": u.name,
            "email": u.name,
            "user_image": u.user_image,
        }
        for u in users
        if u.name not in existing_members
    ]


@frappe.whitelist()
def get_teams_for_team_addition(team_id: str | None = None) -> list[dict]:
    """Teams whose members the caller may bring into this team.

    Only teams the caller administers are listed, because those are the only
    ones `add_team_to_team` accepts. Anything wider would show the names and
    email addresses of other organisations' members.
    """
    if not team_id:
        from forms_pro.utils.teams import get_current_team_id
        team_id = get_current_team_id(frappe.session.user)
    if not team_id:
        return []

    team = require_admin(team_id)
    existing_members = {member.user for member in (team.users or [])}

    result = []
    for source in _teams_administered_by(frappe.session.user, exclude=team_id):
        members = []
        for m in (source.users or []):
            if not m.user or m.user == "Guest":
                continue
            u = get_user(m.user) or {"full_name": m.user, "user_image": None}
            members.append({
                "email": m.user,
                "full_name": u.get("full_name") or m.user,
                "user_image": u.get("user_image"),
                "role": m.role or ROLE_MEMBER,
                "is_existing": m.user in existing_members,
            })

        result.append({
            "name": source.name,
            "team_name": source.team_name,
            "logo": source.logo,
            "total_members": len(members),
            "new_members_count": sum(1 for m in members if not m["is_existing"]),
            "members": members,
        })

    return result


def _teams_administered_by(user: str, exclude: str | None = None) -> list:
    """FP Team documents the user may administer. System Managers see every team."""
    if "System Manager" in frappe.get_roles(user):
        names = frappe.get_all("FP Team", pluck="name", order_by="team_name asc")
    else:
        from forms_pro.utils.teams import get_user_teams

        names = [team.get("name") for team in get_user_teams(user)]

    teams = []
    for name in names:
        if name == exclude:
            continue
        team = frappe.get_doc("FP Team", name)
        if team.is_admin(user) or "System Manager" in frappe.get_roles(user):
            teams.append(team)
    return teams


# ---------------------------------------------------------------- lifecycle


@frappe.whitelist(methods=["POST"])
def create_team(team_name: str, logo_url: str | None = None) -> FPTeam:
    """Create a team. The creator becomes its owner and first admin."""
    team_name = (team_name or "").strip()
    if not team_name:
        frappe.throw(_("Please enter a team name."), frappe.ValidationError)

    team: FPTeam = frappe.new_doc("FP Team")
    team.team_name = team_name
    if logo_url:
        team.logo = logo_url
    team.insert()
    return team


@frappe.whitelist(methods=["POST"])
def save(team_id: str, fields: dict) -> None:
    """Update team details. Admins only."""
    ALLOWED_SAVE_FIELDS = ("team_name", "logo")

    team = require_admin(team_id)

    for key, value in (fields or {}).items():
        if key not in ALLOWED_SAVE_FIELDS:
            frappe.throw(_("Field '{0}' is not allowed").format(key), frappe.ValidationError)
        if key == "team_name" and not (value or "").strip():
            frappe.throw(_("Team name cannot be empty."), frappe.ValidationError)
        setattr(team, key, value)

    team.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def delete_team(team_id: str) -> dict:
    """
    Delete a team. Owner only.

    Refuses while forms still belong to it - deleting would orphan them and
    their submissions.
    """
    team = require_owner(team_id)

    form_count = frappe.db.count("Form", {"linked_team_id": team_id})
    if form_count:
        frappe.throw(
            _("This team still has {0} form(s). Move or delete them first.").format(form_count),
            frappe.ValidationError,
        )

    members = [m.user for m in team.users or []]
    frappe.delete_doc("FP Team", team_id, ignore_permissions=True)

    # Anyone whose current team was this one gets re-pointed on next read.
    for user in members:
        if frappe.defaults.get_user_default("current_team", user) == team_id:
            frappe.defaults.clear_user_default("current_team", user)

    return {"deleted": team_id}


@frappe.whitelist(methods=["POST"])
def leave_team(team_id: str) -> dict:
    """Leave a team. The owner must transfer ownership or delete it instead."""
    team = require_member(team_id)
    me = frappe.session.user

    if team.owner == me:
        frappe.throw(
            _("You own this team. Delete it instead, or transfer it first."),
            frappe.ValidationError,
        )

    team.remove_from_team(me)
    if frappe.defaults.get_user_default("current_team", me) == team_id:
        frappe.defaults.clear_user_default("current_team", me)

    return {"left": team_id}


@frappe.whitelist(methods=["POST"])
def switch_team(team_id: str) -> None:
    """Make a team the caller's current team. Members only."""
    require_member(team_id)
    set_current_team(team_id, frappe.session.user)


# ---------------------------------------------------------------- membership


@frappe.whitelist(methods=["POST"])
def add_team_member(team_id: str | None = None, user_email: str | None = None, role: str = ROLE_MEMBER) -> None:
    """Add an existing Frappe user to the team. Admins only."""
    if not team_id:
        from forms_pro.utils.teams import get_current_team_id
        team_id = get_current_team_id(frappe.session.user)
    if not team_id:
        frappe.throw(_("Team ID is required"), frappe.ValidationError)

    team = require_admin(team_id)
    assert_role_value(role)

    if not user_email:
        frappe.throw(_("User email is required"), frappe.ValidationError)

    if not frappe.db.exists("User", user_email):
        frappe.throw(_("User {0} does not exist").format(user_email), frappe.DoesNotExistError)

    if team.is_team_member(user_email):
        frappe.throw(_("User is already a member of the team"), frappe.DuplicateEntryError)

    team.add_to_team(user_email, role=role)
    team.save(ignore_permissions=True)

    if not frappe.defaults.get_user_default("current_team", user_email):
        set_current_team(team_id, user_email)


@frappe.whitelist(methods=["POST"])
def add_team_to_team(
    team_id: str | None = None,
    source_team_id: str | None = None,
    user_emails: list[str] | str | None = None,
    form_id: str | None = None,
    grant_form_access: bool | str = False,
    allow_edit: bool | str = False,
) -> dict:
    """Add members of another team to this team, optionally sharing a form with them.

    The caller must administer both teams, and the form must belong to the
    target team. Shared members can read the form; editing is opt-in.
    """
    if not team_id:
        from forms_pro.utils.teams import get_current_team_id
        team_id = get_current_team_id(frappe.session.user)
    if not team_id:
        frappe.throw(_("Team ID is required"), frappe.ValidationError)

    team = require_admin(team_id)

    if not source_team_id:
        frappe.throw(_("Source team is required"), frappe.ValidationError)

    if not frappe.db.exists("FP Team", source_team_id):
        frappe.throw(_("Source team does not exist"), frappe.DoesNotExistError)

    # Pulling people out of a team needs authority over that team too.
    source_team = require_admin(source_team_id)

    grant_form_access = _as_bool(grant_form_access)
    allow_edit = _as_bool(allow_edit)

    form_doc = _form_of_team(form_id, team_id) if form_id else None
    if form_doc is not None:
        frappe.has_permission("Form", "write", doc=form_doc.name, throw=True)
        if grant_form_access:
            frappe.has_permission("Form", "share", doc=form_doc.name, throw=True)

    if isinstance(user_emails, str):
        import json
        try:
            user_emails = json.loads(user_emails)
        except Exception:
            user_emails = [user_emails]
        if isinstance(user_emails, str):
            user_emails = [user_emails]

    target_emails = set(user_emails) if user_emails else None
    existing_members = {member.user for member in (team.users or [])}

    added = []
    # Everyone picked from the source team, new to this team or not: members
    # who are already here still get the form when access is granted.
    selected = []
    for member in source_team.users or []:
        user_email = member.user
        if not user_email or user_email == "Guest":
            continue
        if target_emails is not None and user_email not in target_emails:
            continue
        if not frappe.db.exists("User", user_email):
            continue
        selected.append(user_email)
        if user_email in existing_members:
            continue

        team.add_to_team(user_email, role=ROLE_MEMBER)
        existing_members.add(user_email)
        added.append(user_email)

        if not frappe.defaults.get_user_default("current_team", user_email):
            set_current_team(team_id, user_email)

    if added:
        team.save(ignore_permissions=True)

    assigned_team_names = None
    if form_doc is not None:
        import json
        meta = _form_metadata(form_doc)
        additional_teams = meta.get("additional_teams", [])
        if not isinstance(additional_teams, list):
            additional_teams = []
        if source_team_id != form_doc.linked_team_id and source_team_id not in additional_teams:
            additional_teams.append(source_team_id)
            meta["additional_teams"] = additional_teams
            form_doc.metadata = json.dumps(meta)
            form_doc.save()

        from forms_pro.api.form.endpoints import _get_form_assigned_team_names
        assigned_team_names = _get_form_assigned_team_names(form_doc)

        if grant_form_access and selected:
            from frappe.share import add_docshare
            for u in selected:
                add_docshare(
                    doctype="Form",
                    name=form_doc.name,
                    user=u,
                    read=1,
                    write=1 if allow_edit else 0,
                    share=0,
                    submit=0,
                    flags={"ignore_share_permission": True},
                )

    return {
        "added_count": len(added),
        "added_users": added,
        "shared_count": len(selected) if form_doc is not None and grant_form_access else 0,
        "team_name": source_team.team_name,
        "assigned_team_names": assigned_team_names,
    }


def _as_bool(value) -> bool:
    if isinstance(value, str):
        return value.lower() in ("true", "1", "yes")
    return bool(value)


def _form_metadata(form_doc) -> dict:
    import json

    raw = form_doc.metadata
    if not raw:
        return {}
    try:
        meta = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception:
        return {}
    return meta if isinstance(meta, dict) else {}


def _form_of_team(form_id: str, team_id: str):
    """The form, but only if it belongs to this team (its own or an added one)."""
    if not frappe.db.exists("Form", form_id):
        frappe.throw(_("Form not found"), frappe.DoesNotExistError)
    form_doc = frappe.get_doc("Form", form_id)
    if form_doc.linked_team_id != team_id and team_id not in _form_metadata(form_doc).get("additional_teams", []):
        frappe.throw(_("This form does not belong to the team"), frappe.PermissionError)
    return form_doc


@frappe.whitelist(methods=["POST"])
def remove_member_from_team(team_id: str, member_email: str) -> None:
    """Remove a member. Admins only. The owner cannot be removed."""
    team = require_admin(team_id)
    team.remove_from_team(member_email)

    if frappe.defaults.get_user_default("current_team", member_email) == team_id:
        frappe.defaults.clear_user_default("current_team", member_email)


@frappe.whitelist(methods=["POST"])
def set_member_role(team_id: str, member_email: str, role: str) -> None:
    """Promote or demote a member. Admins only."""
    team = require_admin(team_id)
    assert_role_value(role)
    team.set_member_role(member_email, role)


@frappe.whitelist(methods=["POST"])
def toggle_can_edit_team(team_id: str, member_email: str) -> None:
    """
    Flip a member between Admin and Member.

    Kept for the existing UI; set_member_role is the explicit version and is
    preferable because a toggle depends on state the caller cannot see.
    """
    team = require_admin(team_id)
    current = team.get_role(member_email)
    if current is None:
        frappe.throw(_("User is not a member of this team"), frappe.DoesNotExistError)

    team.set_member_role(
        member_email, ROLE_MEMBER if current == ROLE_ADMIN else ROLE_ADMIN
    )


# ---------------------------------------------------------------- invitations


@frappe.whitelist(methods=["POST"])
def invite_team_members(team_id: str, emails: list[str]) -> None:
    """Invite people by email. Admins only."""
    require_admin(team_id)

    if not emails:
        frappe.throw(_("Please provide at least one email address."), frappe.ValidationError)

    invite_by_email(
        emails=", ".join(emails),
        roles=["Forms Pro User"],
        redirect_to_path=(
            "/api/v2/method/forms_pro.api.team.add_member_to_team_via_invitation"
            f"?team_id={team_id}"
        ),
        app_name="forms_pro",
    )


@frappe.whitelist()
def add_member_to_team_via_invitation(team_id: str, invite_id: str | None = None) -> None:
    """
    Land here when an invitation is accepted.

    Reached by redirect (a GET), so this must not be POST-only. Authorisation
    comes from the invitation itself, not the caller's session.
    """
    invite_id = invite_id or frappe.form_dict.get("id")
    if not invite_id:
        frappe.throw(_("Invitation id is required"), frappe.PermissionError)

    invite: UserInvitation = frappe.get_doc("User Invitation", invite_id)

    if invite.status != "Accepted":
        frappe.throw(_("Invitation not accepted"), frappe.PermissionError)

    team: FPTeam = frappe.get_doc("FP Team", team_id)

    # The person who sent the invite must still be entitled to add members.
    if not team.is_admin(invite.invited_by):
        frappe.throw(
            _("Whoever sent this invitation can no longer add members to the team."),
            frappe.PermissionError,
        )

    if not frappe.db.exists("User", invite.email):
        frappe.throw(_("User not found"), frappe.DoesNotExistError)

    if not team.is_team_member(invite.email):
        team.add_to_team(invite.email, role=ROLE_MEMBER)
        team.save(ignore_permissions=True)
        set_current_team(team_id, invite.email)

    frappe.local.response["type"] = "redirect"
    frappe.local.response["location"] = "/forms"
