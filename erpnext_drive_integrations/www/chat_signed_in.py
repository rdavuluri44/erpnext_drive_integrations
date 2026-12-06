"""The phone app's chat sign-in return address (P147), opened in a browser: the app is not installed or Android did not
hand the link to it. The page drops the sign-in answer from the address bar and says to open the app; nothing from
the address is read or kept. It is outside /app because Frappe redirects /app/* to /desk/*, query included (the same
as the mail sign-in's /mail-signed-in, P148)."""
no_cache = 1


def get_context(context):
    return context
