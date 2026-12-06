"""The phone sign-up's invitation address (P82, #225 L9), opened in a browser: the app is not installed or Android did
not hand the App Link to it. The invitation's token is in the address's fragment, which the browser never sends here;
the page drops it from the address bar and says to open the app. Nothing from the address is read or kept, and
nothing is used up. Outside /app because Frappe redirects /app/* to /desk/* (as /signed-in, P134)."""
no_cache = 1


def get_context(context):
    return context
