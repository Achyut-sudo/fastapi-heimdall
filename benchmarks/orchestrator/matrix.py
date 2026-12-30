from dataclasses import dataclass, field

import catalogue

RESTART_SECONDS = 5
CALIBRATION_SECONDS = 30
SOAK_SEGMENT_SECONDS = 300
EXPIRY_WAIT_SECONDS = 65
RECOVERY_SECONDS = 5
RESTORE_SECONDS = 10
FAILOVER_SLICE_SECONDS = 5
FAILOVER_SECONDS = 90
BURST_SECONDS = 1.5
MIN_RATE_SECONDS = 30
PROFILES = {"full": 1.0, "half": 0.5}


@dataclass(frozen=True, slots=True)
class Options:
    scenarios : tuple[str, ...] = ()
    groups : tuple[str, ...] = ()
    storages : tuple[str, ...] = ()
    workers : tuple[int, ...] = ()
    concurrency : tuple[int, ...] = ()
    runs : int | None = None
    duration : int | None = None
    profile : str = "full"
    burst_repeat : int | None = None

    def __post_init__(self) :
        if self.profile not in PROFILES :
            raise catalogue.CatalogueError(f"unknown profile {self.profile!r}; the profiles are {', '.join(PROFILES)}")
        if self.duration is not None and self.profile != "full" :
            raise catalogue.CatalogueError("--duration and --profile cannot be combined: --duration sets the seconds exactly")
        for storage in self.storages :
            if storage not in catalogue.STORAGES :
                raise catalogue.CatalogueError(f"unknown storage {storage!r}; the storages are {', '.join(catalogue.STORAGES)}")
        if any(type(value) is not int or value < 1 for value in self.workers + self.concurrency) :
            raise catalogue.CatalogueError("--workers and --concurrency take positive whole numbers")
        if self.runs is not None and (type(self.runs) is not int or self.runs < 1) :
            raise catalogue.CatalogueError(f"--runs must be a positive whole number, got {self.runs!r}")
        if self.burst_repeat is not None and (type(self.burst_repeat) is not int or not 1 <= self.burst_repeat <= 500) :
            raise catalogue.CatalogueError(f"--burst-repeat must be a whole number from 1 to 500, got {self.burst_repeat!r}")
        if self.duration is not None and (type(self.duration) is not int or self.duration < 1) :
            raise catalogue.CatalogueError(f"--duration must be a positive number of seconds, got {self.duration!r}")


