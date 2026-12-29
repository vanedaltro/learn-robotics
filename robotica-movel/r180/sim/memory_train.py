"""Treina a rede com memória do ensaio inteiro (sim/memory_net.py).

python -m sim.memory_train dados        # 4 min: 1.500 ensaios para a GRU, em um arquivo temporário
python -m sim.memory_train memoria 0    # a GRU da semente 0; depois 1 e 2
python -m sim.memory_train imita 0      # imitação do professor, a partir de corpo_imu_degrau_0
python -m sim.memory_train ppo 0        # PPO, a partir da imitação
python -m sim.memory_train quieta 0     # outra imitação, a partir da primeira: pernas paradas no empurrão lateral
python -m sim.memory_train quieta_ppo 0 # PPO, a partir dela
python -m sim.memory_train freio 0      # a mesma aula, com o professor que freia antes e não força a lombada
python -m sim.memory_train freio_ppo 0  # PPO, a partir dela
python -m sim.memory_train beirada 0    # a mesma aula, com o NMPC no lugar do LQR em volta da beirada do degrau
python -m sim.memory_train beirada_ppo 0  # PPO, a partir dela
python -m sim.memory_train subida 0     # a mesma aula, com a subida da lombada repetida 10 vezes
python -m sim.memory_train subida_ppo 0 # PPO, a partir dela
python -m sim.memory_train velocidade 0 # a mesma aula, com o professor ouvindo um pouco a velocidade medida
python -m sim.memory_train velocidade_ppo 0  # PPO, a partir dela
python -m sim.memory_train ladeira 0    # a mesma aula, com o professor que não briga com a subida da rampa
python -m sim.memory_train ladeira_ppo 0  # PPO, a partir dela

A GRU aprende duas coisas juntas: a copiar o torque do professor e a dizer os defeitos do robô sorteado, que o robô de
verdade não informa. Depois ela fica fixa, e o resto do treino é o de sim/real_train.py e sim/real_ppo.py.
"""

import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import torch
from stable_baselines3 import PPO
from torch import nn

from .imu_lateral import LEGS, MORE_RAMPS, rehearse, winnable
from .imu_train import WEIGHT, WORKERS, new_model, teach
from .memory_net import BASE, EVERY, SIZE, MemoryEnv, MemoryTerrainEnv, memory_path
from .real_env import RealEnv, RealTerrainEnv, draw_defects
from .real_ppo import RealSafeEnv, train_and_choose
from .real_train import Torque, climbing, varied
from .rl_train import FOLDER

START, NAME, REFINED = (f"corpo_imu_{name}_{{}}" for name in ("degrau", "memoria", "memoria_ppo"))
BLOCK, DATA_BLOCK = 169, 172  # blocos de 10 milhões de sementes: 169 a 171 na imitação e 172 na GRU
QUIET, QUIET_REFINED, QUIET_BLOCK = "corpo_imu_memoria_quieta_{}", "corpo_imu_memoria_quieta_ppo_{}", 173
BRAKE, BRAKE_REFINED, BRAKE_BLOCK = "corpo_imu_memoria_freio_{}", "corpo_imu_memoria_freio_ppo_{}", 176
EDGE, EDGE_REFINED, EDGE_BLOCK = "corpo_imu_memoria_beirada_{}", "corpo_imu_memoria_beirada_ppo_{}", 179
CLIMB, CLIMB_REFINED, CLIMB_BLOCK = "corpo_imu_memoria_subida_{}", "corpo_imu_memoria_subida_ppo_{}", 185
SPEED, SPEED_REFINED, SPEED_BLOCK = "corpo_imu_memoria_velocidade_{}", "corpo_imu_memoria_velocidade_ppo_{}", 189
SLOPE, SLOPE_REFINED, SLOPE_BLOCK = "corpo_imu_memoria_ladeira_{}", "corpo_imu_memoria_ladeira_ppo_{}", 192
CLIMB_TIMES = 10  # cópias de cada momento da subida da lombada
# A lombada fica com 22% dos ensaios: com menos, ela piorou nos treinos anteriores
QUIET_SCENES = 0.92, (*["rampa"] * 4, *["lombada"] * 6, *["queda"] * 3, *["meia rampa"] * 2, *["lateral"] * 2)
QUIET_DIFFERENT = 0.32  # robôs muito diferentes: neles o professor ganha do MPC preciso, e a rede ainda não
DATA = Path(tempfile.gettempdir()) / "r180_memoria"
TRIALS, EPOCHS, BATCH = 1500, 60, 24
CLUE = 0.02  # peso da estimativa dos defeitos. O torque é o que importa


def secrets(robot):
    """Os oito números que o robô de verdade não mede."""
    d = draw_defects(robot)
    return [robot.motor * d.battery, robot.delay + d.delay, d.friction, d.known, d.uneven,
            robot.mass, robot.com_x, robot.com_z]


