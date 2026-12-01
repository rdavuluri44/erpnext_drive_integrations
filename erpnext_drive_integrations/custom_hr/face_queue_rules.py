"""Framework-independent parts of the face capture queue (P95), shared by the service and its tests."""

RETENTION_DAYS = 30  # a rejected capture keeps its photograph this long (owner, 26 November 2026)
# 'Checking' (P158): a synced capture whose server re-check runs in the background; nobody may decide it yet.
STATES = ('Checking', 'Needs review', 'Matched', 'Resolved', 'Rejected')
CHECKING = 'Checking'


def roster_note(deployed, not_enrolled, needs_re_enrolment):
    """What the project manager should know about the workers behind a capture that was not recognised."""
    if not deployed:
        return 'No workers are deployed on this project.'
    parts = []
    if not_enrolled:
        parts.append(f'{not_enrolled} of {deployed} workers deployed on the project have no face enrolled')
    if needs_re_enrolment:
        parts.append(f'{needs_re_enrolment} need to enrol again (the face model changed)')
    return '; '.join(parts) + '.' if parts else ''


def crowd_note(crowd):
    """Test sites only: say when a synthetic stranger of the test crowd came out on top."""
    if not crowd or not crowd.get('wins'):
        return ''
    return f"Test crowd: synthetic stranger #{crowd['index']} scored {crowd['closest']} (would have been the wrong person)."


def join_notes(*notes):
    return ' '.join(n.strip() for n in notes if n and n.strip())[:1000]
