class RetryLater(Exception):
    """A send failed in a way that a later attempt can fix."""

    def __init__(self, countdown: float) -> None:
        super().__init__(f"Retry in {countdown:.1f} s.")
        self.countdown = countdown
