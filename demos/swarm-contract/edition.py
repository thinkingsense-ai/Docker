"""The free-edition cap on the workflows a customer builds (specification, "Free edition and workflow limits"). Pure functions.

Decided 1 December: the swarm workflow ships in the free edition, and the number a deployment can build is capped. The numbers are straw men to agree.
  * a workflow a customer builds counts; one we ship does not
  * a new version of a workflow already loaded does not count again
  * the open-run cap stops NEW runs; a run that has started always finishes
  * write-back is dry run only in both editions in this release
  * an edition that cannot be read is treated as free: fail closed

This module is the validator's half. The Server must enforce the same rule too, because our validator is not the licence boundary (ask 4).
"""
FREE = "free"
COMMERCIAL = "commercial"
FREE_MAX_WORKFLOWS = 3
FREE_MAX_OPEN_RUNS = 5


class Refusal:
    def __init__(self, code, message):
        self.code, self.message = code, message

    def __repr__(self):
        return f"Refusal({self.code!r}, {self.message!r})"


def edition_of(value):
    """Anything that is not exactly 'commercial' is the free edition."""
    return COMMERCIAL if value == COMMERCIAL else FREE


def built_by_customer(loaded):
    return [d for d in loaded if not d.get("shipped")]


def count(loaded):
    """What the case page shows: for example '2 of 3 workflows built', or 'Commercial: no cap' on the licensed edition."""
    return len(built_by_customer(loaded))


def label(edition, loaded):
    if edition_of(edition) == COMMERCIAL:
        return f"{count(loaded)} workflows built (no cap)"
    return f"{count(loaded)} of {FREE_MAX_WORKFLOWS} workflows built"


def check_load(edition, loaded, new):
    """May `new` (a definition) be loaded beside `loaded` (definitions already loaded)? None when it may, else a Refusal that names the limit
    and the edition that lifts it. Shipped definitions never count, and re-loading an id that is already loaded is a new version, not a new workflow."""
    if edition_of(edition) == COMMERCIAL or new.get("shipped"):
        return None
    if any(d.get("id") == new.get("id") for d in loaded):
        return None
    if count(loaded) >= FREE_MAX_WORKFLOWS:
        return Refusal("workflow_cap", f"The free edition holds {FREE_MAX_WORKFLOWS} workflows you build ({count(loaded)} are loaded). "
                                       "Workflows we ship do not count. The commercial edition has no cap.")
    return None


def check_start(edition, open_runs):
    """May a new run start? `open_runs` is how many are open now. A run already under way is never stopped by this."""
    if edition_of(edition) == COMMERCIAL:
        return None
    if open_runs >= FREE_MAX_OPEN_RUNS:
        return Refusal("open_run_cap", f"The free edition keeps {FREE_MAX_OPEN_RUNS} runs open at a time ({open_runs} are open). "
                                       "Finish or close one, or use the commercial edition.")
    return None


def write_back_allowed(edition):
    """Dry run only, in both editions, in this release."""
    return False
