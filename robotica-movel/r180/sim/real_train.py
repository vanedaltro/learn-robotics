"""Ensina a rede única a lidar com atrito seco, bateria, atraso e motores desiguais (sim/real_env.py).

python -m sim.real_train 0     # o número é a semente; parte de corpo_imu_pernas_0

O professor conhece os defeitos de cada robô e responde o torque comum. Giro e pernas são os da rede anterior, que já
sabia fazer isso: assim ela não esquece as aulas dos cadernos 25 e 26.

Um quarto dos ensaios tem robôs muito diferentes do normal. Sem isso eles eram cerca de 3% do treino, e era neles que a
rede caía mais que o LQR. Mais da metade tem terreno grande: na prova final a rede perdeu do LQR no degrau, que quase
não aparecia no treino. Quando a lombada perdeu espaço para ele, a rede piorou nela.
"""

import sys
from math import cos, radians, sin

import numpy as np
import torch
from stable_baselines3 import PPO

from .arena import PLAN_PERIOD
from .aware_mpc import HeldMPC
from .body_env import LIMIT, Schedule, draw_body, draw_plan
from .drive import MOTOR, SOFT
from .imu_env import GRAVITY
from .imu_lateral import LEGS, MORE_RAMPS, lesson, rehearse, winnable
from .imu_teacher import KnowingMPC, Teacher
from .imu_train import WORKERS, new_model, teach
from .legs import length_for
from .real_env import RealEnv, RealTerrainEnv
from .rl_train import FOLDER
from .sensor_bench import radius

NAME, BLOCK = "corpo_imu_firme_{}", 166
# parte dos ensaios com terreno grande, e quais
STRONG = 0.85, (*["rampa"] * 3, *["lombada"] * 4, "queda", "queda", "meia rampa", "lateral")
DIFFERENT, RANGE = 0.25, (1.2, 1.7)  # parte dos ensaios com robôs muito diferentes, e quanto (1 é o normal)
CALM = 0.05, 0.25  # parte do torque máximo: abaixo da primeira o professor é firme, acima da segunda é suave
RAMP_START = 0.3  # m
EASY = 0.5  # parte do erro de posição que ele corrige subindo a rampa. Com 1 cai mais, com 0,35 só perde precisão
EARLY = 0.1  # s de antecedência para acelerar e frear. A rede enxerga o pedido dos próximos 0,12 s
CLIMBS = (0.36, 0.46), (0.76, 0.86)  # m, onde a roda sobe cada lombada
DROP = 0.6, 1.05  # m, de antes da beirada do degrau até o robô se firmar embaixo
LATE = 3, 5  # atraso em períodos de 4 ms: até o primeiro ele pode ser firme, a partir do segundo é sempre suave


def varied(rng, duration, kinds=MORE_RAMPS, strong=STRONG, different=DIFFERENT):
    """O sorteio de lesson, com uma parte dos ensaios no plano e robôs muito diferentes do normal."""
    if rng.random() >= different:
        return lesson(rng, duration, kinds, strong)
    return False, dict(robot=draw_body(rng, rng.uniform(*RANGE)), plan=draw_plan(rng, duration))


class KnowingLQR(KnowingMPC):
    """LQR com o estado verdadeiro, previsto para quando o torque chega às rodas.

    O MPC do caderno 22 era mais preciso, mas caía três vezes mais que o LQR no degrau e na lateral. Este é firme
    perto do equilíbrio e suave quando precisa de muito torque, ou quando o robô demora a obedecer.
    """

    heard = 0.15  # com isto ele para mais perto do alvo em todas as cenas. A partir de 0,3, cai mais

    def __init__(self, env, distance=0.02, firm=0.0125, effort=0.0035, lever=0.03):
        super().__init__(env, drop=0.0, reach=np.inf)
        self.schedule, self.lever = Schedule(env.design, distance, effort), lever
        self.firm = Schedule(env.design, float(np.interp(env.robot.delay, LATE, (firm, distance))), effort)

    def rest(self, env):
        """Sem isto, a previsão achava que o torque que só segura o robô na rampa ia acelerá-lo."""
        return holding(env)

    def common(self, env):
        length = float(np.mean(length_for(env.command)))
        state = self.now(env)
        # now traz a velocidade do quadril. O LQR usa o erro da velocidade de um ponto lever metros acima do eixo
        state[1] -= env.target()[3] * cos(env.error[2]) + (length - self.lever) * state[3]
        if climbing(env):
            state[0] = 0.0
        elif uphill(env):
            state[0] *= EASY
        hold, tilt = np.add(holding(env), speeding(env))
        state[2] -= tilt
        soft, firm = (hold - float(gains(length)[0] @ state) for gains in (self.schedule, self.firm))
        hurry = np.interp(abs(soft) / (LIMIT * env.PEAK), CALM, (0, 1))
        return hurry * soft + (1 - hurry) * firm


