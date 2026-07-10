from slack_bolt import App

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
