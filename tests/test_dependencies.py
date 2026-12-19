from __future__ import annotations

from importlib.metadata import version


def test_davey_below_0_2():
    """davey 0.2 needs prepare_transition(), which py-cord does not call (Pycord #3442).

    With 0.2.x the DAVE session never becomes ready and voice is silent. If this fails,
    py-cord has probably been updated; verify audio before relaxing the pin.
    """
    major, minor = (int(p) for p in version("davey").split(".")[:2])
    assert (major, minor) < (0, 2)