def holding(env):
    """Torque por roda e inclinação do corpo que seguram o robô parado na rampa. Fora dela, zero.

    Sem isto, o LQR só faz força para segurar o robô depois de escorregar alguns milímetros.
    """
    scene, data, wheels = getattr(env, "scene", None), env.data, list(env.legs.wheel_body)
    axle = data.xpos[wheels].mean(axis=0)
    if scene is None or scene.kind != "rampa" or axle[0] < RAMP_START:
        return 0.0, 0.0
    pull = env.model.body_mass.sum() * GRAVITY * radius * sin(radians(scene.size))
    return pull / 2, pull / topple(env)


def uphill(env):
    """Diz se o robô está na rampa para cima, onde corrigir a posição com força o tombava."""
    scene = getattr(env, "scene", None)
    if scene is None or scene.kind != "rampa" or scene.size <= 0:
        return False
    return env.data.xpos[list(env.legs.wheel_body), 0].mean() >= RAMP_START


def topple(env):
    """Momento da gravidade, em N·m por rad, que derruba o corpo e as pernas em volta do eixo."""
    data, wheels, masses = env.data, list(env.legs.wheel_body), env.model.body_mass.copy()
    masses[wheels] = 0
    return GRAVITY * np.linalg.norm(masses @ data.xipos - masses.sum() * data.xpos[wheels].mean(axis=0))


def speeding(env):
    """Torque por roda e inclinação que a aceleração pedida exige, um pouco antes da hora.

    Sem isto, o LQR só freava depois de o pedido mudar, passava do ponto e parava mais longe que o MPC.
    """
    now = env.count + round(EARLY / PLAN_PERIOD)
    before, after = env.plan[np.minimum([now - 2, now + 2], len(env.plan) - 1), 3]
    gain = (after - before) / (4 * PLAN_PERIOD)
    push = env.model.body_mass.sum() * gain * radius
    return push / 2, gain / GRAVITY + push / topple(env)


def climbing(env):
    """Diz se as rodas estão subindo uma lombada.

    Em piso escorregadio elas patinam ali, e o erro de posição cresce. Tentar corrigi-lo inclina o robô até ele tombar.
    Vale em qualquer piso porque a rede não sabe o atrito: no piso firme, isto custa menos de 1 mm.
    """
    scene = getattr(env, "scene", None)
    if scene is None or scene.kind != "lombada":
        return False
    axle = env.data.xpos[list(env.legs.wheel_body), 0].mean()
    return any(start < axle < end for start, end in CLIMBS)


def dropping(env):
    """Diz se o robô está no trecho do degrau em que o NMPC cai menos que o LQR.

    A troca vem 25 cm antes da beirada: em cima dela, as quedas dobravam.
    """
    axle = env.data.xpos[list(env.legs.wheel_body), 0].mean()
    return env.scene.kind == "queda" and DROP[0] <= axle < DROP[1]


class RealTeacher(Teacher):
    """O LQR que conhece o robô, mais o que o firmware deixou de compensar. No degrau, o NMPC."""

    def __init__(self, env):
        super().__init__(env)
        self.balance = KnowingLQR(env)
        scene = getattr(env, "scene", None)
        self.planner = HeldMPC(env) if scene and scene.kind == "queda" else None

    def __call__(self, env):
        action, defects = super().__call__(env), env.defects
        torque, rate = LIMIT * action[0], float(np.mean(env.data.qvel[env.wheel_dof]))
        missing = (defects.friction / env.robot.motor - defects.known) * np.tanh(torque / SOFT)
        missing += MOTOR.back_emf_damping * rate * (1 - defects.battery) / defects.battery
        action[0] = np.clip((torque + missing) / LIMIT, -env.PEAK, env.PEAK)
        if self.planner:
            planned = self.planner.common(env) / LIMIT  # também fora do trecho, para ele aprender o que falta no modelo
            action[0] = planned if dropping(env) else action[0]
        return action


class Torque:
    """O torque comum é sempre o do professor."""

    strong = STRONG

    def __init__(self, env, _):
        self.env, self.teacher = env, RealTeacher(env)

    def __call__(self, obs, answer):
        answer[0] = self.teacher(self.env)[0]
        return answer


def show(job):
    return rehearse(job, RealEnv(), RealTerrainEnv(), varied)


def main():
    seed = int(sys.argv[1])
    before, name = FOLDER / LEGS.format(seed), FOLDER / NAME.format(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(WORKERS)
    model = new_model(seed, RealEnv())
    model.policy.load_state_dict(PPO.load(before, device="cpu").policy.state_dict())
    teach(model, name, 10_000_000 * (seed + BLOCK), show, (Torque, before, before, MORE_RAMPS), before, winnable,
          rounds=8, rates=(3e-4, 3e-4))


if __name__ == "__main__":
    main()
