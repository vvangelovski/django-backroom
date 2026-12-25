"""Stands in for the website of a courier, which takes its time to answer."""

import time

DELAY = 1.5


def where_is(order):
    """Where the parcel is. Raises an ``OSError``, as a lost connection would."""
    time.sleep(DELAY)
    return f"On its way to {order.customer.city}"
