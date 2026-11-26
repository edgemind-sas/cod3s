"""Engine-independent Monte Carlo simulation parameters.

``MCSimulationParam`` and its sampling schedule describe a simulation
campaign without naming an engine. Engine-specific extensions (for instance
``PycMCSimulationParam``) derive from it in their own package.
"""

import typing

import numpy as np
import pydantic


class InstantLinearRange(pydantic.BaseModel):
    """A class representing a linear range of time instants for simulation.

    This class defines a linear sequence of time points between a start and end time,
    useful for specifying measurement or observation points in a simulation.

    Attributes:
        start (float): The starting time point of the range
        end (float): The ending time point of the range
        nvalues (int): Number of values to generate in the range

    Example:
        >>> range = InstantLinearRange(start=0, end=100, nvalues=5)
        >>> range.get_instants_list()
        [0.0, 25.0, 50.0, 75.0, 100.0]
    """

    start: float = pydantic.Field(..., description="Starting time point")
    end: float = pydantic.Field(..., description="Ending time point")
    nvalues: int = pydantic.Field(..., description="Number of time points to generate")

    def get_instants_list(self):
        """Generate a list of evenly spaced time instants.

        Returns:
            list[float]: A list of time points. If nvalues <= 1, returns [end],
                        otherwise returns nvalues evenly spaced points from start to end.
        """
        if self.nvalues <= 1:
            return [self.end]
        else:
            return list(np.linspace(self.start, self.end, self.nvalues))


class MCSimulationParam(pydantic.BaseModel):
    """Configuration parameters for Monte Carlo simulations.

    This class defines the parameters needed to run Monte Carlo simulations,
    including number of runs, measurement schedule, time units, and random seed.

    Attributes:
        nb_runs (int): Number of simulation runs to perform. Defaults to 1.
        schedule (List[Union[InstantLinearRange, float]]): List of time points or ranges
            at which to take measurements. Defaults to [100].
        time_unit (Optional[str]): Unit of time for the simulation (e.g., 'h', 'd', 'y').
            Defaults to None.
        seed (Any): Random seed for reproducible simulations. Defaults to None.

    Example:
        >>> params = MCSimulationParam(
        ...     nb_runs=1000,
        ...     schedule=[0, InstantLinearRange(start=0, end=100, nvalues=11)],
        ...     time_unit='h',
        ...     seed=42
        ... )
    """

    nb_runs: int = pydantic.Field(1, description="Number of simulation runs to perform")
    schedule: typing.List[typing.Union[InstantLinearRange, float]] = pydantic.Field(
        [100], description="List of measurement time points or ranges"
    )
    time_unit: typing.Optional[str] = pydantic.Field(
        None, description="Time unit for simulation (e.g., 'h', 'd', 'y')"
    )
    rng: str = pydantic.Field("yarn5", description="Random Number Generators name")
    rng_bloc_size: int = pydantic.Field(1000, description="Bloc size for parallel RNG")

    seed: typing.Any = pydantic.Field(
        None, description="Random seed for reproducibility"
    )

    def get_instants_list(self):
        """Generate a sorted list of all measurement time points.

        This method processes the schedule attribute to create a complete list of
        time points at which measurements should be taken. It handles both individual
        time points and InstantLinearRange objects.

        Returns:
            List[float]: Sorted list of all measurement time points.

        Example:
            >>> params = MCSimulationParam(schedule=[
            ...     0,
            ...     InstantLinearRange(start=0, end=10, nvalues=3),
            ...     15
            ... ])
            >>> params.get_instants_list()
            [0, 0, 5, 10, 15]
        """
        instants = []
        for sched in self.schedule:
            if isinstance(sched, InstantLinearRange):
                instants.extend(sched.get_instants_list())
            else:
                instants.append(sched)

        return sorted(instants)
