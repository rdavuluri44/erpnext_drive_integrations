"""Read-only checks to run before a release (P141 review).

`users_restricted_to_network(network)`: since the ERP's web server takes a request's address from the proxy's
X-Forwarded-For (UPSTREAM_REAL_IP_* in the ERP stack), Frappe sees each person's own address, no longer the proxy's.
A user whose "Restrict IP" (User.restrict_ip) names the proxy's network could sign in before and is refused after.
Run before the release that brings it, with the workspace network of that server:

    bench --site <site> execute erpnext_drive_integrations.operations.release_checks.users_restricted_to_network \\
        --kwargs "{'network': '10.44.0.0/24'}"

It answers [{user, restrict_ip}] and changes nothing. Fix each listed user's restriction (their real addresses) before
the release, or leave it empty.
"""
import ipaddress

MAX_HOSTS = 1 << 16  # a larger network is checked by its range only


def names_network(restrict_ip, network):
    """Whether a "Restrict IP" value names an address in `network`. Since 16.69.1 each comma-separated entry is a
    network or an address (`10.44.0.0/16`); it counts when it overlaps. Before, it was the beginning of an address (`10.44.`):
    the update rewrites those it can read, and one it cannot lets nobody in, so such an entry is still named here."""
    net = ipaddress.ip_network(network, strict=False)
    for entry in str(restrict_ip or '').replace('\n', ',').split(','):
        entry = entry.strip()
        if not entry:
            continue
        try:
            if ipaddress.ip_network(entry, strict=False).overlaps(net):
                return True
            continue
        except ValueError:
            pass
        if net.num_addresses <= MAX_HOSTS:
            if any(str(address).startswith(entry) for address in net):
                return True
        elif str(net.network_address).startswith(entry) or str(net.broadcast_address).startswith(entry):
            return True
    return False


def users_restricted_to_network(network):
    import frappe
    rows = frappe.get_all('User', filters={'enabled': 1, 'restrict_ip': ['is', 'set']}, fields=['name', 'restrict_ip'])
    return [{'user': r.name, 'restrict_ip': r.restrict_ip} for r in rows if names_network(r.restrict_ip, network)]


def outgoing_mail():
    """P261 (15 December 2026): the outgoing mail server answers from this ERP role (the noreply sender's own TLS
    session and a NOOP; no message is sent). Production sent no mail for a month while its ERP roles had no route
    to the mail server; this check runs after every release in each ERP role that sends mail
    (`tools/check_erp_mail.py`). Answers {"ok": bool, "problem": text or None} and changes nothing."""
    from erpnext_drive_integrations.onboarding import monitor
    problem = monitor.sender_problem()
    return {'ok': problem is None, 'problem': problem}
