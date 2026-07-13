from slack_bolt import App

from .incident_command import handle_incident_command


def register(app: App):
    app.command("/incident")(handle_incident_command)

    try:
        from .scribe_command import handle_scribe_command

        app.command("/scribe")(handle_scribe_command)
    except ImportError:
        pass

    try:
        from .datadesk_command import handle_datadesk_command

        app.command("/datadesk")(handle_datadesk_command)
    except ImportError:
        pass
