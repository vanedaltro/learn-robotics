"""MPC não linear que adianta o atraso e estima a força da rampa. A placa roda a mesma conta em firmware/controlador.

O do caderno 13 (NonlinearMPC, em arena.py) só trocava a reta pelo seno e pelo cosseno, e no robô realista não ganhava
do linear. Este ainda faz duas coisas: começa o plano no instante em que o torque decidido agora chega às rodas, e
aprende a força e o momento que faltam no modelo, para já planejar contando com eles.
"""

from collections import deque
from math import cos

import numpy as np

from .arena import HORIZON, PLAN_PERIOD, LinearMPC
from .body_env import LIMIT, TICKS
from .legs import length_for
from .memory_env import SPAN
from .mpc import D, b, box_qp, g, length, mass, r
from .sensor_bench import period

SWING = mass * length  # kg·m, do pêndulo
MOST = np.array([3.0, 0.1])  # N e N·m, o maior que ele acredita que falta
TINY = 1e-20


def dynamics(z, torque, missing):
    """O pêndulo do caderno 13 mais uma força para a frente e um momento no corpo."""
    v, phi, w = z[..., 1], z[..., 2], z[..., 3]
    coupling, offset = SWING * np.cos(phi), SWING * np.sin(phi)
    drive = 2 * (torque - b * (v / r - w))
    f1, f2 = drive / r + offset * w**2 + missing[0], g * offset - drive + missing[1]
    det = D[0, 0] * D[1, 1] - coupling**2
    return np.stack([v, (D[1, 1] * f1 - coupling * f2) / det, w, (D[0, 0] * f2 - coupling * f1) / det], axis=-1)


def advance(z, torque, missing, time):
    middle = z + time / 2 * dynamics(z, torque, missing)
    return z + time * dynamics(middle, torque, missing)


class AwareMPC(LinearMPC):
    """lag em períodos de 4 ms. settle, em segundos, é o tempo que ele leva para acreditar no que falta."""

    def __init__(self, env, distance=0.03, effort=0.005, gain=0.03, lag=1, settle=2.0):
        super().__init__(env, distance, effort)
        self.gain, self.lag, self.settle = gain, int(lag), settle
        self.missing, self.total, self.before = np.zeros(2), 0.0, None
        self.sent = deque([0.0] * (self.lag + 1), maxlen=self.lag + 1)

    def common(self, env):
        _, equilibrium = self.schedule(float(np.mean(length_for(env.command))))
        now = self.state(env, equilibrium)
        now[1] = env.speed
        self.learn(now, [self.sent[0]])
        if env.ticks % TICKS == 0:
            start, path = now, self.future(env)
            for torque in list(self.sent)[1:]:
                start = advance(start, torque, self.missing, period)
            path[:, 0] += self.lag * period * env.target()[3] * cos(env.error[2])
            self.torques = self.solve(start, path)
        self.total = float(np.clip(self.total + env.error[0] * period, -SPAN[0], SPAN[0]))
        torque = float(np.clip(self.torques[0] - self.gain * self.total, -self.limit, self.limit))
        self.sent.append(torque)
        return torque

    def learn(self, now, torques):
        """A diferença entre o que o modelo previa e o que aconteceu entra devagar na estimativa.

        torques são os que chegaram às rodas desde a última vez, um a cada 4 ms.
        """
        time = period * len(torques)
        if self.before is not None:
            expected = self.before
            for torque in torques:
                expected = advance(expected, torque, self.missing, period)
            wrong = (now - expected)[[1, 3]] / time
            coupling = SWING * cos(now[2])
            force = np.array([[D[0, 0], coupling], [coupling, D[1, 1]]]) @ wrong
            self.missing = np.clip(self.missing + time / self.settle * force, -MOST, MOST)
        self.before = now.copy()

    def solve(self, now, future):
        hold = -r * self.missing[0] / 2  # torque e inclinação que deixam o robô parado com a força estimada
        future[:, 2] = (2 * hold - self.missing[1]) / (g * SWING)
        u, w = np.r_[self.torques[1:], self.torques[-1]], self.weights
        z, path = np.tile(now.astype(complex), (HORIZON, 1)), []
        for torque in u[:, None] + np.eye(HORIZON) * 1j * TINY:  # um passo por volta, com um torque perturbado
            z = advance(z, torque, self.missing, PLAN_PERIOD)
            path.append(z)
        path = np.array(path)
        slope = (path.imag / TINY).transpose(0, 2, 1).reshape(4 * HORIZON, HORIZON)
        error = (path[:, 0].real - future).ravel() - slope @ u
        return box_qp(slope.T @ w.W @ slope + w.R * np.eye(HORIZON), slope.T @ w.W @ error - w.R * hold, self.limit)


class HeldMPC(AwareMPC):
    """O mesmo controle para quem decide a cada 8 ms e nem sempre obedece a ele: o professor da rede.

    Em vez de lembrar o que pediu, lê do ambiente o torque que saiu.
    """

    def common(self, env):
        if env.ticks % TICKS == 0:
            _, equilibrium = self.schedule(float(np.mean(length_for(env.command))))
            now = self.state(env, equilibrium)
            now[1] = env.speed
            self.sent.append(LIMIT * float(env.action[0]))
            self.learn(now, list(self.sent))
            path = self.future(env)
            path[:, 0] += period * env.target()[3] * cos(env.error[2])
            self.torques = self.solve(advance(now, self.sent[-1], self.missing, period), path)
            self.total = float(np.clip(self.total + env.error[0] * PLAN_PERIOD, -SPAN[0], SPAN[0]))
        return float(np.clip(self.torques[0] - self.gain * self.total, -self.limit, self.limit))
