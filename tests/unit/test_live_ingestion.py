import asyncio

from app.services.live_ingestion import LiveIngestionManager


def test_bounded_backlog_and_shutdown_keep_capacity_until_source_exits():
    async def run():
        blocked = asyncio.Event()
        entered = asyncio.Event()
        consumer_entered = asyncio.Event()
        release_consumer = asyncio.Event()
        closed = asyncio.Event()
        seen = []

        class Source:
            def __init__(self): self.count = 0
            async def read(self):
                self.count += 1
                if self.count <= 50:
                    return str(self.count).encode()
                entered.set()
                await blocked.wait()
                return None
            async def close(self): closed.set()

        async def consume(frame):
            seen.append(frame)
            consumer_entered.set()
            await release_consumer.wait()

        manager = LiveIngestionManager(1, 100, .01, .02)
        session = manager.start(lambda: asyncio.sleep(0, result=Source()), consume)
        await asyncio.wait_for(consumer_entered.wait(), 1)
        await asyncio.wait_for(entered.wait(), 1)
        assert session.snapshot()['frames_dropped'] > 0
        assert manager.start(None, None) is None
        session.request_stop()
        release_consumer.set()
        assert not await session.wait(.01)
        assert manager.start(None, None) is None
        blocked.set()
        assert await session.wait(1)
        assert closed.is_set()
        assert session.snapshot()['state'] == 'stopped'
        assert len(seen) == 1
        assert await manager.shutdown(1)
    asyncio.run(run())


def test_reconnect_generation_size_limit_and_sanitized_failure():
    async def run():
        seen = []
        second_seen = asyncio.Event()
        hold = asyncio.Event()
        attempts = 0
        closed = []

        class Source:
            def __init__(self, index): self.index = index; self.reads = 0
            async def read(self):
                self.reads += 1
                if self.index == 1:
                    return b'oversized'
                if self.reads == 1:
                    return b'ok'
                await hold.wait()
                return None
            async def close(self): closed.append(self.index)

        async def factory():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ValueError('secret credential')
            return Source(attempts - 1)

        async def consume(frame):
            seen.append(frame)
            second_seen.set()

        manager = LiveIngestionManager(1, 4, .001, .002)
        session = manager.start(factory, consume)
        await asyncio.wait_for(second_seen.wait(), 1)
        assert seen[0].generation == 2
        assert seen[0].sequence == 1 and seen[0].data == b'ok'
        assert seen[0].captured_at.utcoffset().total_seconds() == 0
        assert 'secret' not in str(session.snapshot())
        session.request_stop()
        hold.set()
        assert await session.wait(1)
        assert closed == [1, 2]
        assert await manager.shutdown(1)
    asyncio.run(run())


def test_consumer_failure_and_manager_shutdown():
    async def run():
        release = asyncio.Event()
        class Source:
            async def read(self):
                if not release.is_set():
                    release.set()
                    return b'x'
                await asyncio.Event().wait()
            async def close(self): pass
        # Use an interruptible read to allow cooperative cleanup after failure.
        class InterruptibleSource(Source):
            async def read(self):
                if not release.is_set():
                    release.set()
                    return b'x'
                await unblock.wait()
                return None
        unblock = asyncio.Event()
        async def consume(frame):
            unblock.set()
            raise ValueError('secret credential')
        manager = LiveIngestionManager(1, 4, .001, .002)
        session = manager.start(lambda: asyncio.sleep(0, result=InterruptibleSource()), consume)
        assert await session.wait(1)
        assert session.snapshot()['state'] == 'failed'
        assert 'secret' not in str(session.snapshot())
        assert await manager.shutdown(1)
        try:
            manager.start(None, None)
        except RuntimeError:
            pass
        else:
            assert False, 'closed manager accepted a session'
    asyncio.run(run())


def test_cleanup_failure_retains_capacity_and_retries_until_confirmed():
    async def run():
        failed = asyncio.Event()
        allow_close = asyncio.Event()
        attempts = 0
        factories = 0

        class Source:
            async def read(self):
                return None

            async def close(self):
                nonlocal attempts
                attempts += 1
                if not allow_close.is_set():
                    failed.set()
                    raise OSError('synthetic secret')

        async def factory():
            nonlocal factories
            factories += 1
            return Source()

        manager = LiveIngestionManager(1, 10, .01, .02)
        session = manager.start(factory, None)
        await asyncio.wait_for(failed.wait(), 1)
        assert session.snapshot()['state'] == 'cleanup'
        assert 'secret' not in str(session.snapshot())
        assert factories == 1
        session.request_stop()
        assert not await session.wait(.05)
        assert manager.start(None, None) is None
        assert attempts > 1
        allow_close.set()
        assert await session.wait(1)
        assert factories == 1
        assert session.snapshot()['state'] == 'stopped'
        assert await manager.shutdown(1)
    asyncio.run(run())
