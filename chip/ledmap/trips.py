"""One train run as a list of legs, and where on the LEDs the train is at a given moment.

A leg is (depart, arrive, route, i, j): from LED route[i] to LED route[j], times in UTC seconds.
"""
DWELL = 20    # seconds at a platform, a guess: the timetable only has whole minutes
APPEAR = 20   # a train shows this long before it leaves its first station ...
LINGER = 40   # ... and this long after it reaches its last


def make_legs(network, line, stops):
    """`stops` is [(station, arrive, depart)]. Leaves out legs that are not on the map."""
    legs = []
    for n in range(len(stops) - 1):
        start, _, depart = stops[n]
        end, arrive, leave = stops[n + 1]
        way = network.find(line, start, end)
        if way:
            if n + 2 < len(stops):  # stand still for a moment before leaving again
                arrive = min(arrive, max(leave - DWELL, (depart + arrive) // 2))
            legs.append((depart, arrive) + way)
    return legs


def locate(legs, now):
    """(route, position on it), or None when the train is not running."""
    if not legs or now < legs[0][0] - APPEAR:
        return None
    for depart, arrive, route, i, j in legs:
        if now < depart:
            return route, i
        if now < arrive:
            return route, i + int((now - depart) / (arrive - depart) * (j - i) + 0.5)
    return (route, j) if now < arrive + LINGER else None
