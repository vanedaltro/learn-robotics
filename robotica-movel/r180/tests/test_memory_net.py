import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import torch
from stable_baselines3 import PPO
from stable_baselines3.common.vec_env import DummyVecEnv

from sim import memory_train
from sim.memory_net import BASE, EVERY, SIZE, Memory, MemoryEnv, MemoryTerrainEnv, world_for
from sim.memory_train import START, Learner, MemorySafeEnv, padded, secrets, widened
from sim.real_env import RealEnv, real_world
from sim.real_ppo import new_model, save_plain
from sim.rl_train import FOLDER


class MemoryNetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        torch.manual_seed(0)
        cls.learner, cls.gru = Learner(), cls.folder / "gru.npz"
        cls.learner.save(cls.gru)

    def test_numpy_memory_equals_the_trained_one_and_changes_every_32_ms(self):
        seen = np.random.default_rng(0).normal(0, 1, (40, BASE)).astype(np.float32)
        memory = Memory(self.gru)
        found = np.array([memory(row) for row in seen])
        with torch.no_grad():
            right, _ = self.learner.mem(self.learner.put(torch.from_numpy(seen[None, ::EVERY])))
        np.testing.assert_allclose(found[::EVERY], right[0].numpy(), atol=1e-5)
        np.testing.assert_array_equal(found[4:8], np.repeat(found[4:5], 4, axis=0))

    def test_environment_only_adds_the_summary_and_forgets_between_trials(self):
        env, plain = MemoryEnv(self.gru), RealEnv()
        first, _ = env.reset(seed=3)
        same, _ = plain.reset(seed=3)
        self.assertEqual(first.shape, env.observation_space.shape)
        for _ in range(20):
            action = np.array([0.1, 0, 0, 0])
            last, now = env.step(action)[0], plain.step(action)[0]
            np.testing.assert_array_equal(last[:BASE], now)
        self.assertGreater(np.abs(last[BASE:] - first[BASE:]).max(), 0)
        np.testing.assert_array_equal(env.reset(seed=3)[0], first)

    def test_widened_network_starts_as_the_original(self):
        env, name = MemoryEnv(self.gru), START.format(0)
        seen = np.random.default_rng(1).normal(0, 1, (30, BASE + SIZE)).astype(np.float32)
        np.testing.assert_allclose(widened(name, env).predict(seen, deterministic=True)[0],
                                   PPO.load(FOLDER / name, device="cpu").predict(seen[:, :BASE], deterministic=True)[0],
                                   atol=1e-5)

    def test_ppo_trains_with_the_memory_and_saves_the_plain_format(self):
        start = self.folder / "start"
        widened(START.format(0), MemoryEnv(self.gru)).save(start)
        model = new_model(DummyVecEnv([lambda: MemorySafeEnv(self.gru)]), 0, start, rollout=64)
        model.learn(64)
        save_plain(model.policy, self.folder / "plain", MemoryEnv(self.gru))
        self.assertEqual(PPO.load(self.folder / "plain", device="cpu").observation_space.shape, (BASE + SIZE,))

    def test_exam_gives_the_memory_only_to_the_networks_that_use_it(self):
        with mock.patch("sim.memory_net.memory_path", return_value=self.gru):
            self.assertIsInstance(world_for("corpo_imu_memoria_0"), MemoryEnv)
            self.assertIsInstance(world_for("corpo_imu_memoria_ppo_2_1000k", True), MemoryTerrainEnv)
        for name in ("corpo_imu_degrau_ppo_2", "imu pid 24 2 3 8"):
            self.assertIs(type(world_for(name)), type(real_world(name)))

    def test_memory_learns_from_trials_of_different_lengths(self):
        rng, sizes = np.random.default_rng(0), [40, 60, 52]
        np.save(self.folder / "vistos.npy", rng.normal(0, 1, (sum(sizes), BASE)).astype(np.float16))
        np.savez(self.folder / "resto.npz", respostas=rng.normal(0, 1, (sum(sizes), 4)).astype(np.float16),
                 tamanhos=sizes, defeitos=[secrets(self.robot(seed)) for seed in range(3)])
        path = self.folder / "nova.npz"
        with mock.patch.object(memory_train, "memory_path", return_value=path):
            memory_train.remember(0, self.folder, epochs=2)
        summary = Memory(path)(np.zeros(BASE))
        self.assertEqual((summary.shape, bool(np.isfinite(summary).all())), ((SIZE,), True))
        rows = np.load(self.folder / "vistos.npy")
        block, mask = padded(rows, np.r_[0, np.cumsum(sizes)], [1, 0], 1)
        self.assertEqual((tuple(block.shape), mask.sum(dim=1).tolist()), ((2, 15, BASE), [15, 10]))
        np.testing.assert_array_equal(block[1, 0].numpy(), rows[1])

    def robot(self, seed):
        env = RealEnv()
        env.reset(seed=seed)
        return env.robot


if __name__ == "__main__":
    unittest.main()
