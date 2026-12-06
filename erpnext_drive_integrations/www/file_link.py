"""Our own link page (P182), opened by a recipient without a sign-in: `/file-link#<secret>` (route rule in
`file_links/hooks.py`). The link's secret is in the address's fragment, which the browser never sends here, so this
page carries no data: its script reads the fragment and asks the three open calls of `file_links/public.py` (the
file's name and size, the one-time code, the download). Staff scripts and styles are left out; the page's own are
inline, so it needs no other address of this site."""
no_cache = 1


def get_context(context):
    context.no_cache = 1
    context.web_include_js = []
    context.web_include_css = []
    return context