def lesson(i):
    """Um ensaio inteiro, na ordem: o que a rede viu, o que o professor faria e os defeitos do robô."""
    seed, legs = 10_000_000 * DATA_BLOCK + i, FOLDER / LEGS.format(i % 3)
    flat = RealEnv()
    terrain, options = varied(np.random.default_rng(seed), flat.duration, MORE_RAMPS, Torque.strong)
    seen, answers, _ = rehearse(([(seed, 0)], FOLDER / START.format(i % 3), (Torque, legs, legs, MORE_RAMPS)),
                                flat, RealTerrainEnv(), varied)
    return seen, answers, secrets(options["scene"].robot if terrain else options["robot"])


def collect():
    with ProcessPoolExecutor(10) as pool:
        seen, answers, hidden = zip(*pool.map(lesson, range(TRIALS), chunksize=5))
    DATA.mkdir(exist_ok=True)
    np.save(DATA / "vistos.npy", np.concatenate(seen))
    np.savez(DATA / "resto.npz", respostas=np.concatenate(answers), tamanhos=[len(s) for s in seen], defeitos=hidden)


class Learner(nn.Module):
    """A GRU e as duas saídas que a ensinam. Só put e mem ficam para o robô."""

    def __init__(self):
        super().__init__()
        self.put = nn.Sequential(nn.Linear(BASE, SIZE), nn.ELU())
        self.mem = nn.GRU(SIZE, SIZE, batch_first=True)
        self.tell = nn.Linear(SIZE, 8)
        self.act = nn.Sequential(nn.Linear(BASE + SIZE, 256), nn.ELU(), nn.Linear(256, 256), nn.ELU(),
                                 nn.Linear(256, 4))

    def forward(self, x):
        summary, _ = self.mem(self.put(x))
        return self.act(torch.cat([x, summary], dim=-1)), self.tell(summary)

    def save(self, path):
        weights = {name: w.numpy() for name, w in self.state_dict().items() if name.startswith(("put", "mem"))}
        np.savez(path, **weights)


def padded(rows, starts, chosen, offset):
    """Ensaios de tamanhos diferentes no mesmo bloco, com uma decisão a cada EVERY. mask marca o que existe."""
    parts = [torch.from_numpy(np.asarray(rows[starts[i] + offset:starts[i + 1]:EVERY], np.float32)) for i in chosen]
    mask = nn.utils.rnn.pad_sequence([torch.ones(len(part)) for part in parts], batch_first=True)
    return nn.utils.rnn.pad_sequence(parts, batch_first=True), mask


def remember(seed, folder=DATA, epochs=EPOCHS):
    torch.manual_seed(seed)
    torch.set_num_threads(2)
    rng, rest = np.random.default_rng(seed), np.load(folder / "resto.npz")
    seen, answers = np.load(folder / "vistos.npy", mmap_mode="r"), rest["respostas"]
    starts, hidden = np.r_[0, np.cumsum(rest["tamanhos"])], rest["defeitos"]
    hidden = torch.tensor((hidden - hidden.mean(axis=0)) / np.maximum(hidden.std(axis=0), 1e-9), dtype=torch.float32)
    net, parts = Learner(), max(len(hidden) // BATCH, 1)
    optimizer = torch.optim.Adam(net.parameters(), 1e-3)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs * parts)
    for _ in range(epochs):
        for chosen in np.array_split(rng.permutation(len(hidden)), parts):
            offset = int(rng.integers(EVERY))
            x, mask = padded(seen, starts, chosen, offset)
            action, told = net(x)
            copy = (WEIGHT * (action - padded(answers, starts, chosen, offset)[0]) ** 2).mean(dim=-1)
            clue = ((told - hidden[chosen][:, None]) ** 2).mean(dim=-1)
            loss = ((copy + CLUE * clue) * mask).sum() / mask.sum()
            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optimizer.step()
            schedule.step()
    net.save(memory_path(seed))
    print(f"GRU {seed}: erro {float((copy * mask).sum().detach() / mask.sum()) ** 0.5:.3f}", flush=True)


def widened(name, env):
    """A mesma rede, com as entradas novas ignoradas: começa agindo igual e aprende a usar a memória."""
    ready, model = PPO.load(FOLDER / name, device="cpu").policy.state_dict(), new_model(0, env)
    first = "mlp_extractor.policy_net.0.weight"
    state = {**model.policy.state_dict(), **{key: w for key, w in ready.items() if "value" not in key}}
    missing = BASE + SIZE - ready[first].shape[1]  # zero se a rede já tem memória
    state[first] = torch.cat([ready[first], torch.zeros(len(ready[first]), missing)], dim=1)
    model.policy.load_state_dict(state)
    return model


