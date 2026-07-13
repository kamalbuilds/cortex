from slack_bolt import App

from .brain_actions import (
    handle_approve_brain_node,
    handle_clear_brain,
    handle_export_brain,
    handle_reject_brain_node,
)
from .decision_actions import (
    handle_discard_decision,
    handle_post_decision_summary,
    handle_write_decision_canvas,
)
from .feedback_buttons import handle_feedback_button
from .incident_actions import (
    handle_open_github_issue,
    handle_page_oncall,
    handle_pin_to_runbook,
    handle_resolve_incident,
)


def register(app: App):
    app.action("feedback")(handle_feedback_button)
    app.action("write_decision_canvas")(handle_write_decision_canvas)
    app.action("post_decision_summary")(handle_post_decision_summary)
    app.action("discard_decision")(handle_discard_decision)
    app.action("approve_brain_node")(handle_approve_brain_node)
    app.action("reject_brain_node")(handle_reject_brain_node)
    app.action("export_brain")(handle_export_brain)
    app.action("clear_brain")(handle_clear_brain)
    app.action("page_oncall")(handle_page_oncall)
    app.action("open_github_issue")(handle_open_github_issue)
    app.action("resolve_incident")(handle_resolve_incident)
    app.action("pin_to_runbook")(handle_pin_to_runbook)

    # Optional product slices (Scribe / Data Desk) soft-register when present.
    try:
        from .scribe_actions import (
            handle_confirm_action_item,
            handle_discard_action_item,
        )

        app.action("confirm_action_item")(handle_confirm_action_item)
        app.action("discard_action_item")(handle_discard_action_item)
    except ImportError:
        pass

    try:
        from .datadesk_actions import (
            handle_datadesk_save_query_canvas,
            handle_datadesk_show_sql,
        )

        app.action("datadesk_show_sql")(handle_datadesk_show_sql)
        app.action("datadesk_save_query_canvas")(handle_datadesk_save_query_canvas)
    except ImportError:
        pass
