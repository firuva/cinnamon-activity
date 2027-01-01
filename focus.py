class Focus:
    """Keep the last confirmed app until a new one stays for ten seconds."""
    def __init__(self):
        self.app = self.started = self.pending = self.since = None
        self.initial = True

    def sample(self, app, now):
        key = app.app_id if app else ''
        if key == (self.app.app_id if self.app else ''):
            self.pending = None
        else:
            if self.pending != key:
                self.pending, self.since = key, now
            if self.initial or now - self.since >= 10:
                self.initial = False
                self.app, self.started = app, self.since if app else None
                self.pending = None
        return self.app, self.started
