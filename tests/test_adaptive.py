
from workloads.adaptive import AdaptiveController


def response(latency):
    return {
        "status": "accepted",
        "api_latency_ms": latency,
    }


def test_increase():
    controller = AdaptiveController(4)

    controller.observe([response(10)])

    assert controller.window == 2


def test_decrease():
    controller = AdaptiveController(4)
    controller.window = 4

    controller.observe([response(50)])

    assert controller.window == 2
    assert controller.delay == 0.2


def test_upper_bound():
    controller = AdaptiveController(4)

    for _ in range(10):
        controller.observe([response(5)])

    assert controller.window == 4


def test_lower_bound():
    controller = AdaptiveController(4)

    for _ in range(10):
        controller.observe([response(100)])

    assert controller.window == 1
    assert controller.delay == 1.0


def test_hold():
    controller = AdaptiveController(4)
    controller.window = 3

    controller.observe([response(20)])

    assert controller.window == 3


def test_failure():
    controller = AdaptiveController(4)

    decision = controller.observe([
        {"status": "error"}
    ])

    assert decision == "stop"
