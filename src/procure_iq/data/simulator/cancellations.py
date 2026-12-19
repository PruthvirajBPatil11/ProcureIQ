"""Cancellation estimates per observed cohort; never cancel unavailable units."""

from numpy.random import Generator

from procure_iq.data.simulator.settings import SimulatorSettings


def cancel_units(agent: int, direct: int, rng: Generator, settings: SimulatorSettings) -> tuple[int, int]:
    """Return agent and direct cancellations drawn from currently confirmed units."""
    return (
        int(rng.binomial(agent, settings.cancel_agent_probability)),
        int(rng.binomial(direct, settings.cancel_direct_probability)),
    )
