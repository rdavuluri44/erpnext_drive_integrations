"""The vendor's number check page (P184), open to anyone: a vendor opens it from a link or a public QR code, types the
mobile number to check and sends one SMS from that phone. The page calls the two open calls of
`phone_app/vendor_check.py`. Nothing from the address is read or kept. Outside /app because Frappe redirects /app/* to
/desk/*; served at /verify-my-number through the route rule in `phone_app/hooks.py`."""
no_cache = 1


def get_context(context):
    return context