class StillLegs(Torque):
    """No empurrão lateral, as pernas não nivelam o corpo.

    Nivelar é o que salva o robô na meia rampa. Depois de um empurrão, só desloca o robô uns 2 mm para o lado, e era
    aí que o MPC preciso ficava mais perto do alvo.
    """

    strong = QUIET_SCENES

    def __call__(self, obs, answer):
        answer = super().__call__(obs, answer)
        scene = getattr(self.env, "scene", None)
        if scene and scene.kind == "lateral":
            answer[3] = 0.0
        return answer


class CarefulClimbs(StillLegs):
    """Repete na aula os momentos em que as rodas sobem a lombada.

    São 10 cm do percurso e quase todas as quedas. Valendo o mesmo que os outros, a rede quase não os aprendia.
    """

    def times(self):
        return CLIMB_TIMES if climbing(self.env) else 1


def show(memory, draw, job):
    return rehearse(job, MemoryEnv(memory), MemoryTerrainEnv(memory), draw)


def imitate(seed, start, name, block, correction=Torque, draw=varied):
    """start é a rede inicial, já com as entradas da memória ou ainda sem elas."""
    torch.manual_seed(seed)
    torch.set_num_threads(WORKERS)
    memory, env = memory_path(seed), MemoryEnv(memory_path(seed))
    with tempfile.TemporaryDirectory() as folder:
        legs, first = Path(folder) / "pernas", Path(folder) / "inicio"
        widened(LEGS.format(seed), env).save(legs)
        model = widened(start.format(seed), env)
        model.save(first)
        teach(model, FOLDER / name.format(seed), 10_000_000 * (seed + block), partial(show, memory, draw),
              (correction, legs, legs, MORE_RAMPS), first, winnable, rounds=8, rates=(3e-4, 3e-4))


class MemorySafeEnv(RealSafeEnv):
    def __init__(self, memory):
        super().__init__(MemoryEnv(memory), MemoryTerrainEnv(memory))


class QuietSafeEnv(MemorySafeEnv):
    def draw(self, rng):
        return varied(rng, self.flat.duration, strong=QUIET_SCENES, different=QUIET_DIFFERENT)


def main():
    task, *seed = sys.argv[1:]
    seed = int(seed[0]) if seed else 0
    if task == "dados":
        collect()
    elif task == "memoria":
        remember(seed)
    elif task == "imita":
        imitate(seed, START, NAME, BLOCK)
    elif task == "quieta":
        imitate(seed, NAME, QUIET, QUIET_BLOCK, StillLegs, partial(varied, different=QUIET_DIFFERENT))
    elif task == "freio":
        imitate(seed, QUIET, BRAKE, BRAKE_BLOCK, StillLegs, partial(varied, different=QUIET_DIFFERENT))
    elif task == "beirada":
        imitate(seed, BRAKE, EDGE, EDGE_BLOCK, StillLegs, partial(varied, different=QUIET_DIFFERENT))
    elif task == "subida":
        imitate(seed, EDGE, CLIMB, CLIMB_BLOCK, CarefulClimbs, partial(varied, different=QUIET_DIFFERENT))
    elif task == "velocidade":
        imitate(seed, CLIMB, SPEED, SPEED_BLOCK, CarefulClimbs, partial(varied, different=QUIET_DIFFERENT))
    elif task == "ladeira":
        imitate(seed, SPEED, SLOPE, SLOPE_BLOCK, CarefulClimbs, partial(varied, different=QUIET_DIFFERENT))
    elif task == "ppo":
        train_and_choose(seed, NAME.format(seed), REFINED.format(seed), partial(MemorySafeEnv, memory_path(seed)))
    elif task == "quieta_ppo":
        train_and_choose(seed, QUIET.format(seed), QUIET_REFINED.format(seed), partial(QuietSafeEnv, memory_path(seed)))
    elif task == "freio_ppo":
        train_and_choose(seed, BRAKE.format(seed), BRAKE_REFINED.format(seed), partial(QuietSafeEnv, memory_path(seed)))
    elif task == "beirada_ppo":
        train_and_choose(seed, EDGE.format(seed), EDGE_REFINED.format(seed), partial(QuietSafeEnv, memory_path(seed)))
    elif task == "subida_ppo":
        train_and_choose(seed, CLIMB.format(seed), CLIMB_REFINED.format(seed), partial(QuietSafeEnv, memory_path(seed)))
    elif task == "velocidade_ppo":
        train_and_choose(seed, SPEED.format(seed), SPEED_REFINED.format(seed), partial(QuietSafeEnv, memory_path(seed)))
    elif task == "ladeira_ppo":
        train_and_choose(seed, SLOPE.format(seed), SLOPE_REFINED.format(seed), partial(QuietSafeEnv, memory_path(seed)))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
