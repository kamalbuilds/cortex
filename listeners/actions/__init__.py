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


def register(app: App):
    app.action("feedback")(handle_feedback_button)
    app.action("write_decision_canvas")(handle_write_decision_canvas)
    app.action("post_decision_summary")(handle_post_decision_summary)
    app.action("discard_decision")(handle_discard_decision)
    app.action("approve_brain_node")(handle_approve_brain_node)
    app.action("reject_brain_node")(handle_reject_brain_node)
    app.action("export_brain")(handle_export_brain)
    app.action("clear_brain")(handle_clear_brain)