@dataclass(frozen=True, slots=True)
class Run:
    scenario : dict = field(compare=False, repr=False)
    name : str
    storage : str
    workers : int
    load : tuple[str, float]
    phase : str
    socket_timeout : float | None
    outage : str | None = None

    @property
    def kind(self) -> str :
        if "burst" in self.scenario :
            return "burst"
        if "duration_minutes" in self.scenario :
            return "soak"
        if self.outage is not None :
            return "outage"
        return "rate" if self.load[0] == "rate" else "steady"

    @property
    def tools(self) -> set[str] :
        match self.kind :
            case "burst" :
                return set()
            case "rate" | "soak" :
                return {self.scenario["tool"], "wrk"}
        return {self.scenario["tool"]}

    @property
    def soak_segments(self) -> int :
        return max(1, self.scenario["duration_minutes"] * 60 // SOAK_SEGMENT_SECONDS)

    @property
    def targets(self) -> tuple[str, ...] :
        return tuple(self.scenario.get("targets", catalogue.TARGETS))

    @property
    def path(self) -> str :
        kind, value = self.load
        load = f"c{value}" if kind == "concurrency" else f"r{round(value * 100)}"
        parts = [self.name, self.storage, f"w{self.workers}-{load}"]
        if self.phase != "steady" :
            parts.append(self.phase)
        if "socket_timeouts" in self.scenario :
            parts.append("timeout-default" if self.socket_timeout is None else f"timeout-{self.socket_timeout}s")
        if self.outage is not None :
            parts.append(self.outage)
        return "/".join(parts)

    def timing(self, options : Options) -> dict :
        timing = dict(self.scenario["timing"])
        factor = PROFILES[options.profile]
        timing["warmup_seconds"] = round(timing["warmup_seconds"] * factor)
        timing["run_seconds"] = max(1, round(timing["run_seconds"] * factor))
        if options.runs is not None :
            timing["runs"] = options.runs
        if options.duration is not None :
            timing["run_seconds"] = options.duration
        if "burst" in self.scenario :
            timing["burst_repeat"] = options.burst_repeat or self.scenario["burst"]["repeat"]
        return timing

    def estimated_seconds(self, options : Options) -> int :
        timing = self.timing(options)
        match self.kind :
            case "burst" :
                return RESTART_SECONDS + round(timing["burst_repeat"] * BURST_SECONDS)
            case "soak" :
                return RESTART_SECONDS + CALIBRATION_SECONDS + timing["warmup_seconds"] + self.soak_segments * SOAK_SEGMENT_SECONDS + EXPIRY_WAIT_SECONDS
            case "outage" :
                during = FAILOVER_SECONDS if self.outage == "failover" else timing["run_seconds"]
                measured = 2 * timing["run_seconds"] + during + RECOVERY_SECONDS + RESTORE_SECONDS
            case "rate" :
                measured = timing["runs"] * timing["run_seconds"] + CALIBRATION_SECONDS // len(self.targets)
            case _ :
                measured = timing["runs"] * timing["run_seconds"]
        return RESTART_SECONDS + len(self.targets) * (timing["warmup_seconds"] + measured)


@dataclass(frozen=True, slots=True)
class Skipped:
    name : str
    reason : str


def _narrow(name : str, label : str, own : list, chosen : tuple) -> tuple[list, Skipped | None] :
    if not chosen :
        return list(own), None
    kept = [value for value in own if value in chosen]
    if kept :
        return kept, None
    own_text = ", ".join(str(value) for value in own)
    chosen_text = ", ".join(str(value) for value in chosen)
    return [], Skipped(name, f"{label}: the scenario runs with {own_text}; the selection asks for {chosen_text}")


def expand(scenarios : dict[str, dict], options : Options) -> tuple[list[Run], list[Skipped]] :
    selected = catalogue.select(scenarios, names=list(options.scenarios) or None, groups=list(options.groups) or None)
    runs, skipped = [], []
    for scenario in selected :
        name = scenario["name"]
        storages, problem = _narrow(name, "storages", scenario["storages"], options.storages)
        if problem is None :
            workers, problem = _narrow(name, "workers", scenario["workers"], options.workers)
        if problem is None :
            if scenario["tool"] == "wrk2" :
                loads = [("rate", rate) for rate in scenario["rates"]]
            else :
                levels, problem = _narrow(name, "concurrency", scenario["concurrency"], options.concurrency)
                loads = [("concurrency", level) for level in levels]
        if problem is not None :
            skipped.append(problem)
            continue
        timeouts = scenario.get("socket_timeouts", [None])
        excluded = {(entry["storage"], entry["workers"]): entry["reason"] for entry in scenario.get("exclude", [])}
        if scenario["tool"] == "wrk2" and "duration_minutes" not in scenario :
            seconds = Run(scenario, name, "memory", 1, loads[0] if loads else ("rate", 0.0), scenario["phases"][0], None).timing(options)["run_seconds"]
            if seconds < MIN_RATE_SECONDS :
                skipped.append(Skipped(name, f"rate runs need at least {MIN_RATE_SECONDS} s each (wrk2 calibrates for its first ~10 s); the selection gives {seconds} s"))
                continue
        for storage in storages :
            for worker_count in workers :
                if (storage, worker_count) in excluded :
                    skipped.append(Skipped(f"{name}/{storage}/w{worker_count}", excluded[(storage, worker_count)]))
                    continue
                for load in loads :
                    for phase in scenario["phases"] :
                        for timeout in timeouts :
                            for outage in scenario.get("outages", {}).get(storage, [None]) :
                                runs.append(Run(scenario, name, storage, worker_count, load, phase, timeout, outage))
    return runs, skipped


def describe(runs : list[Run], skipped : list[Skipped], options : Options) -> str :
    lines = []
    total = 0
    for run in runs :
        seconds = run.estimated_seconds(options)
        total += seconds
        lines.append(f"  {run.path}  (~{seconds // 60} min {seconds % 60:02d} s)")
    header = [f"{len(runs)} runs, about {total // 3600} h {total % 3600 // 60:02d} min"]
    if skipped :
        header.append(f"{len(skipped)} skipped:")
        header.extend(f"  {item.name}: {item.reason}" for item in skipped)
    return "\n".join(header + ["runs:"] + lines)
