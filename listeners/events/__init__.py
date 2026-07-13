from slack_bolt import App

from .app_home_opened import handle_app_home_opened
from .app_mentioned import handle_app_mentioned
from .file_shared import handle_file_shared
from .message import handle_message
from .reaction_added import handle_reaction_added


def register(app: App):
    app.event("app_home_opened")(handle_app_home_opened)
    app.event("app_mention")(handle_app_mentioned)
    app.event("message")(handle_message)
    app.event("reaction_added")(handle_reaction_added)
    app.event("file_shared")(handle_file_shared)
