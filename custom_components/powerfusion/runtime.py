"""Lifecycle and serialized, acknowledged energy checkpoints."""
import asyncio
from datetime import datetime, timezone
import logging
from time import monotonic, time

from homeassistant.util.file import WriteError

from .energy_store import write_total

CHECKPOINT_S = 15.
CLOCK_STEP_S = .5
_LOGGER = logging.getLogger(__name__)


class Runtime:
    def __init__(self, hass, path, engine, *, reattached=False):
        self.hass = hass
        self.path = path
        self.engine = engine
        self.reattached = reattached
        self.committed_wh = engine.total_wh
        self.writers = set()
        self.control_writers = set()
        self.observation = getattr(engine, "observation", None)
        self.committed_revision = 0
        self.active = True
        self.pending = None
        self.closing = None
        self.stopping = self.retired = False
        self.next_checkpoint = engine.now + CHECKPOINT_S
        self.storage_error = False
        self._published = None
        self._subscriptions = []
        self.valid_until = None
        self._projection_offset = None
        self.reconcile_sources = None

    def publish(self):
        deadline = self.engine.deadline
        if deadline is None:
            self.valid_until = self._projection_offset = None
        else:
            offset = time() - monotonic()
            if (self._projection_offset is None or self._published[1] != deadline
                    or abs(offset - self._projection_offset) >= CLOCK_STEP_S):
                self._projection_offset = offset
                self.valid_until = datetime.fromtimestamp(offset + deadline, timezone.utc).isoformat()
        values = (self.engine.watts, deadline, self.committed_wh, self.engine.control,
                  self.valid_until, getattr(self.engine, "method", None),
                  deadline is not None and self.engine.va_at is not None)
        if self._published != values:
            self._published = values
            for write in tuple(self.writers):
                write()
        if self.observation is not None and self.observation.refresh(self.engine):
            for write in tuple(self.control_writers):
                write()

    def subscribe(self, entry, unsubscribe):
        def detach():
            nonlocal unsubscribe
            if unsubscribe is not None:
                cleanup, unsubscribe = unsubscribe, None
                cleanup()

        self._subscriptions.append(detach)
        entry.async_on_unload(detach)

    def freeze(self, now):
        if self.active:
            self.active = False
            self.engine.stop(now)
            self.publish()

    def checkpoint_if_due(self, now):
        if (self.active and not self.retired and now >= self.next_checkpoint
                and (self.pending is None or self.pending.done())):
            self.next_checkpoint = now + CHECKPOINT_S
            if self._dirty():
                # Not entry-background work: shutdown/reload must not cancel an
                # executor write and race it with a new runtime or removal.
                self.pending = self.hass.async_create_task(self._save(), "PowerFusion energy checkpoint")

    def _dirty(self):
        return (self.committed_wh != self.engine.total_wh or
                (self.observation is not None and self.committed_revision != self.observation.revision))

    async def _save(self):
        snapshot = self.engine.total_wh
        if not self._dirty():
            return True
        if self.observation is None:
            revision, extra = 0, ()
        else:
            revision, extra = self.observation.revision, (self.observation.horizons.snapshot(),)
        try:
            await self.hass.async_add_executor_job(write_total, self.path, snapshot, *extra)
        except (OSError, ValueError, WriteError):
            if self.observation is not None:
                self.observation.telemetry.storage_errors += 1
            if not self.storage_error:
                _LOGGER.exception("PowerFusion checkpoint failed; keeping the last committed energy")
            self.storage_error = True
            return False
        self.committed_wh = snapshot
        self.committed_revision = revision
        self.storage_error = False
        self.publish()
        return True

    async def flush(self):
        """One shared final attempt, including its failure, per freeze."""
        if self.active:
            raise RuntimeError("runtime must be frozen before flush")
        if self.closing is None and not self.retired:
            self.closing = self.hass.async_create_task(self._finish(), "PowerFusion final checkpoint")
        return await asyncio.shield(self.closing) if self.closing is not None else False

    async def _finish(self):
        if self.pending is not None:
            await asyncio.shield(self.pending)
        return await self._save()

    def resume_failed_unload(self, now):
        # HA may keep a failed-unload entry until restart. Preserve the tail in
        # RAM and let the existing timer retry saving it, but never backfill.
        if not self.stopping and not self.retired:
            self.closing = None
            self.next_checkpoint = now
            # A queued HA notification received while frozen cannot seed the
            # resumed session, even if its callback runs after this point.
            self.engine.invalidate(now, self.engine.status)
            if self.reconcile_sources is not None:
                self.reconcile_sources(now)
            self.active = True

    async def retire(self, now):
        """HA can explicitly remove an entry even when unloading failed."""
        self.retired = True  # prevent a late stop callback from starting I/O
        self.freeze(now)
        for detach in self._subscriptions:
            detach()
        self._subscriptions.clear()
        if self.closing is not None:
            await asyncio.shield(self.closing)
        if self.pending is not None:
            await asyncio.shield(self.pending)
