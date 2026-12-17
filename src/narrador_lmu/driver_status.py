"""Normalize LMU finish states without altering classification data."""


def terminal_status(value):
    status = str(value or '').strip().casefold()
    if status.startswith('fstat_'):
        status = status[6:]
    return status in ('dnf', 'dq', 'dsq', 'retired', 'finished')
