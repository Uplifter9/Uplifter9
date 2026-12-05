"""Pause / resume / stop for a running production.

Every sub-agent calls checkpoint() before it starts a paid or long step (and the render calls it
between chapters). While paused, checkpoint() waits; after stop it raises Stopped. A step that is
already running at a provider is never interrupted mid-way (that could waste credits) — the pause
takes effect right after it.
"""
import threading

CTL = {}
_lock = threading.Lock()


class Stopped(Exception):
    pass


class Control:
    def __init__(self):
        self.run = threading.Event(); self.run.set(); self.stopped = False; self.on_change = lambda state: None
    @property
    def state(self):
        return 'stopped' if self.stopped else ('running' if self.run.is_set() else 'paused')
    def pause(self):
        if not self.stopped: self.run.clear(); self.on_change(self.state)
    def resume(self):
        if not self.stopped: self.run.set(); self.on_change(self.state)
    def stop(self):
        self.stopped = True; self.run.set(); self.on_change(self.state)
    def checkpoint(self):
        while not self.run.wait(0.5): pass
        if self.stopped: raise Stopped('ההפקה נעצרה לבקשתכם')


def get(jid, create=True):
    with _lock:
        if jid not in CTL and create: CTL[jid] = Control()
        return CTL.get(jid)


def drop(jid):
    with _lock: CTL.pop(jid, None)


NONE = Control()   # for callers without a job (tests, CLI)
