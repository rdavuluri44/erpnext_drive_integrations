"""test_readers_last.py in the other order: the outside readers go in before the page is made. On a throwaway authentik of its own.

    SIGNIN_PAGE_THROWAWAY=yes OUTSIDE_READER_THROWAWAY=yes ak shell -c "exec(open('/phone-signin/test_readers_first.py').read())"

Written with AI assistance (Claude).
"""
from pathlib import Path

READERS_FIRST = True
exec(compile(Path('/phone-signin/test_readers_last.py').read_text(), '/phone-signin/test_readers_last.py', 'exec'))
