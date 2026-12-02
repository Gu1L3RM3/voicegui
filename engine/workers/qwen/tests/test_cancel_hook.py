import pytest

from qwen_worker.cancel_hook import GenerationCancelled, TalkerGuard


class FakeModule:
    def __init__(self):
        self.hooks = []

    def register_forward_pre_hook(self, hook):
        self.hooks.append(hook)
        return object()

    def __call__(self):
        for hook in self.hooks:
            hook(self, ())


def test_registers_a_single_forward_pre_hook():
    talker = FakeModule()
    TalkerGuard(talker)
    assert len(talker.hooks) == 1


def test_counts_the_steps_of_one_generation():
    talker = FakeModule()
    guard = TalkerGuard(talker)
    with guard.watch(lambda: False):
        for _ in range(5):
            talker()
    assert guard.steps == 5
    with guard.watch(lambda: False):
        talker()
    assert guard.steps == 1


def test_raises_inside_forward_when_cancelled():
    talker = FakeModule()
    guard = TalkerGuard(talker)
    flag = []
    with pytest.raises(GenerationCancelled):
        with guard.watch(lambda: bool(flag)):
            talker()
            flag.append(True)
            talker()
    assert guard.steps == 1


def test_is_inert_outside_a_watched_generation():
    talker = FakeModule()
    guard = TalkerGuard(talker)
    with pytest.raises(GenerationCancelled):
        with guard.watch(lambda: True):
            talker()
    talker()  # the old flag no longer counts
