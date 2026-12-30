"""Memória do ensaio inteiro para a rede única: 64 números que resumem tudo o que o robô já sentiu.

A rede sozinha enxerga 0,96 s. Atraso, atrito e força do motor não mudam durante o ensaio, então vale a pena juntar
pistas por mais tempo. Quem resume é uma GRU, treinada em sim/memory_train.py também para dizer esses defeitos. Aqui
ela já está pronta e roda a cada 32 ms, dentro do ambiente: para o resto do treino, são só mais 64 entradas.
"""

import re

import numpy as np

from .real_env import RealEnv, RealTerrainEnv, real_world
from .rl_train import FOLDER

BASE, SIZE, EVERY = 296, 64, 4  # entradas da rede, tamanho do resumo e decisões de 8 ms entre duas atualizações
LATE = 2  # na placa a conta é dividida, e o resumo aparece duas decisões depois da leitura (firmware, memoria.c)
NAMES = re.compile(r"corpo_imu_memoria(?:_quieta|_freio|_beirada|_subida|_velocidade|_ladeira)?(?:_ppo)?_(\d)")


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


class Memory:
    """A GRU do PyTorch em NumPy: carregar o PyTorch para um passo só custaria mais que a conta."""

    late = 0  # decisões entre a leitura e o resumo que sai dela

    def __init__(self, path):
        w = np.load(path)
        self.enter, self.enter_bias = w["put.0.weight"], w["put.0.bias"]
        self.new, self.old = w["mem.weight_ih_l0"], w["mem.weight_hh_l0"]
        self.new_bias, self.old_bias = w["mem.bias_ih_l0"], w["mem.bias_hh_l0"]
        self.reset()

    def reset(self):
        self.state, self.count = np.zeros(SIZE, np.float32), 0
        self.coming = self.state

    def _enter(self, observation):
        x = self.enter @ observation + self.enter_bias
        return np.where(x > 0, x, np.expm1(np.minimum(x, 0)))

    def _gates(self, x):
        return np.split(self.new @ x + self.new_bias, 3), np.split(self.old @ self.state + self.old_bias, 3)

    def __call__(self, observation):
        """Recebe toda decisão, mas só atualiza o resumo uma vez a cada EVERY."""
        if self.count % EVERY == 0:
            new, old = self._gates(self._enter(observation))
            forget, keep = sigmoid(new[0] + old[0]), sigmoid(new[1] + old[1])
            self.coming = (1 - keep) * np.tanh(new[2] + forget * old[2]) + keep * self.state
        if self.count == 0 or self.count % EVERY == self.late:  # a primeira do ensaio não atrasa
            self.state = self.coming
        self.count += 1
        return self.state


class Remembers:
    """Vai na frente de um ambiente e acrescenta o resumo à observação."""

    def __init__(self, path):
        super().__init__()
        self.memory = Memory(path)
        self.observation_space = type(self.observation_space)(-10, 10, (BASE + SIZE,), np.float32)

    def _joined(self, observation):
        return np.concatenate([observation, self.memory(observation)]).astype(np.float32)

    def reset(self, **options):
        observation, info = super().reset(**options)
        self.memory.reset()
        return self._joined(observation), info

    def step(self, action):
        observation, *rest = super().step(action)
        return self._joined(observation), *rest


class MemoryEnv(Remembers, RealEnv):
    pass


class MemoryTerrainEnv(Remembers, RealTerrainEnv):
    pass


def memory_path(seed):
    return FOLDER / f"memoria_gru_{seed}.npz"


def world_for(name, terrain=False):
    """Como real_world. As redes com memória recebem o ambiente com a GRU da mesma semente."""
    found = NAMES.match(name)
    if not found:
        return real_world(name, terrain)
    return (MemoryTerrainEnv if terrain else MemoryEnv)(memory_path(found[1]))
